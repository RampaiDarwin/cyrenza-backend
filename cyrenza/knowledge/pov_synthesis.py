"""Capability 3 — weekly firm-POV synthesis.

For every (tenant, industry) pair with ≥10 ingestable artifacts in
the rolling 90-day window, an expert-tier LLM distils the firm's
current stance on each of a closed per-industry topic taxonomy. The
resulting ``FirmKnowledgePOVRow`` rows land in draft state
(``approved_at IS NULL``) — admin approval is required before any
POV shows up in the retrieval layer.

Design guardrails:

  * Closed topic taxonomy per industry — the synthesis output is
    constrained to topics the retrieval layer actually indexes, so
    two weeks' worth of synthesis don't splinter into synonymous
    labels.
  * Citation requirement — every POV must list ≥3 supporting artifact
    ids. Below that we return ``NO_POV`` and the row is dropped.
  * Idempotent supersession — a fresh synthesis that shifts the
    stance marks the prior row ``superseded_at=now`` and points the
    new row at it via ``supersedes_id``; the prior ``pov_text`` stays
    intact for the audit trail.
  * Minimum artifact volume — ``MIN_ARTIFACTS_PER_TENANT_INDUSTRY``
    prevents a single artifact from defining "the firm's view".

The module is metered best-effort at module level (metric calls in
try/except) so per-tenant failures never halt the global sweep.
"""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import (
    ArtifactRow,
    ConversationRow,
    FirmKnowledgePOVRow,
)

logger = structlog.get_logger(__name__)


# Per-industry topic taxonomies. Keep to 5–8 per industry — more and
# the LLM diffuses its attention; fewer and we miss the shape of the
# firm's worldview. The retrieval layer's ``firm_pov_retrieve`` walks
# the topics of the requested industry, so adding a new topic takes
# effect immediately.
TOPIC_TAXONOMY: dict[str, tuple[str, ...]] = {
    "finance": (
        "lbo_financing_climate",
        "credit_spreads",
        "leverage_tolerance",
        "recession_risk_lens",
        "sector_allocation_bias",
    ),
    "legal": (
        "contract_boilerplate_preferences",
        "litigation_risk_appetite",
        "privacy_regulation_stance",
        "ip_protection_posture",
        "regulatory_change_reading",
    ),
    "insurance": (
        "underwriting_appetite",
        "claims_reserving_philosophy",
        "catastrophe_exposure_view",
        "reinsurance_strategy",
    ),
    "commercial_real_estate": (
        "cap_rate_expectations",
        "tenant_credit_thresholds",
        "submarket_outlook",
        "financing_terms_stance",
    ),
    "residential_real_estate": (
        "pricing_strategy",
        "inventory_outlook",
        "buyer_demand_read",
    ),
    "consulting": (
        "engagement_shape_preferences",
        "client_selection_criteria",
        "deliverable_format_standards",
    ),
    "marketing": (
        "channel_mix_philosophy",
        "measurement_standards",
        "creative_risk_tolerance",
    ),
    "business": (
        "vendor_risk_posture",
        "hr_policy_stance",
        "compliance_intensity",
    ),
}

# Artifact volume floor before we run synthesis for a (tenant, industry).
# Below this, there's not enough signal to say "the firm believes X".
MIN_ARTIFACTS_PER_TENANT_INDUSTRY = 10
# Rolling window the synthesis considers.
WINDOW_DAYS = 90
# Minimum supporting artifacts per POV — below this the POV is dropped.
MIN_SUPPORTING_ARTIFACTS = 3
# Synthesis-time confidence floor — below this we also drop.
MIN_CONFIDENCE = 0.4


_POV_SYSTEM_PROMPT = (
    "You read a firm's recently-produced professional work product "
    "and distil ITS CURRENT POSITION on a closed list of industry "
    "topics. You are not summarising the industry at large; you are "
    "naming what this particular firm has been saying + concluding "
    "in its own deliverables over the last 90 days.\n\n"
    "RULES:\n"
    "- ONE paragraph per topic. 2-4 sentences. Name the stance, the "
    "key reasoning driver, and the kind of deal/matter this stance "
    "has shown up in.\n"
    "- Cite supporting artifact ids from the provided digest. Your "
    "output MUST reference ≥3 artifact ids per topic.\n"
    "- If the firm's work product does not contain enough signal on "
    'a topic, return {"topic": "<topic>", "pov": "NO_POV", '
    '"artifact_ids": []}.\n'
    "- No markdown. No prose outside the JSON.\n"
    "- No URLs, no base64.\n\n"
    "Return a JSON array, one object per requested topic:\n"
    "```json\n"
    "[\n"
    '  {"topic": "<topic>", "pov": "<2-4 sentence stance>", '
    '"artifact_ids": ["id1", "id2", "id3"], '
    '"confidence": 0.7}\n'
    "]\n"
    "```"
)


@dataclass(frozen=True)
class ArtifactDigest:
    """Compact per-artifact input the LLM sees — id + a short excerpt."""

    artifact_id: str
    title: str
    excerpt: str


@dataclass(frozen=True)
class POVCandidate:
    """One output row before persistence."""

    topic: str
    pov_text: str
    supporting_artifact_ids: list[str]
    confidence: float


async def _collect_digest_for_industry(
    session: AsyncSession,
    *,
    tenant_id: str,
    industry: str,
    window_start: datetime,
    window_end: datetime,
    max_artifacts: int = 60,
) -> list[ArtifactDigest]:
    """Pull up to ``max_artifacts`` recent artifacts for this
    (tenant, industry) in the window. Joins via ConversationRow.agent_id
    prefix match so we can scope "finance agents" in one query.

    Industry assignment is inferred from the agent_id prefix — agent
    ids follow an ``<industry>-<slug>`` convention; an explicit
    industry column on ArtifactRow would be cleaner but isn't there
    in the current schema.
    """
    # NB: this join is conservative — industry filter is indirect via
    # agent_id. Non-industry agents (internal reviewer, delegate) are
    # filtered out at the agent-id level by downstream code.
    stmt = (
        select(
            ArtifactRow.id,
            ArtifactRow.title,
            ArtifactRow.artifact_type,
            ArtifactRow.audience,
            ArtifactRow.quality_score,
            ArtifactRow.review_status,
            ArtifactRow.review_issues,
            ArtifactRow.metadata_,
            ArtifactRow.format,
        )
        .join(
            ConversationRow,
            ArtifactRow.conversation_id == ConversationRow.id,
        )
        .where(
            ArtifactRow.tenant_id == tenant_id,
            ArtifactRow.created_at >= window_start,
            ArtifactRow.created_at < window_end,
            ArtifactRow.deleted_at.is_(None),
            ConversationRow.agent_id.isnot(None),
            ConversationRow.agent_id.like(f"{industry}-%"),
        )
        .order_by(ArtifactRow.created_at.desc())
        .limit(max_artifacts)
    )
    rows = (await session.execute(stmt)).all()
    # Phase B (2026-05-15) — the digest now includes audience,
    # quality_score, review_status, format, and any synthesis section
    # headings stamped on ``metadata_``. The pre-Phase-B digest was
    # title + artifact_type only, which left the LLM with no signal
    # about the artifact's substance and produced systematically thin
    # POV drafts. The richer excerpt lets the model distinguish
    # "5-page IC memo to investment committee" from "1-page client
    # advisory" even at the same artifact_type.
    return [
        ArtifactDigest(
            artifact_id=r.id,
            title=(r.title or "")[:200],
            excerpt=_format_digest_excerpt(r),
        )
        for r in rows
    ]


def _format_digest_excerpt(row) -> str:
    """Phase B (2026-05-15) — multi-signal artifact excerpt.

    Composes a 2–4 line summary the POV-synthesis LLM can read to
    triangulate substance:

      * artifact_type · audience · format · quality_score
      * review_status (signals reviewer verdict)
      * up to 6 section headings (signals what the artifact covers)
      * the first major review issue (signals what the reviewer
        flagged — often a content-shape signal)

    The fields all come from the ArtifactRow columns selected above;
    no extra DB / Weaviate join is needed at digest-build time.
    """
    parts: list[str] = []
    head_bits: list[str] = []
    if row.artifact_type:
        head_bits.append(row.artifact_type)
    if row.audience:
        head_bits.append(f"audience={row.audience}")
    if row.format:
        head_bits.append(row.format)
    if row.quality_score is not None:
        try:
            head_bits.append(f"quality={float(row.quality_score):.2f}")
        # rationale: digest assembly best-effort; defaults preserve the legacy thin excerpt
        except Exception:
            pass
    if head_bits:
        parts.append(" · ".join(head_bits))
    if row.review_status and row.review_status != "not_reviewed":
        parts.append(f"review_status={row.review_status}")

    # Section headings from synthesis metadata when present.
    headings = _extract_section_headings(row.metadata_)
    if headings:
        parts.append("sections: " + ", ".join(headings[:6]))

    # First major reviewer issue (description, no code) for content
    # signal — bounded to 120 chars so the digest stays compact.
    first_issue = _first_major_issue_description(row.review_issues)
    if first_issue:
        parts.append(f"reviewer: {first_issue[:120]}")

    text = " | ".join(parts)
    # Hard ceiling at 320 chars so per-artifact cost stays predictable
    # across a 60-artifact digest window.
    return text[:320] if text else (row.artifact_type or "")[:80]


def _extract_section_headings(metadata) -> list[str]:
    if not isinstance(metadata, dict):
        return []
    headings = metadata.get("section_headings")
    if not isinstance(headings, list):
        return []
    out: list[str] = []
    for h in headings:
        if isinstance(h, str) and h.strip():
            out.append(h.strip()[:60])
    return out


def _first_major_issue_description(review_issues) -> str:
    if not isinstance(review_issues, list):
        return ""
    for issue in review_issues:
        if not isinstance(issue, dict):
            continue
        severity = (issue.get("severity") or "").lower()
        if severity not in {"major", "blocking"}:
            continue
        desc = (
            issue.get("description")
            or issue.get("message")
            or ""
        )
        if isinstance(desc, str) and desc.strip():
            return desc.strip()
    return ""


def _parse_pov_output(raw: str) -> list[POVCandidate]:
    """Tolerant JSON extractor. Returns an empty list on malformed
    output rather than raising — one failed LLM call must not kill
    the per-tenant sweep."""
    if not raw:
        return []
    m = re.search(r"```(?:json)?\s*(?P<body>[\s\S]*?)```", raw)
    candidate = m.group("body") if m else raw
    try:
        data = json.loads(candidate)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    out: list[POVCandidate] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        topic = str(item.get("topic") or "").strip()
        pov = str(item.get("pov") or "").strip()
        ids = item.get("artifact_ids") or []
        if not isinstance(ids, list):
            continue
        supporting = [str(x) for x in ids if x][:20]
        try:
            confidence = float(item.get("confidence") or 0.0)
        except (TypeError, ValueError):
            confidence = 0.0
        if not topic or not pov or pov == "NO_POV":
            continue
        if len(supporting) < MIN_SUPPORTING_ARTIFACTS:
            continue
        if confidence < MIN_CONFIDENCE:
            continue
        out.append(
            POVCandidate(
                topic=topic,
                pov_text=pov[:2000],
                supporting_artifact_ids=supporting,
                confidence=min(confidence, 0.99),
            )
        )
    return out


async def _llm_synthesize(
    *,
    industry: str,
    topics: tuple[str, ...],
    digest: list[ArtifactDigest],
) -> list[POVCandidate]:
    """Call the expert-tier model to produce POV candidates.

    Fail-soft: any provider error returns ``[]`` so the caller moves
    on to the next (tenant, industry) pair. Observability catches the
    failure via the structured log.
    """
    from cyrenza.llm.providers import BlockDelta, get_provider
    from cyrenza.llm.registry import live_equivalent_model, resolve_model

    # Redirect the billing-dead model id to the live equivalent so the direct
    # provider.stream() call never hits a dead provider (the all-Bedrock
    # config maps the OpenAI expert-tier model to Claude on Bedrock).
    # stream_with_fallback does this for the main loop.
    model = live_equivalent_model(resolve_model("expert"))
    provider = get_provider(model.provider)
    digest_text = "\n".join(f"- {d.artifact_id} | {d.title} | type={d.excerpt}" for d in digest)
    user = (
        f"INDUSTRY: {industry}\n"
        f"TOPICS (closed list): {', '.join(topics)}\n\n"
        f"RECENT ARTIFACTS (id | title | type):\n{digest_text}"
    )
    parts: list[str] = []
    try:
        async for event in provider.stream(
            model=model,
            system_prompt=_POV_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user}],
            tools=None,
            temperature=0.1,
            max_tokens=2000,
        ):
            if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
                parts.append(event.text)
    # rationale: POV synthesis best-effort; provider failure must not halt the global sweep
    except Exception as e:
        logger.warning(
            "pov_synthesis_llm_failed",
            industry=industry,
            error=str(e)[:200],
        )
        return []
    return _parse_pov_output("".join(parts))


async def _persist_candidates_with_supersede(
    session: AsyncSession,
    *,
    tenant_id: str,
    industry: str,
    candidates: list[POVCandidate],
) -> int:
    """Insert candidates as draft rows. When an existing approved row
    already covers the same (tenant, industry, topic), mark it
    superseded and point the new row at it via ``supersedes_id``.

    Never auto-approves — admin review is required (draft-mode
    contract).
    """
    written = 0
    now = datetime.now(UTC)
    for c in candidates:
        # Find the most recent approved row on this topic, if any.
        prior_stmt = (
            select(FirmKnowledgePOVRow)
            .where(
                FirmKnowledgePOVRow.tenant_id == tenant_id,
                FirmKnowledgePOVRow.industry == industry,
                FirmKnowledgePOVRow.topic == c.topic,
                FirmKnowledgePOVRow.approved_at.isnot(None),
                FirmKnowledgePOVRow.superseded_at.is_(None),
            )
            .order_by(FirmKnowledgePOVRow.generated_at.desc())
            .limit(1)
        )
        prior = (await session.execute(prior_stmt)).scalar_one_or_none()
        supersedes_id: str | None = None
        if prior is not None and prior.pov_text.strip() != c.pov_text.strip():
            # Stance changed — mark prior as superseded + link.
            supersedes_id = prior.id
            await session.execute(
                update(FirmKnowledgePOVRow).where(FirmKnowledgePOVRow.id == prior.id).values(superseded_at=now)
            )
        # Skip insert if the POV text hasn't changed from the current
        # live row — avoids accumulating duplicates of stable stances.
        if prior is not None and prior.pov_text.strip() == c.pov_text.strip():
            continue

        session.add(
            FirmKnowledgePOVRow(
                id=str(uuid.uuid4()),
                tenant_id=tenant_id,
                industry=industry,
                topic=c.topic,
                pov_text=c.pov_text,
                supporting_artifact_ids=list(c.supporting_artifact_ids),
                confidence=c.confidence,
                generated_at=now,
                supersedes_id=supersedes_id,
            )
        )
        written += 1
    return written


async def synthesize_tenant_industry(
    session: AsyncSession,
    *,
    tenant_id: str,
    industry: str,
) -> int:
    """Synthesis for one (tenant, industry). Returns the count of
    draft rows written. Zero when the volume floor isn't met OR the
    LLM produced no valid candidates."""
    topics = TOPIC_TAXONOMY.get(industry)
    if not topics:
        logger.info(
            "pov_synthesis_industry_unknown",
            industry=industry,
            tenant_id=tenant_id,
        )
        return 0

    now = datetime.now(UTC)
    window_start = now - timedelta(days=WINDOW_DAYS)

    # Volume gate.
    count_stmt = (
        select(func.count(ArtifactRow.id))
        .join(
            ConversationRow,
            ArtifactRow.conversation_id == ConversationRow.id,
        )
        .where(
            ArtifactRow.tenant_id == tenant_id,
            ArtifactRow.created_at >= window_start,
            ArtifactRow.deleted_at.is_(None),
            ConversationRow.agent_id.like(f"{industry}-%"),
        )
    )
    total = (await session.execute(count_stmt)).scalar() or 0
    if total < MIN_ARTIFACTS_PER_TENANT_INDUSTRY:
        logger.info(
            "pov_synthesis_below_volume_floor",
            tenant_id=tenant_id,
            industry=industry,
            artifact_count=int(total),
            floor=MIN_ARTIFACTS_PER_TENANT_INDUSTRY,
        )
        return 0

    digest = await _collect_digest_for_industry(
        session,
        tenant_id=tenant_id,
        industry=industry,
        window_start=window_start,
        window_end=now,
    )
    candidates = await _llm_synthesize(
        industry=industry,
        topics=topics,
        digest=digest,
    )
    if not candidates:
        logger.info(
            "pov_synthesis_no_candidates",
            tenant_id=tenant_id,
            industry=industry,
        )
        return 0
    written = await _persist_candidates_with_supersede(
        session,
        tenant_id=tenant_id,
        industry=industry,
        candidates=candidates,
    )
    logger.info(
        "pov_synthesis_persisted",
        tenant_id=tenant_id,
        industry=industry,
        candidates=len(candidates),
        written=written,
    )
    return written


async def run_global_pov_synthesis(session: AsyncSession) -> int:
    """Scheduler entry point — sweeps every (tenant, industry) pair
    that has ≥1 active-industry agent. Returns total rows written.

    The scan is cross-tenant by design, so the caller (scheduler)
    must set admin bypass on the session. Each tenant's failure is
    caught and logged; one bad tenant never halts the sweep.
    """
    from cyrenza.models import TenantRow

    tenant_ids = list((await session.execute(select(TenantRow.id).where(TenantRow.status == "active"))).scalars().all())
    if not tenant_ids:
        return 0

    total_written = 0
    for tid in tenant_ids:
        for industry in TOPIC_TAXONOMY:
            try:
                total_written += await synthesize_tenant_industry(
                    session,
                    tenant_id=tid,
                    industry=industry,
                )
            # rationale: POV synthesis best-effort; per-tenant failure must not halt the sweep
            except Exception as e:
                logger.warning(
                    "pov_synthesis_tenant_industry_failed",
                    tenant_id=tid,
                    industry=industry,
                    error=str(e)[:200],
                )
    await session.commit()
    return total_written
