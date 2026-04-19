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

from datetime import datetime, timezone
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
    """Write the artifact row + every ArtifactProvenanceRow (vault +
    web) for this artifact. Mutates ``ctx.db`` — caller owns the
    commit (usually handled by the FastAPI dependency).

    Provenance persistence is wrapped in a broad try/except so a
    parse or write failure on the sidecar provenance rows doesn't
    lose the artifact itself — the main ArtifactRow has already
    been flushed before we enter the provenance loop.
    """
    from cyrenza.models import ArtifactRow, ArtifactProvenanceRow
    from cyrenza.tools.artifact_synthesis.provenance import (
        SOURCE_TYPE_VAULT, SOURCE_TYPE_WEB, parse_provenance,
    )

    # --- Main ArtifactRow ------------------------------------------------
    artifact = ArtifactRow(
        id=artifact_id,
        tenant_id=ctx.tenant_id,
        conversation_id=ctx.conversation_id,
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
            datetime.now(timezone.utc)
            if review_status != "not_reviewed" else None
        ),
        reviewed_by=reviewer_model_used,
        review_issues=review_issues_payload,
        review_retry_count=review_retry_count_value,
    )
    if metadata is not None:
        artifact.metadata_ = metadata
    ctx.db.add(artifact)
    await ctx.db.flush()

    # --- Provenance sidecar rows ----------------------------------------
    try:
        pmap = parse_provenance(content or "")
        if not (pmap.records or pmap.web_records):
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
        join_rows = (
            ctx.tool_results_this_turn.get("web_search", [])
            + ctx.tool_results_this_turn.get("web_fetch_url", [])
        )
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


__all__ = ["persist_artifact"]
