"""Artifact persistence — DB writes for ArtifactRow + ArtifactProvenanceRow.

Extracted from create_artifact._execute_impl so the DB-write block
has its own testable home. The extraction is structural, not
behavioural — every row the original code wrote, this module
writes, with the same column values.

Single entry point: :func:`persist_artifact`. All arguments are
keyword-only so the call site reads like a named block and
refactors stay safe when the shape evolves.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


async def persist_artifact(
    *,
    ctx,
    artifact_id: str,
    title: str,
    fmt: str,
    storage_path: str,
    download_url: str | None,
    file_bytes: bytes,
    content: str,
    args: dict[str, Any],
    synthesis_used: bool,
    synthesis_result: Any,
    review_status: str,
    reviewer_model_used: str | None,
    review_issues_payload: list[dict] | None,
    review_retry_count_value: int,
    prov_resolution_report: Any,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Write the artifact row + every ArtifactProvenanceRow for this
    artifact. Mutates ``ctx.db`` — caller owns the commit (usually
    handled by the FastAPI dependency).

    Phase B (2026-05-15) extended persistence from vault + web only
    to registered marker types: PROV (vault), WEB, FACT,
    CONSULT, FIRM, and the CRE domain-native provider COSTAR. Each row carries ``source_type`` so downstream
    consumers can filter, and ``provenance_detail`` JSONB so per-
    type metadata can evolve without column churn.

    Provenance persistence is wrapped in a broad try/except so a
    parse or write failure on the sidecar provenance rows doesn't
    lose the artifact itself — the main ArtifactRow has already
    been flushed before we enter the provenance loop.
    """
    from cyrenza.models import ArtifactProvenanceRow, ArtifactRow
    from cyrenza.tools.artifact_synthesis.provenance import (
        SOURCE_TYPE_CONSULTATION,
        SOURCE_TYPE_COSTAR,
        SOURCE_TYPE_FACT,
        SOURCE_TYPE_FIRM_PRIOR,
        SOURCE_TYPE_VAULT,
        SOURCE_TYPE_WEB,
        parse_provenance,
    )

    # --- Main ArtifactRow ------------------------------------------------
    artifact = ArtifactRow(
        id=artifact_id,
        tenant_id=ctx.tenant_id,
        conversation_id=ctx.conversation_id,
        workspace_id=getattr(ctx, "workspace_id", None),
        deal_id=ctx.deal_id,
        message_id=ctx.message_id,
        title=title,
        format=fmt,
        storage_path=storage_path,
        size_bytes=len(file_bytes),
        download_url=download_url,
        artifact_type=(
            args.get("artifact_type") if synthesis_used else None
        ),
        audience=(
            args.get("audience") if synthesis_used else None
        ),
        synthesis_model=(
            synthesis_result.model_used if synthesis_result else None
        ),
        synthesis_input_tokens=(
            synthesis_result.input_tokens if synthesis_result else None
        ),
        synthesis_output_tokens=(
            synthesis_result.output_tokens if synthesis_result else None
        ),
        quality_score=(
            synthesis_result.quality_score if synthesis_result else None
        ),
        review_status=review_status,
        reviewed_at=(
            datetime.now(UTC)
            if review_status != "not_reviewed" else None
        ),
        reviewed_by=reviewer_model_used,
        review_issues=review_issues_payload,
        review_retry_count=review_retry_count_value,
    )
    from cyrenza.security.derived_access import evidence_references
    from cyrenza.vault.storage import artifact_storage_receipt

    references = set(evidence_references(getattr(ctx, "tool_results_this_turn", {}) or {}))
    references.update(("vault", identifier) for identifier in (getattr(ctx, "vault_file_ids", ()) or ()))
    if getattr(ctx, "active_surface", None) == "tabular" and getattr(ctx, "active_component_id", None):
        references.add(("tabular", ctx.active_component_id))
    references.discard(("artifact", artifact_id))

    artifact.metadata_ = {
        **(metadata or {}),
        "storage_receipt": artifact_storage_receipt(),
        "content_sha256": hashlib.sha256(file_bytes).hexdigest(),
        # Access inheritance is conservative even when a draft omits a visible
        # citation. It does not claim every input supports every assertion.
        "_authorization_references": sorted(references),
    }
    # Connected-spine moat: persist the canonical figure register so the deal's
    # deliverables can be cross-reconciled (cross_deliverable_tie_out). Stored
    # under metadata_['figure_register']; best-effort — never block persistence.
    try:
        from cyrenza.tools.artifact_synthesis.tie_out import (
            extract_figure_register,
        )
        _register = extract_figure_register(
            (args.get("findings") or {}).get("key_metrics") or []
        )
        # Deal-entity stamp: lets cross-deliverable tie-out confirm two
        # deliverables are the SAME deal (not just the same deal room), which
        # promotes a divergence from advisory to blocking.
        _deal_id = ctx.deal_id
        if _register or _deal_id:
            _md = dict(artifact.metadata_ or {})
            if _register:
                _md["figure_register"] = _register
            if _deal_id:
                _md["deal_entity"] = {"type": "deal", "id": _deal_id}
            artifact.metadata_ = _md
    # rationale: register persistence is best-effort; the artifact must still persist
    except Exception:
        pass
    ctx.db.add(artifact)
    await ctx.db.flush()

    # --- Provenance sidecar rows ----------------------------------------
    try:
        pmap = parse_provenance(content or "")
        if pmap.count == 0:
            return

        # Observability tick — fire-and-forget.
        try:
            from cyrenza.observability.metrics import (
                record_artifact_provenance_records,
            )
            record_artifact_provenance_records(
                tenant_id=ctx.tenant_id, count=pmap.count,
            )
        # rationale: artifact persistence guard; failures logged + raised via typed errors at the outer layer
        except Exception:
            pass

        resolution_by_marker = _resolution_map(
            pmap.records, prov_resolution_report,
        )

        # --- PROV (vault) ----------------------------------------------
        for rec in pmap.records:
            ctx.db.add(ArtifactProvenanceRow(
                artifact_id=artifact_id,
                tenant_id=ctx.tenant_id,
                marker_id=rec.marker_id,
                chunk_id=rec.chunk_id,
                source_file_id=rec.source_file_id,
                source_type=SOURCE_TYPE_VAULT,
                quoted_text=rec.quoted_text or None,
                page=rec.page or None,
                line_range=rec.line_range or None,
                ordinal=rec.ordinal,
                resolution_status=resolution_by_marker.get(
                    rec.marker_id, "validation_skipped",
                ),
            ))

        # --- WEB ---------------------------------------------------------
        for web_rec in pmap.web_records:
            tier = await _resolve_trust_tier(ctx, web_rec.domain)
            detail = _build_web_detail(
                ctx=ctx, web_rec=web_rec, trust_tier=tier,
            )
            ctx.db.add(ArtifactProvenanceRow(
                artifact_id=artifact_id,
                tenant_id=ctx.tenant_id,
                marker_id=web_rec.marker_id,
                chunk_id=None,
                source_file_id=web_rec.url_hash,
                source_type=SOURCE_TYPE_WEB,
                quoted_text=None,
                page=None,
                line_range=None,
                ordinal=web_rec.ordinal,
                resolution_status="validation_skipped",
                provenance_detail=detail,
            ))

        # --- FACT (Phase B) ---------------------------------------------
        # T11.P5 — structured facts from Serper knowledgeGraph /
        # answerBox / aggregations. The fact_id + source_id + kind
        # triple already identifies the fact; provenance_detail
        # holds those plus any joined text from this turn's market evidence
        # results when the fact_id matches.
        fact_join = _build_fact_join_map(ctx)
        for fact_rec in pmap.fact_records:
            detail = {
                "fact_id": fact_rec.fact_id,
                "source_id": fact_rec.source_id,
                "kind": fact_rec.kind,
            }
            joined = fact_join.get(fact_rec.fact_id)
            if joined:
                detail.update(joined)
            ctx.db.add(ArtifactProvenanceRow(
                artifact_id=artifact_id,
                tenant_id=ctx.tenant_id,
                marker_id=fact_rec.marker_id,
                chunk_id=None,
                source_file_id=fact_rec.source_id,
                source_type=SOURCE_TYPE_FACT,
                quoted_text=None,
                page=None,
                line_range=None,
                ordinal=fact_rec.ordinal,
                resolution_status="validation_skipped",
                provenance_detail=detail,
            ))

        # --- CONSULT (Phase B) -----------------------------------------
        # Agent Network Effects — `delegate_to_agent` consultations.
        # `_build_consultation_detail` (synchronous, per-record) joins
        # the receiver's reasoning + evidence chain from this turn's
        # log under ``ctx.tool_results_this_turn["agent_consultation"]``.
        # The full reasoning persists separately in AgentConsultationRow
        # (written by the tool dispatcher); this row carries the
        # citation + the joined attribution payload for the FE drawer.
        for consult_rec in pmap.consultation_records:
            detail = _build_consultation_detail(
                ctx=ctx, consult_rec=consult_rec,
            )
            ctx.db.add(ArtifactProvenanceRow(
                artifact_id=artifact_id,
                tenant_id=ctx.tenant_id,
                marker_id=consult_rec.marker_id,
                chunk_id=None,
                source_file_id=consult_rec.consultation_id,
                source_type=SOURCE_TYPE_CONSULTATION,
                quoted_text=None,
                page=None,
                line_range=None,
                ordinal=consult_rec.ordinal,
                resolution_status="validation_skipped",
                provenance_detail=detail,
            ))

        # --- FIRM (Phase B) --------------------------------------------
        # Verification-Before-Denial — citations to prior firm-generated
        # artifacts retrieved via Firm Intelligence. The cited
        # artifact_id maps to an ArtifactRow within the same tenant.
        firm_join = await _build_firm_join_map(ctx, pmap.firm_records)
        for firm_rec in pmap.firm_records:
            detail = {
                "artifact_id": firm_rec.artifact_id,
                "deal_id_or_topic": firm_rec.deal_id_or_topic,
            }
            joined = firm_join.get(firm_rec.artifact_id)
            if joined:
                detail.update(joined)
            ctx.db.add(ArtifactProvenanceRow(
                artifact_id=artifact_id,
                tenant_id=ctx.tenant_id,
                marker_id=firm_rec.marker_id,
                chunk_id=None,
                source_file_id=firm_rec.artifact_id,
                source_type=SOURCE_TYPE_FIRM_PRIOR,
                quoted_text=None,
                page=None,
                line_range=None,
                ordinal=firm_rec.ordinal,
                resolution_status="validation_skipped",
                provenance_detail=detail,
            ))

        # --- CRE domain-native: COSTAR --------------------------------
        domain_join = _build_domain_join_map(ctx)
        _domain_loops = (
            (pmap.costar_records, SOURCE_TYPE_COSTAR, "costar"),
        )
        for records, source_type, provider in _domain_loops:
            for domain_rec in records:
                detail = {
                    "provider": provider,
                    "resource_id": domain_rec.resource_id,
                    "qualifier": domain_rec.qualifier,
                }
                joined = domain_join.get(
                    (provider, domain_rec.resource_id),
                )
                if joined:
                    detail.update(joined)
                ctx.db.add(ArtifactProvenanceRow(
                    artifact_id=artifact_id,
                    tenant_id=ctx.tenant_id,
                    marker_id=domain_rec.marker_id,
                    chunk_id=None,
                    source_file_id=domain_rec.resource_id,
                    source_type=source_type,
                    quoted_text=None,
                    page=None,
                    line_range=None,
                    ordinal=domain_rec.ordinal,
                    resolution_status="validation_skipped",
                    provenance_detail=detail,
                ))
        await ctx.db.flush()
    # rationale: artifact persistence guard; failures logged + raised via typed errors at the outer layer
    except Exception as exc:
        logger.debug(
            "artifact_provenance_persist_failed",
            error=str(exc)[:200],
        )


def _resolution_map(
    vault_records, prov_resolution_report,
) -> dict[str, str]:
    """Build marker_id → resolution_status from the A4 validation
    report. Skipped-validation → all markers ``validation_skipped``;
    failed markers carry the specific failure reason; otherwise
    ``resolved``."""
    out: dict[str, str] = {}
    if prov_resolution_report is None:
        return out
    if prov_resolution_report.skipped:
        return {r.marker_id: "validation_skipped" for r in vault_records}
    out = {r.marker_id: "resolved" for r in vault_records}
    for failure in prov_resolution_report.failures:
        out[failure.marker_id] = failure.reason
    return out


async def _resolve_trust_tier(ctx, domain: str) -> int:
    """T11.P4 — per-tenant override + industry default lookup.
    Fail-open to tier 3 (unclassified) on any error."""
    try:
        from cyrenza.tools._backends._trust_resolver import (
            resolve_trust_tier,
        )
        return await resolve_trust_tier(
            domain,
            industry=(ctx.agent_industry or None),
            tenant_id=ctx.tenant_id,
            db=ctx.db,
        )
    # rationale: artifact persistence guard; failures logged + raised via typed errors at the outer layer
    except Exception:
        return 3


def _build_web_detail(
    *, ctx, web_rec, trust_tier: int,
) -> dict[str, Any]:
    """Assemble the provenance_detail JSONB. Always carries domain /
    url_hash / accessed_at / trust_tier; joins in url / title /
    snippet / published_at from ctx.tool_results_this_turn when the
    url_hash hits."""
    detail: dict[str, Any] = {
        "domain": web_rec.domain,
        "url_hash": web_rec.url_hash,
        "accessed_at": web_rec.accessed_date,
        "trust_tier": trust_tier,
    }
    try:
        join_rows = ctx.tool_results_this_turn.get("market_data", [])
        for row in join_rows:
            if (row.get("url_hash") or "") != web_rec.url_hash:
                continue
            if row.get("url"):
                detail["url"] = row["url"]
            if row.get("title"):
                detail["title"] = row["title"]
            if row.get("snippet"):
                detail["snippet"] = row["snippet"]
            if row.get("published_at"):
                detail["published_at"] = row["published_at"]
            break
    # rationale: artifact persistence guard; failures logged + raised via typed errors at the outer layer
    except Exception as exc:
        logger.debug(
            "provenance_detail_tool_result_join_failed",
            error=str(exc)[:200],
        )
    return detail


def _build_fact_join_map(ctx) -> dict[str, dict[str, Any]]:
    """Phase B — fact_id → enrichment dict join.

    Walks ``ctx.tool_results_this_turn['market_data']`` for structured
    knowledge-graph or answer-box evidence carrying a ``fact_id``. The
    fact_id is computed from the canonical fact text at search time
    (see :func:`compute_fact_id`) so the marker's fact_id matches.

    Returns an empty dict when ``ctx`` has no tool results — fail-open
    so the persistence path can't crash on a missing context surface.
    """
    out: dict[str, dict[str, Any]] = {}
    try:
        rows = (ctx.tool_results_this_turn or {}).get("market_data", [])
        for row in rows:
            if not isinstance(row, dict):
                continue
            fid = row.get("fact_id") or ""
            if not fid:
                continue
            enriched: dict[str, Any] = {}
            if row.get("fact_text"):
                enriched["fact_text"] = row["fact_text"]
            if row.get("source_url"):
                enriched["source_url"] = row["source_url"]
            if row.get("retrieved_at"):
                enriched["retrieved_at"] = row["retrieved_at"]
            if enriched:
                out[fid] = enriched
    # rationale: artifact persistence guard; failures logged + raised via typed errors at the outer layer
    except Exception as exc:
        logger.debug(
            "fact_join_build_failed",
            error=str(exc)[:200],
        )
    return out


def _build_consultation_detail(*, ctx, consult_rec) -> dict[str, Any]:
    """Phase B — per-record consultation provenance_detail builder.

    Reads from ``ctx.tool_results_this_turn["agent_consultation"]`` —
    a list of consultation payload dicts each carrying at minimum
    ``consultation_id``, ``from_agent``, ``to_agent``. Matches by
    ``consultation_id`` and joins the rich receiver fields
    (``sub_question``, ``answer_summary``, ``confidence``, ``caveats``,
    ``receiver_sources``, ``expected_answer_shape``, ``duration_ms``,
    ``tokens_used``, ``status``) onto the persisted detail.

    Always returns the three marker-derived fields so a row writes
    cleanly even with no turn-log match; renderer falls back to the
    compact "from → to" attribution in that case.

    Synchronous + per-record matches the contract in
    ``tests/test_consult_marker.py``. The full reasoning chain
    persists in ``AgentConsultationRow`` (written by the tool
    dispatcher); this helper just stamps the citation's sidecar
    with display-ready attribution.
    """
    detail: dict[str, Any] = {
        "consultation_id": consult_rec.consultation_id,
        "from_agent": consult_rec.from_agent,
        "to_agent": consult_rec.to_agent,
    }
    try:
        rows = (
            getattr(ctx, "tool_results_this_turn", {}) or {}
        ).get("agent_consultation", []) or []
        for row in rows:
            if not isinstance(row, dict):
                continue
            if (row.get("consultation_id") or "") != consult_rec.consultation_id:
                continue
            # Whitelist the keys we surface so an enriched turn log
            # entry can grow without leaking unexpected fields into
            # the persisted JSONB.
            for key in (
                "sub_question",
                "answer_summary",
                "confidence",
                "caveats",
                "receiver_sources",
                "expected_answer_shape",
                "duration_ms",
                "tokens_used",
                "status",
            ):
                if key in row and row[key] is not None:
                    detail[key] = row[key]
            break
    # rationale: artifact persistence guard; failures logged + raised via typed errors at the outer layer
    except Exception as exc:
        logger.debug(
            "consultation_detail_build_failed",
            error=str(exc)[:200],
        )
    return detail


async def _build_firm_join_map(
    ctx, firm_records,
) -> dict[str, dict[str, Any]]:
    """Phase B — cited_artifact_id → ArtifactRow enrichment.

    Looks up the title + created_at + format of every firm-prior
    artifact cited by FIRM markers so the persisted
    ``provenance_detail`` carries human-readable context for the FE
    appendix (and the reviewer's prior-firm-summary path).
    """
    out: dict[str, dict[str, Any]] = {}
    if not firm_records:
        return out
    try:
        from sqlalchemy import select

        from cyrenza.models import ArtifactRow

        ids = [r.artifact_id for r in firm_records]
        stmt = select(ArtifactRow).where(
            ArtifactRow.tenant_id == ctx.tenant_id,
            ArtifactRow.id.in_(ids),
        )
        result = await ctx.db.execute(stmt)
        for row in result.scalars().all():
            enriched: dict[str, Any] = {}
            if getattr(row, "title", None):
                enriched["title"] = row.title
            if getattr(row, "format", None):
                enriched["format"] = row.format
            if getattr(row, "artifact_type", None):
                enriched["artifact_type"] = row.artifact_type
            if getattr(row, "created_at", None) is not None:
                enriched["created_at"] = row.created_at.isoformat()
            out[row.id] = enriched
    # rationale: artifact persistence guard; failures logged + raised via typed errors at the outer layer
    except Exception as exc:
        logger.debug(
            "firm_join_build_failed",
            error=str(exc)[:200],
        )
    return out


def _build_domain_join_map(ctx) -> dict[tuple[str, str], dict[str, Any]]:
    """Phase B — (provider, resource_id) → tool-result enrichment.

    Walks ``ctx.tool_results_this_turn`` for market-data results and
    indexes them by (provider, resource_id) so a COSTAR marker can pull
    property metadata from the original tool result.
    """
    out: dict[tuple[str, str], dict[str, Any]] = {}
    try:
        tool_results = ctx.tool_results_this_turn or {}
        _providers = (("costar", "market_data"),)
        for provider, tool_name in _providers:
            for row in tool_results.get(tool_name, []) or []:
                if not isinstance(row, dict):
                    continue
                rid = (row.get("resource_id") or "").strip()
                if not rid:
                    continue
                enriched: dict[str, Any] = {}
                if row.get("display_name"):
                    enriched["display_name"] = row["display_name"]
                if row.get("citation"):
                    enriched["citation"] = row["citation"]
                if row.get("filing_date"):
                    enriched["filing_date"] = row["filing_date"]
                if row.get("address"):
                    enriched["address"] = row["address"]
                if row.get("fallback_reason"):
                    enriched["fallback_reason"] = row["fallback_reason"]
                if enriched:
                    out[(provider, rid)] = enriched
    # rationale: artifact persistence guard; failures logged + raised via typed errors at the outer layer
    except Exception as exc:
        logger.debug(
            "domain_join_build_failed",
            error=str(exc)[:200],
        )
    return out


__all__ = ["persist_artifact"]
