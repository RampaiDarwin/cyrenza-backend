"""Reviewer agent integration (Tranche 10 10A).

Runs the ``system-reviewer`` agent against every synthesised artifact
between the integrity gate and storage. The reviewer returns a
structured verdict — ``{passed, issues}``. The synthesis layer:

* Ships immediately when ``passed=True``.
* Retries synthesis ONCE when ``passed=False`` and at least one issue
  is severity >= ``major``. The retry prompt carries the reviewer's
  patch instructions.
* Ships with a visible ``review_issues_banner`` payload when the
  retry also fails — better to ship with a flag than not at all.

The module never raises. On reviewer outage / parse failure, the
artifact ships with ``review_status='not_reviewed'`` and the reviewer
metric ticks ``parse_failed=true``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

import structlog

from cyrenza.config import get_settings

logger = structlog.get_logger(__name__)


REVIEWER_AGENT_ID = "system-reviewer"

# CRE-only reviewer routing.
INDUSTRY_REVIEWER_AGENT_IDS: dict[str, str] = {
    "commercial_real_estate": "system-reviewer-commercial-re",
}

ARTIFACT_TYPE_TO_ARCHETYPE: dict[str, dict[str, str]] = {
    "commercial_real_estate": {
        "cre_investment_memo": "underwriting",
        "cre_valuation": "underwriting",
        "valuation": "underwriting",
        "credit_analysis": "underwriting",
        "credit_memo": "underwriting",
        "cre_debt_placement": "debt",
        "cre_workout_memo": "debt",
        "underwriting_memo": "underwriting",
        "lease_abstract": "asset_mgmt",
        "asset_management_report": "asset_mgmt",
        "asset_business_plan": "asset_mgmt",
        "rent_roll_analysis": "asset_mgmt",
        "cam_reconciliation_narrative": "asset_mgmt",
        "development_feasibility_memo": "underwriting",
        "construction_draw_analysis": "debt",
        "due_diligence": "underwriting",
        "offering_memorandum": "underwriting",
        "cre_legal_transaction_memo": "underwriting",
        "estoppel_certificate_review": "underwriting",
        "rfp_response": "underwriting",
    },
}


def _resolve_archetype(
    industry: str | None, artifact_type: str | None,
) -> str | None:
    if not industry or not artifact_type:
        return None
    table = ARTIFACT_TYPE_TO_ARCHETYPE.get(industry.lower())
    return table.get(artifact_type.lower()) if table else None

class ReviewerSetupError(RuntimeError):
    """Raised when the reviewer pipeline is misconfigured — specifically
    when the generic ``system-reviewer`` YAML is not loadable from the
    registry. Caught by :func:`review_artifact` and converted to a
    fail-open ``ReviewerVerdict(passed=True, parse_failed=True)`` so
    artifact delivery is never blocked, but the counter tick surfaces
    the deploy bug.
    """


class ReviewerContractError(RuntimeError):
    """Raised when a reviewer verdict violates its own contract —
    specifically ``passed=False`` with no blocking/major issues. The
    Phase 1 B8 patch ticked a counter and silently flipped the
    verdict to pass; Remediation Phase 2b (final step) promotes the
    pattern to a typed error so ``review_artifact`` attributes it to
    the ``contradiction`` failure class and returns ``not_reviewed``
    (fail-open). Never blocks delivery — just makes the contradiction
    observable end-to-end rather than hidden behind a flip.
    """


def _record_reviewer_failure_class(failure_class: str) -> None:
    """Best-effort counter tick for Remediation A2 / Phase 2a reviewer
    failure attribution. ``failure_class``:
    outage_timeout | outage_network | outage_5xx | outage_other |
    parse_failed | industry_specialist_missing | yaml_missing |
    contradiction.

    PR4.G1 — the historical ``outage`` bucket is now split four ways
    (timeout / network / 5xx / other) so a flapping provider is
    distinguishable from a total outage on the same dashboard."""
    try:
        from cyrenza.observability.metrics import (
            record_artifact_reviewer_failure_class,
        )
        record_artifact_reviewer_failure_class(failure_class=failure_class)
    # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
    except Exception:
        pass


def _classify_reviewer_outage(exc: BaseException) -> str:
    """Map an exception raised during the reviewer LLM call to one of
    the ``outage_*`` failure classes. Optional dependency imports
    are guarded so a missing httpx / aiohttp doesn't break the
    classifier."""
    import asyncio as _asyncio
    if isinstance(exc, _asyncio.TimeoutError):
        return "outage_timeout"
    # httpx / aiohttp connect + timeout types — guard import in case
    # the deps aren't present in the call-site environment.
    try:
        import httpx as _httpx
        if isinstance(exc, _httpx.TimeoutException):
            return "outage_timeout"
        if isinstance(exc, _httpx.ConnectError):
            return "outage_network"
        if isinstance(exc, _httpx.HTTPStatusError):
            try:
                code = exc.response.status_code
            # rationale: defensive read of a third-party exception
            # attribute — exc.response may be None or malformed.
            except Exception:
                code = None
            if code is not None and 500 <= code < 600:
                return "outage_5xx"
    except ImportError:
        pass
    try:
        import aiohttp as _aiohttp
        if isinstance(exc, _aiohttp.ClientConnectorError):
            return "outage_network"
    except ImportError:
        pass
    # Fall back: try to read a status_code attribute for SDKs that
    # raise their own 5xx wrappers (anthropic / openai).
    code = getattr(getattr(exc, "response", None), "status_code", None)
    if code is None:
        code = getattr(exc, "status_code", None)
    if isinstance(code, int) and 500 <= code < 600:
        return "outage_5xx"
    return "outage_other"


def _pick_reviewer_agent_id(
    industry: str | None,
    artifact_type: str | None = None,
) -> str:
    """Resolve which reviewer YAML to load for this (industry, artifact_type).

    Lookup order (T-AE Phase 0 P0.7):

      1. ``system-reviewer-{industry}-{archetype}`` when the artifact_type
         maps to an archetype in :data:`ARTIFACT_TYPE_TO_ARCHETYPE` AND
         the archetype YAML is loaded in the registry.
      2. the CRE vertical reviewer.
      3. ``system-reviewer`` — the generic fallback.

    The archetype layer is strictly additive — an archetype-specialist
    that isn't loaded falls through quietly to the vertical reviewer
    (no counter tick; that is expected during a phased archetype
    rollout). A vertical specialist that isn't loaded DOES tick
    ``industry_specialist_missing`` — that is a deploy bug, since every
    vertical reviewer is supposed to ship by default.
    """
    if not industry:
        return REVIEWER_AGENT_ID

    try:
        from cyrenza.agents.registry import get_registry
        registry = get_registry()
    # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
    except Exception:
        registry = None

    # Step 1 — archetype specialist (optional, graceful fallback).
    archetype = _resolve_archetype(industry, artifact_type)
    if archetype and registry is not None:
        vertical_slug = INDUSTRY_REVIEWER_AGENT_IDS.get(industry, "").replace(
            "system-reviewer-", "", 1,
        )
        if vertical_slug:
            # agent_ids are hyphens-only (naming convention); hyphenate the
            # archetype slug so archetype "asset_mgmt" -> "...-asset-mgmt".
            archetype_slug = archetype.replace("_", "-")
            archetype_agent_id = (
                f"system-reviewer-{vertical_slug}-{archetype_slug}"
            )
            if registry.get(archetype_agent_id):
                return archetype_agent_id
            # Archetype specialist expected per the mapping but not
            # loaded — this is NOT the same as industry_specialist_missing
            # because the archetype layer is phased-rollout. Debug-log
            # only; no counter tick (that would false-positive during
            # the rollout).
            logger.debug(
                "reviewer_archetype_specialist_missing",
                industry=industry,
                artifact_type=artifact_type,
                archetype=archetype,
                expected_agent_id=archetype_agent_id,
                falling_through_to=INDUSTRY_REVIEWER_AGENT_IDS.get(industry),
            )

    # Step 2 — vertical specialist.
    specialised = INDUSTRY_REVIEWER_AGENT_IDS.get(industry)
    if not specialised:
        return REVIEWER_AGENT_ID
    if registry is not None and registry.get(specialised):
        return specialised

    # Step 3 — generic fallback (vertical specialist missing).
    _record_reviewer_failure_class("industry_specialist_missing")
    logger.warning(
        "reviewer_industry_specialist_missing",
        industry=industry,
        expected_agent_id=specialised,
        using=REVIEWER_AGENT_ID,
    )
    return REVIEWER_AGENT_ID


# Severity vocabulary — ordered low → high.
SEVERITY_ORDER: tuple[str, ...] = ("minor", "major", "blocking")
RETRY_TRIGGER_SEVERITY = "major"   # retry when any issue is >= major

# 2026-05-19 — generic-flag suppression. A reviewer issue is only
# allowed to BLOCK delivery / trigger a costly synthesis retry if it
# is actionable: it must point at a specific place AND cite concrete
# evidence. Issues that are just hedges ("needs more clarity",
# "unclear methodology", location "General") were flipping passed=False,
# burning a retry at an escalated tier, and surfacing scary-but-useless
# banners to users. Such issues are DOWNGRADED to ``minor`` (kept for
# audit, never block) rather than dropped, so a genuine-but-poorly-worded
# problem isn't silently lost. An issue is considered "anchored" — and
# therefore never generic — if its description carries a number, a
# quoted span, or a structural reference (section/page/table/clause…).
_BARE_LOCATION = frozenset({
    "", "general", "overall", "document", "the document", "artifact",
    "the artifact", "throughout", "various", "n/a", "na", "none",
    "entire document", "whole document", "multiple sections",
    "several sections", "all sections", "global",
})

_GENERIC_DESC_RE = re.compile(
    r"\b(?:"
    r"unclear|ambiguous|vague"
    r"|needs?\s+(?:more\s+)?(?:clarity|detail|specificity|context|work|polish)"
    r"|lacks?\s+(?:clarity|detail|specificity|depth|rigou?r|precision)"
    r"|insufficient(?:ly)?\s+(?:detail|specific|clear|rigor)"
    r"|missing\s+(?:information|detail|context|specificity)"
    r"|could\s+be\s+(?:clearer|improved|stronger|tightened|more\s+\w+)"
    r"|improve\s+(?:the\s+)?(?:clarity|flow|structure|readability|quality)"
    r"|too\s+(?:generic|vague|brief|general|high[\s-]level)"
    r"|not\s+(?:specific|detailed)\s+enough"
    r"|consider\s+(?:revising|expanding|adding\s+more)"
    r"|more\s+(?:detail|context|specificity)\s+(?:is\s+)?needed"
    r"|generally\s+(?:weak|lacking)|overall\s+quality"
    r")\b",
    re.IGNORECASE,
)

_ANCHOR_RE = re.compile(
    r"\d|[\"'“”‘’]|\b(?:section|sec\.|page|p\.|para(?:graph)?|"
    r"table|figure|fig\.|line|row|column|col\.|appendix|exhibit|"
    r"schedule|clause|step|heading|footnote|§)\b",
    re.IGNORECASE,
)


def _is_generic_issue(location: str, description: str) -> bool:
    """True when an issue lacks a specific location AND concrete
    evidence — i.e. it cannot drive an actionable synthesis retry.

    Anchored descriptions (a number, a quoted span, or a structural
    reference) are never generic, regardless of wording. An issue is
    generic when it has no anchor and either the location is a bare
    label / empty, the description is empty, or the description is a
    pure hedge phrase.
    """
    loc = (location or "").strip().lower()
    desc = (description or "").strip()
    if _ANCHOR_RE.search(desc):
        return False
    if not desc:
        return True
    if loc in _BARE_LOCATION:
        return True
    return bool(_GENERIC_DESC_RE.search(desc))


@dataclass
class ReviewIssue:
    severity: str           # minor | major | blocking
    location: str = ""
    description: str = ""
    suggested_fix: str = ""
    code: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity,
            "location": self.location,
            "description": self.description,
            "suggested_fix": self.suggested_fix,
            "code": self.code,
        }


@dataclass
class ReviewerVerdict:
    """Outcome of one reviewer call.

    Capability 2 (audit follow-up) — two additional graded dimensions
    that raise the reviewer's ceiling beyond pass/fail:

      * ``conviction_score`` (0–10) — does the artifact commit to a
        recommendation, or does it lay out options and hedge? High
        scores reward explicit calls ("approve at 1.45× DSCR",
        "decline until covenant is tightened"); low scores flag
        summarisation-without-stance.
      * ``specificity_score`` (0–10) — does the artifact cite specific
        numbers, dates, and named entities, or does it use vague
        phrases ("significant risk", "several sources suggest")?
        High scores reward precision.

    Both scores are ``None`` when the reviewer did not emit them
    (parse failure, legacy reviewer prompts, older rows). Absence is
    always a valid state; the quality gate only penalises when a
    score is present AND below threshold.

    The scores carry their own short explanations so the FE can
    surface *why* an artifact scored what it did without re-running
    the reviewer.
    """
    passed: bool
    issues: list[ReviewIssue] = field(default_factory=list)
    reviewer_model: str = ""
    parse_failed: bool = False
    raw_text: str = ""
    conviction_score: int | None = None
    conviction_rationale: str = ""
    specificity_score: int | None = None
    specificity_rationale: str = ""

    @property
    def has_blocking_or_major(self) -> bool:
        return any(
            i.severity in {"blocking", "major"} for i in self.issues
        )

    def filtered_for_retry(self) -> list[ReviewIssue]:
        """Issues the synthesis retry should address (>= major)."""
        return [i for i in self.issues if i.severity in {"blocking", "major"}]

    def to_storage_payload(self) -> list[dict[str, Any]]:
        """JSONB payload persisted to ``ArtifactRow.review_issues``."""
        return [i.to_dict() for i in self.issues]

    def scores_payload(self) -> dict[str, Any]:
        """Optional JSONB payload for the conviction/specificity
        scores. Returns an empty dict when neither score is set so
        callers can omit the metadata rather than write nulls."""
        out: dict[str, Any] = {}
        if self.conviction_score is not None:
            out["conviction_score"] = int(self.conviction_score)
            if self.conviction_rationale:
                out["conviction_rationale"] = self.conviction_rationale[:500]
        if self.specificity_score is not None:
            out["specificity_score"] = int(self.specificity_score)
            if self.specificity_rationale:
                out["specificity_rationale"] = self.specificity_rationale[:500]
        return out


# ---------------------------------------------------------------------------
# Public entry points
# ---------------------------------------------------------------------------


def _resolve_primary_tier(artifact_type: str) -> str:
    """R2 — compute the primary reviewer tier for this artifact type.

    Respects the ``reviewer_tier_override_enabled`` kill-switch: when
    off, behave like pre-R2 and pin to ``expert``. When on, defer to
    the per-type map in :mod:`reviewer_tier_map`.
    """
    try:
        settings = get_settings()
        if not getattr(settings, "reviewer_tier_override_enabled", True):
            return "expert"
    # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
    except Exception:
        return "expert"
    from cyrenza.tools.artifact_synthesis.reviewer_tier_map import (
        resolve_reviewer_tier,
    )
    return resolve_reviewer_tier(artifact_type)


async def _one_reviewer_pass_with_tier(
    *,
    artifact_text: str,
    artifact_type: str,
    audience: str,
    sources_summary: str,
    industry: str | None,
    tier: str,
    prior_firm_artifacts_summary: str = "",
) -> ReviewerVerdict:
    """Run a single reviewer pass at an explicit tier and return the
    :class:`ReviewerVerdict`. Fail-open semantics are preserved —
    any error (setup, outage, parse) returns a ``not_reviewed`` style
    verdict rather than raising.

    ``prior_firm_artifacts_summary`` (optional) is a pre-formatted
    summary of firm-generated artifacts on the same deal / property /
    topic, retrieved from firm-knowledge with
    ``source_type=firm_generated``. The reviewer uses it to perform the
    SELF-CONTRADICTION check; absence is treated as N/A (no contradiction
    issue raised when no prior artifacts retrieved)."""
    try:
        raw, model_id = await _call_reviewer(
            artifact_text=artifact_text,
            artifact_type=artifact_type,
            audience=audience,
            sources_summary=sources_summary,
            industry=industry,
            default_tier=tier,
            prior_firm_artifacts_summary=prior_firm_artifacts_summary,
        )
    except ReviewerSetupError as e:
        logger.error("reviewer_setup_error", error=str(e)[:300], tier=tier)
        return ReviewerVerdict(
            passed=True, parse_failed=True, reviewer_model="setup_error",
        )
    # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
    except Exception as e:
        failure_class = _classify_reviewer_outage(e)
        _record_reviewer_failure_class(failure_class)
        logger.warning(
            "reviewer_call_failed",
            failure_class=failure_class,
            error=str(e)[:300],
            error_type=e.__class__.__name__,
            tier=tier,
        )
        return ReviewerVerdict(
            passed=True, parse_failed=True, reviewer_model="error",
        )
    try:
        return _parse_reviewer_output(raw, reviewer_model=model_id)
    except ReviewerContractError as e:
        logger.info("reviewer_contract_error_fail_open", error=str(e)[:200])
        return ReviewerVerdict(
            passed=True, parse_failed=True,
            reviewer_model=model_id or "contract_error", raw_text=raw,
        )


async def review_artifact(
    *,
    artifact_text: str,
    artifact_type: str,
    audience: str,
    sources_summary: str = "",
    tenant_id: str | None = None,
    industry: str | None = None,
    prior_firm_artifacts_summary: str = "",
) -> ReviewerVerdict:
    """Run the reviewer agent. Returns :class:`ReviewerVerdict` even
    on failure — caller branches on ``parse_failed``.

    Chooses the reviewer tier per artifact type.

    ``prior_firm_artifacts_summary`` (optional, added 2026-04 with the
    Verification-Before-Denial guardrail) is a pre-formatted summary of
    firm-generated artifacts on the same deal / property / topic. The
    reviewer uses it to perform the SELF-CONTRADICTION check (issue code
    ``prior_firm_work_contradiction``). Absence = N/A; the caller is the
    artifact synthesis pipeline which retrieves matching firm-generated
    artifacts via :mod:`cyrenza.knowledge.retrieval` before invoking the
    reviewer."""
    if not (artifact_text or "").strip():
        return ReviewerVerdict(passed=True, parse_failed=False)

    primary_tier = _resolve_primary_tier(artifact_type)

    # Tick tier-used so dashboards show which tier actually ran.
    try:
        from cyrenza.observability.metrics import record_reviewer_tier_used
        record_reviewer_tier_used(
            artifact_type=artifact_type or "unknown",
            tier=primary_tier,
        )
    # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
    except Exception:
        pass

    verdict = await _one_reviewer_pass_with_tier(
        artifact_text=artifact_text,
        artifact_type=artifact_type,
        audience=audience,
        sources_summary=sources_summary,
        industry=industry,
        tier=primary_tier,
        prior_firm_artifacts_summary=prior_firm_artifacts_summary,
    )

    # Metric ticks happen here so success + parse failure both count.
    try:
        from cyrenza.observability.metrics import (
            record_artifact_reviewer_issue_code,
            record_artifact_reviewer_issues,
            record_artifact_reviewer_passed,
        )
        record_artifact_reviewer_passed(
            passed=verdict.passed, parse_failed=verdict.parse_failed,
        )
        for issue in verdict.issues:
            record_artifact_reviewer_issues(severity=issue.severity)
            # Code-keyed tick (added with the Verification-Before-Denial
            # guardrail so prior_firm_work_contradiction surfaces in
            # dashboards without scanning JSONB).
            code = getattr(issue, "code", None) or ""
            if code:
                record_artifact_reviewer_issue_code(
                    code=code, severity=issue.severity,
                )
    # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
    except Exception:
        pass
    if verdict.parse_failed:
        _record_reviewer_failure_class("parse_failed")
    return verdict


def build_retry_addendum(verdict: ReviewerVerdict) -> str:
    """Compose the patch instructions appended to the synthesis retry
    prompt. Includes only blocking + major issues — minor stays out."""
    actionable = verdict.filtered_for_retry()
    if not actionable:
        return ""
    parts = [
        "REVIEWER FEEDBACK — fix the following issues in this revision:",
    ]
    for i, issue in enumerate(actionable, 1):
        parts.append(
            f"{i}. [{issue.severity.upper()}] {issue.location}\n"
            f"   Problem: {issue.description}\n"
            f"   Fix: {issue.suggested_fix or '(reviewer did not propose a specific fix)'}"
        )
    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# LLM call
# ---------------------------------------------------------------------------


_REVIEW_USER_TEMPLATE = (
    "ARTIFACT_TYPE: {artifact_type}\n"
    "AUDIENCE: {audience}\n"
    "\n"
    "ARTIFACT BODY:\n"
    "---\n"
    "{artifact_text}\n"
    "---\n"
    "\n"
    "SOURCES SUMMARY (the source material the artifact drew on):\n"
    "---\n"
    "{sources_summary}\n"
    "---\n"
    "\n"
    "PRIOR FIRM-GENERATED ARTIFACTS on the same deal / property / topic\n"
    "(retrieved from firm-knowledge with source_type=firm_generated):\n"
    "---\n"
    "{prior_firm_artifacts_summary}\n"
    "---\n"
    "\n"
    "Apply the review checklist. In addition to the standard checks,\n"
    "perform the SELF-CONTRADICTION check: scan the prior firm-generated\n"
    "artifacts above and confirm this new artifact does not contradict\n"
    "any of the firm's prior commitments, conclusions, or positions on\n"
    "the same deal / property / topic without explicitly noting and\n"
    "justifying the change. If you find such a contradiction, raise an\n"
    "issue with code='prior_firm_work_contradiction', severity='major',\n"
    "and a description that names the prior artifact + the specific\n"
    "claim that contradicts it. If no prior firm artifacts are listed\n"
    "above, the check is N/A — do not fabricate one.\n"
    "\n"
    "ISSUE SPECIFICITY — non-negotiable. Every issue you raise at\n"
    "severity 'blocking' or 'major' MUST be actionable:\n"
    "  1. location — a concrete anchor: a section heading, a numbered\n"
    "     paragraph, a table/figure/clause name, or a short quoted\n"
    "     span. NOT 'General', 'Overall', 'Throughout', 'The document'.\n"
    "  2. description — the specific claim/number/quote that is wrong\n"
    "     and why, grounded in the artifact or the sources above. NOT\n"
    "     'unclear', 'needs more detail', 'lacks specificity',\n"
    "     'could be clearer', 'missing information'.\n"
    "If you cannot give BOTH a specific location and concrete evidence,\n"
    "do not raise it as blocking/major — either omit it or file it as\n"
    "'minor'. A vague blocking/major issue is treated as non-actionable\n"
    "noise: it is downgraded automatically and wastes a synthesis retry.\n"
    "\n"
    "Return ONLY the fenced JSON verdict."
)


async def _call_reviewer(
    *, artifact_text: str, artifact_type: str, audience: str,
    sources_summary: str, industry: str | None = None,
    default_tier: str = "expert",
    prior_firm_artifacts_summary: str = "",
) -> tuple[str, str]:
    """One reviewer pass. Returns (raw_text, model_used).

    ``default_tier`` selects the reviewer tier when the loaded agent
    YAML doesn't pin its own ``model_id``. R2 — caller passes the
    tier resolved from the per-type map when the override flag is on;
    pre-R2 behaviour (``expert``) is preserved when the flag is off."""
    from cyrenza.agents.registry import get_registry
    from cyrenza.llm.providers import BlockDelta, stream_with_fallback
    from cyrenza.llm.registry import get_model, resolve_model
    from cyrenza.pipeline.prompt import build_system_prompt

    # Reviewers resolve their tier from the registry so concrete
    # model-ID strings stay out of this file. Pre-R2: always
    # ``expert``. R2: per-artifact-type map with ``expert`` pinned for
    # high-stakes types, ``advanced`` for everything else.
    _default_reviewer_model_id = resolve_model(default_tier).model_id

    try:
        registry = get_registry()
    # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
    except Exception as exc:
        _record_reviewer_failure_class("yaml_missing")
        raise ReviewerSetupError(
            "Agent registry is not loadable; system-reviewer YAML "
            "cannot be resolved."
        ) from exc

    system_prompt: str
    model_id: str
    temperature = 0.0
    max_tokens = 2000

    reviewer_agent_id = _pick_reviewer_agent_id(
        industry, artifact_type=artifact_type,
    )
    agent = registry.get(reviewer_agent_id) if registry is not None else None
    if agent is None:
        # _pick_reviewer_agent_id already falls back to the generic
        # ``system-reviewer`` when a specialist is missing. Reaching
        # here means the GENERIC reviewer YAML is also missing — a
        # deploy bug. Previously the module fell through to a tiny
        # inline prompt that silently pretended to review; Remediation
        # A6 replaces that with a typed error + counter tick so the
        # artifact ships as ``not_reviewed`` (fail-open) rather than
        # ``reviewed-but-by-a-toy``.
        _record_reviewer_failure_class("yaml_missing")
        raise ReviewerSetupError(
            f"Reviewer agent '{reviewer_agent_id}' is not in the "
            "registry. The generic 'system-reviewer' YAML at "
            "cyrenza/agents/definitions/_system/reviewer.yaml MUST "
            "be present for artifact review to function."
        )
    system_prompt = build_system_prompt(agent.spec, [], {})
    model_cfg = agent.spec.get("model") or {}
    model_id = (
        model_cfg.get("model_id") if isinstance(model_cfg, dict) else None
    ) or _default_reviewer_model_id
    if isinstance(model_cfg, dict):
        try:
            temperature = float(model_cfg.get("temperature", 0.0))
        except (TypeError, ValueError):
            temperature = 0.0
        try:
            max_tokens = int(model_cfg.get("max_tokens", 2000))
        except (TypeError, ValueError):
            max_tokens = 2000

    user = _REVIEW_USER_TEMPLATE.format(
        artifact_type=artifact_type or "report",
        audience=audience or "internal_peer",
        artifact_text=artifact_text[:30_000],
        sources_summary=(sources_summary or "(no source summary provided)")[:8_000],
        prior_firm_artifacts_summary=(
            prior_firm_artifacts_summary
            or "(no prior firm-generated artifacts retrieved for this "
               "deal / property / topic — self-contradiction check is N/A)"
        )[:8_000],
    )
    model = get_model(model_id)

    # R1 — cache the reviewer system prompt. The specialist reviewer
    # YAMLs are 6K+ chars (above the 4K cache threshold) and run on
    # every artifact. build_cacheable_system_prompt no-ops on
    # sub-threshold prefixes and on providers that don't advertise
    # ``supports_prompt_cache``, so this is safe for any model.
    cacheable_system: Any = system_prompt
    if getattr(model, "supports_prompt_cache", False):
        from cyrenza.llm.cache_control import build_cacheable_system_prompt
        cacheable_system = build_cacheable_system_prompt(
            cached_prefix=system_prompt,
        )

    # Provider failover (Anthropic→OpenAI→Google). The editorial reviewer
    # must not silently degrade to review_status='not_reviewed' just because
    # one provider is down while others are healthy; the fail-open contract
    # only engages when EVERY provider fails (stream_with_fallback raises).
    parts: list[str] = []
    stream, _active_model, _active_provider = await stream_with_fallback(
        model=model, system_prompt=cacheable_system,
        messages=[{"role": "user", "content": user}],
        tools=None, temperature=temperature, max_tokens=max_tokens,
    )
    async for event in stream:
        if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
            parts.append(event.text)
    return "".join(parts).strip(), model.model_id


# ---------------------------------------------------------------------------
# Output parsing
# ---------------------------------------------------------------------------


_FENCE_RE = re.compile(r"```(?:json)?\s*\n?(?P<body>\{.*?\})\s*\n?```", re.DOTALL)


def _parse_reviewer_output(raw: str, *, reviewer_model: str) -> ReviewerVerdict:
    if not raw:
        return ReviewerVerdict(
            passed=True, parse_failed=True,
            reviewer_model=reviewer_model, raw_text=raw,
        )
    m = _FENCE_RE.search(raw)
    candidate = m.group("body") if m else raw
    candidate = re.sub(r",(\s*[}\]])", r"\1", candidate)

    try:
        data = json.loads(candidate)
    except json.JSONDecodeError:
        return ReviewerVerdict(
            passed=True, parse_failed=True,
            reviewer_model=reviewer_model, raw_text=raw,
        )
    if not isinstance(data, dict):
        return ReviewerVerdict(
            passed=True, parse_failed=True,
            reviewer_model=reviewer_model, raw_text=raw,
        )

    raw_issues = data.get("issues") or []
    issues: list[ReviewIssue] = []
    downgraded_generic = False
    if isinstance(raw_issues, list):
        for it in raw_issues[:10]:   # cap at 10 per the prompt
            if not isinstance(it, dict):
                continue
            sev = str(it.get("severity") or "minor").strip().lower()
            if sev not in SEVERITY_ORDER:
                sev = "minor"
            loc = str(it.get("location") or "")[:200]
            desc = str(it.get("description") or "")[:1000]
            # Generic blocking/major issues never block delivery or
            # trigger a retry — downgrade to minor (kept for audit) and
            # record the suppression. Minor issues are left untouched.
            if sev in {"blocking", "major"} and _is_generic_issue(loc, desc):
                try:
                    from cyrenza.observability.metrics import (
                        record_artifact_reviewer_generic_rejected,
                    )
                    record_artifact_reviewer_generic_rejected(
                        original_severity=sev,
                    )
                # rationale: metrics best-effort; suppression must not raise
                except Exception:
                    pass
                logger.info(
                    "reviewer_generic_issue_downgraded",
                    original_severity=sev,
                    location=loc[:80],
                    description=desc[:160],
                )
                sev = "minor"
                downgraded_generic = True
            issues.append(ReviewIssue(
                severity=sev,
                location=loc,
                description=desc,
                suggested_fix=str(it.get("suggested_fix") or "")[:1000],
                code=str(it.get("code") or "")[:64],
            ))

    # Compute passed authoritatively from the issues — don't trust a
    # claimed ``passed: true`` when we see blocking/major issues.
    explicit_pass = bool(data.get("passed", True))
    has_blocking_or_major = any(
        i.severity in {"blocking", "major"} for i in issues
    )
    # When the only reason the reviewer returned passed=false was
    # blocking/major issues we just downgraded as generic, the verdict
    # is effectively a pass — the artifact ships clean. This is the
    # guard working as designed, NOT a verdict contradiction.
    if downgraded_generic and not has_blocking_or_major:
        explicit_pass = True
    passed = explicit_pass and not has_blocking_or_major

    # Remediation B8 — detect a verdict whose ``passed`` field
    # disagrees with the severity distribution of ``issues``. The two
    # contradictory shapes:
    #   * passed=true + at least one blocking/major issue (downgraded
    #     above to passed=false)
    #   * passed=false + zero blocking/major issues (silently flipped
    #     to passed=true)
    # Both shapes previously shipped without a signal. Phase 1 ticks a
    # counter and logs so ops can chart the rate; Phase 2b promotes
    # the second shape to a typed ReviewerContractError.
    if explicit_pass and has_blocking_or_major:
        try:
            from cyrenza.observability.metrics import (
                record_artifact_reviewer_verdict_contradiction,
            )
            record_artifact_reviewer_verdict_contradiction()
        # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
        except Exception:
            pass
        _record_reviewer_failure_class("contradiction")
        logger.warning(
            "reviewer_verdict_contradiction",
            kind="passed_true_but_major_issue",
            issue_severities=sorted({i.severity for i in issues}),
        )
    elif (not explicit_pass) and not has_blocking_or_major:
        try:
            from cyrenza.observability.metrics import (
                record_artifact_reviewer_verdict_contradiction,
            )
            record_artifact_reviewer_verdict_contradiction()
        # rationale: reviewer fail-open contract; any failure degrades to review_status='not_reviewed'
        except Exception:
            pass
        _record_reviewer_failure_class("contradiction")
        logger.warning(
            "reviewer_verdict_contradiction",
            kind="passed_false_but_no_major",
            issue_severities=sorted({i.severity for i in issues}) or ["<none>"],
        )
        # Remediation Phase 2b (final step) — promote to typed error.
        # The caller (review_artifact) catches ReviewerContractError
        # specifically and surfaces a fail-open ``not_reviewed``
        # verdict so the contradiction is observable end-to-end.
        raise ReviewerContractError(
            "Reviewer verdict contradiction: passed=false with no "
            "blocking/major issues."
        )

    # Capability 2 — optional graded dimensions. Parser tolerates
    # absence AND malformed values (out of range / non-int): each
    # failed extraction leaves the score as None so the quality gate
    # treats it as "not evaluated".
    conviction_score, conviction_rationale = _parse_graded_score(
        data.get("conviction_score"), data.get("conviction_rationale"),
    )
    specificity_score, specificity_rationale = _parse_graded_score(
        data.get("specificity_score"), data.get("specificity_rationale"),
    )

    return ReviewerVerdict(
        passed=passed,
        issues=issues,
        reviewer_model=reviewer_model,
        parse_failed=False,
        raw_text=raw[:8000],
        conviction_score=conviction_score,
        conviction_rationale=conviction_rationale,
        specificity_score=specificity_score,
        specificity_rationale=specificity_rationale,
    )


def _parse_graded_score(
    raw_score: Any, raw_rationale: Any,
) -> tuple[int | None, str]:
    """Coerce a graded 0..10 score + optional rationale from reviewer
    JSON output. Returns ``(None, "")`` when the score is absent,
    non-numeric, or out of range."""
    if raw_score is None:
        return None, ""
    try:
        score = int(raw_score)
    except (TypeError, ValueError):
        return None, ""
    if score < 0 or score > 10:
        return None, ""
    rationale = ""
    if isinstance(raw_rationale, str):
        rationale = raw_rationale.strip()[:500]
    return score, rationale
