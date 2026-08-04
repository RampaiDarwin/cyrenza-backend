"""Tier A2 — batch-pipeline orchestrator with durable checkpoints.

Extracted from ``batch_process.execute`` so the 4-phase body has a
single home that both the tool (happy path) and the worker (recovery
path) can drive. Mechanical extraction — every side-effect the tool
had, this module has, with two additions:

* Per-doc :class:`cyrenza.models.BatchExtractionRow` checkpoints
  written as each extraction completes.
* An idempotent resume: on entry, the orchestrator reads any
  already-checkpointed extractions for the ``batch_run_id`` and
  passes their results into the pipeline so only unseen docs hit
  the LLM again.

The tool keeps its current ``ToolResult`` contract — the
orchestrator returns the same ``dict`` the tool previously built and
the tool wraps it in ``ToolResult.success``.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass
from typing import Any

import structlog
from sqlalchemy import select

from cyrenza.config import get_settings
from cyrenza.models import BatchExtractionRow, VaultFileRow
from cyrenza.observability.metrics import (
    record_batch_extract_success_ratio,
    record_batch_phase_duration,
    record_batch_phase_outcome,
    record_batch_timeout,
)

logger = structlog.get_logger(__name__)


@dataclass
class _SyntheticRow:
    """Minimal duck-typed stand-in for :class:`VaultFileRow` used by
    the pyramid second-pass reduce. The extractor reads ``filename``,
    ``size_bytes``, ``storage_path``, ``document_type`` — nothing more
    — so a dataclass with those fields is enough. ``content_hash`` is
    kept for dedup compatibility (always None for synthetic docs)."""

    id: str
    filename: str
    storage_path: str
    document_type: str
    size_bytes: int
    tenant_id: str
    workspace_id: str
    content_hash: str | None = None


@dataclass
class OrchestratorContext:
    """Lightweight context the orchestrator needs — de-coupled from
    ``ToolContext`` so the scheduler-recovery path (no SSE, no
    progress queue) can populate the same fields from ``BatchRunRow``
    + a worker-opened DB/Redis pair.
    """
    tenant_id: str
    workspace_id: str
    user_id: str
    conversation_id: str | None
    message_id: str | None
    db: Any                 # AsyncSession
    redis: Any
    agent_prompt: str
    agent_name: str
    agent_industry: str
    tool_results_this_turn: dict[str, list[dict[str, Any]]]
    # Progress emitter — ``ToolContext.emit_progress`` when driven by
    # the tool, an async-noop when driven by the worker. Unified
    # signature: ``(phase, percent, message) -> Awaitable[None]``.
    emit_progress: Any


async def _noop_progress(**_kwargs) -> None:
    """Default progress emitter — used by the scheduler-recovery path
    which has no SSE queue."""
    return None


async def _load_existing_checkpoints(
    db, batch_run_id: str,
) -> dict[str, BatchExtractionRow]:
    """Return ``{file_id: BatchExtractionRow}`` for every extraction
    already committed for this run. Drives resume-after-crash."""
    stmt = select(BatchExtractionRow).where(
        BatchExtractionRow.batch_run_id == batch_run_id,
    )
    rows = (await db.execute(stmt)).scalars().all()
    return {r.file_id: r for r in rows}


def _checkpoint_to_document_result(row: BatchExtractionRow):
    """Rehydrate a :class:`DocumentResult` from a checkpoint row so
    the cross-intel layer can treat resumed + fresh extractions
    uniformly."""
    from cyrenza.tools.batch.models import DocumentResult
    return DocumentResult(
        file_id=row.file_id,
        filename=row.filename,
        category_id=row.category_id,
        extracted_data=row.extracted_data,
        confidence=row.confidence or {},
        risk_assessment=row.risk_assessment,
        completeness_score=row.completeness_score,
        content_truncated=bool(row.content_truncated),
        error=row.error,
        processing_time_ms=row.processing_time_ms or 0.0,
    )


async def _write_checkpoint(
    db, batch_run_id: str, tenant_id: str, result,
) -> None:
    """Persist one :class:`DocumentResult` as a
    :class:`BatchExtractionRow`. Upsert-by-unique-index — a second
    write for the same ``(batch_run_id, file_id)`` is a no-op."""
    try:
        row = BatchExtractionRow(
            batch_run_id=batch_run_id,
            tenant_id=tenant_id,
            file_id=result.file_id,
            category_id=result.category_id,
            filename=result.filename or result.file_id,
            extracted_data=result.extracted_data,
            confidence=result.confidence or {},
            risk_assessment=result.risk_assessment,
            completeness_score=result.completeness_score,
            content_truncated=bool(result.content_truncated),
            error=result.error,
            processing_time_ms=float(result.processing_time_ms or 0.0),
        )
        db.add(row)
        await db.flush()
    # rationale: checkpoint write best-effort — losing one row still leaves the
    # in-memory result available for the current run; the next retry will
    # re-extract only the missing rows.
    except Exception as exc:
        logger.warning(
            "batch_checkpoint_write_failed",
            batch_run_id=batch_run_id, file_id=result.file_id,
            error=str(exc)[:200],
        )


async def run_batch_pipeline(
    *,
    batch_run_id: str,
    ctx: OrchestratorContext,
    file_ids: list[str],
    instruction: str,
    generate_spreadsheet: bool = True,
    synthetic_content: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Execute the 4-phase batch pipeline with durable per-doc
    checkpoints. Returns the same dict shape ``batch_process`` used
    to build; the caller wraps in ``ToolResult.success``.

    ``synthetic_content`` (Tier E2) — when populated, the extractor
    treats those file_ids as synthetic documents (text supplied inline,
    no vault read). Used only by the hierarchical pyramid reduce.

    Any exception propagates — the caller owns the try/except so the
    tool path can wrap in ``ToolResult.error`` and the worker path can
    update ``BatchRunRow.status='retrying'`` + reschedule.
    """
    from cyrenza.tools.batch.cross_intel import run_cross_document_intelligence
    from cyrenza.tools.batch.extractor import extract_all_documents
    from cyrenza.tools.batch.planner import create_extraction_plan
    from cyrenza.tools.batch.synthesizer import generate_xlsx

    settings = get_settings()
    industry = ctx.agent_industry or "unknown"
    progress_log: list[dict[str, Any]] = []
    synthetic_content = synthetic_content or {}

    # Fetch file rows (tenant + workspace scoped). For synthetic docs
    # (Tier E2 pyramid reduce), there is no vault row — we construct
    # a lightweight in-memory stand-in so the extractor's row-lookup
    # code path doesn't need to branch.
    real_file_ids = [
        fid for fid in file_ids if fid not in synthetic_content
    ]
    file_rows: dict[str, Any] = {}
    if real_file_ids:
        stmt = select(VaultFileRow).where(
            VaultFileRow.id.in_(real_file_ids),
            VaultFileRow.tenant_id == ctx.tenant_id,
            VaultFileRow.workspace_id == ctx.workspace_id,
        )
        file_rows_res = await ctx.db.execute(stmt)
        file_rows = {row.id: row for row in file_rows_res.scalars().all()}

    # Synthetic rows — one per cluster summary fed into the pyramid
    # reduce. Size proxy drives the extractor's tier-for-size helper.
    for fid, text in synthetic_content.items():
        file_rows[fid] = _SyntheticRow(
            id=fid,
            filename=f"synthetic_{fid}.txt",
            storage_path="",
            document_type="txt",
            size_bytes=len(text.encode("utf-8")),
            tenant_id=ctx.tenant_id,
            workspace_id=ctx.workspace_id,
            content_hash=None,
        )

    # Load any extractions the previous attempt(s) already completed.
    # The keys are file_ids that the extractor can safely skip.
    existing_checkpoints = await _load_existing_checkpoints(
        ctx.db, batch_run_id,
    )
    if existing_checkpoints:
        logger.info(
            "batch_resume_from_checkpoints",
            batch_run_id=batch_run_id,
            already_done=len(existing_checkpoints),
            total=len(file_ids),
        )

    # Phase 1: Plan
    await ctx.emit_progress(
        phase="plan", percent=0.0,
        message=f"Classifying {len(file_rows)} documents",
    )
    phase_start = time.monotonic()
    plan = await create_extraction_plan(
        file_rows=list(file_rows.values()),
        user_instruction=instruction,
        agent_prompt=ctx.agent_prompt,
        agent_industry=ctx.agent_industry,
        # Tier D1 #14 — enables prior-patterns retrieval from firm RAG.
        tenant_id=ctx.tenant_id, user_id=ctx.user_id,
        workspace_id=ctx.workspace_id, db=ctx.db,
    )
    plan_s = time.monotonic() - phase_start
    plan_ms = round(plan_s * 1000, 1)
    record_batch_phase_duration(
        phase="plan", seconds=plan_s, agent_industry=industry,
    )
    record_batch_phase_outcome(phase="plan", status="success")
    progress_log.append({
        "phase": "plan", "ms": plan_ms, "categories": len(plan.categories),
    })
    await ctx.emit_progress(
        phase="plan", percent=25.0,
        message=f"{len(plan.categories)} categories, {plan.total_documents} docs",
    )
    logger.info(
        "batch_plan_complete",
        categories=len(plan.categories),
        total=plan.total_documents, summary=plan.summary,
        duration_ms=plan_ms,
    )

    # Phase 2: Extract (with overall timeout + resume).
    await ctx.emit_progress(
        phase="extract", percent=25.0,
        message=f"Extracting from {plan.total_documents} documents",
    )
    phase_start = time.monotonic()
    truncated_by_timeout = False
    fresh_results: list = []
    try:
        fresh_results = await asyncio.wait_for(
            extract_all_documents(
                plan=plan,
                file_rows=file_rows,
                agent_prompt=ctx.agent_prompt,
                skip_file_ids=set(existing_checkpoints.keys()),
                synthetic_content=synthetic_content or None,
            ),
            timeout=settings.batch_total_timeout_seconds,
        )
    except TimeoutError:
        truncated_by_timeout = True
        record_batch_timeout(agent_industry=industry)
        logger.warning(
            "batch_extract_total_timeout",
            batch_run_id=batch_run_id,
            timeout_s=settings.batch_total_timeout_seconds,
            file_count=len(file_ids),
        )

    # Write checkpoints for each fresh result before anything that
    # can fail downstream (XLSX rendering, cross-intel LLM call).
    for r in fresh_results:
        await _write_checkpoint(ctx.db, batch_run_id, ctx.tenant_id, r)

    # Combine resumed + fresh into the shape cross-intel + XLSX expect.
    results = [
        _checkpoint_to_document_result(row)
        for row in existing_checkpoints.values()
    ] + list(fresh_results)

    extract_s = time.monotonic() - phase_start
    extract_ms = round(extract_s * 1000, 1)
    successful = [r for r in results if r.extracted_data]
    failed = [r for r in results if r.error]
    record_batch_phase_duration(
        phase="extract", seconds=extract_s, agent_industry=industry,
    )
    record_batch_phase_outcome(
        phase="extract",
        status="error" if truncated_by_timeout else "success",
    )
    if results:
        record_batch_extract_success_ratio(
            ratio=len(successful) / len(results),
            agent_industry=industry,
        )
    progress_log.append({
        "phase": "extract", "ms": extract_ms,
        "successful": len(successful), "failed": len(failed),
        "resumed": len(existing_checkpoints),
        "truncated_by_timeout": truncated_by_timeout,
    })
    await ctx.emit_progress(
        phase="extract", percent=60.0,
        message=f"{len(successful)} succeeded, {len(failed)} failed"
        + (" (timed out)" if truncated_by_timeout else ""),
    )

    # Phase 3a: XLSX + canonical artifact persistence.
    await ctx.emit_progress(
        phase="synthesize", percent=60.0,
        message="Generating XLSX spreadsheet",
    )
    phase_start = time.monotonic()
    xlsx_url: str | None = None
    xlsx_artifact_id: str | None = None
    xlsx_persistence_error: str | None = None
    integrity_failure_detail: str | None = None

    if generate_spreadsheet and results:
        xlsx_bytes = await generate_xlsx(results, plan)
        if xlsx_bytes:
            from cyrenza.tools.artifact_integrity import verify_artifact_produced
            integrity = verify_artifact_produced(
                file_bytes=xlsx_bytes, synthesis_used=False, format="xlsx",
            )
            if not integrity.ok:
                integrity_failure_detail = integrity.detail
                logger.error(
                    "batch_xlsx_integrity_failed",
                    batch_run_id=batch_run_id, detail=integrity.detail,
                )
                record_batch_phase_outcome(phase="xlsx", status="error")
            else:
                try:
                    from cyrenza.knowledge.ingest import (
                        ArtifactIngestInput,
                        enqueue_firm_knowledge_ingest,
                    )
                    from cyrenza.tools._artifact_persistence import persist_artifact
                    from cyrenza.vault.storage import store_artifact

                    new_id = str(uuid.uuid4())
                    title = f"Batch Analysis — {len(successful)} documents"
                    filename = f"batch_analysis_{new_id[:8]}.xlsx"

                    storage_path, download_url = await store_artifact(
                        artifact_id=new_id, filename=filename,
                        content=xlsx_bytes, tenant_id=ctx.tenant_id,
                    )

                    # ``persist_artifact`` uses ``ctx.db`` /
                    # ``ctx.conversation_id`` / ``ctx.message_id`` from
                    # the object we hand it — the OrchestratorContext
                    # shape mirrors those fields so no re-wiring
                    # needed.
                    await persist_artifact(
                        ctx=ctx, artifact_id=new_id, title=title, fmt="xlsx",
                        storage_path=storage_path, download_url=download_url,
                        file_bytes=xlsx_bytes, content="",
                        args={}, synthesis_used=False, synthesis_result=None,
                        review_status="not_reviewed", reviewer_model_used=None,
                        review_issues_payload=None, review_retry_count_value=0,
                        prov_resolution_report=None,
                        metadata={
                            "source": "batch_process",
                            "batch_run_id": batch_run_id,
                            "file_ids": list(file_rows.keys()),
                            "category_count": len(plan.categories),
                            "target_count": len(successful),
                            "failed_count": len(failed),
                        },
                    )

                    await enqueue_firm_knowledge_ingest(
                        ArtifactIngestInput(
                            artifact_id=new_id, tenant_id=ctx.tenant_id,
                            user_id=ctx.user_id,
                            workspace_id=ctx.workspace_id,
                            agent_id=ctx.agent_name or "batch_process",
                            title=title, content="",
                            artifact_type="batch_analysis",
                            audience="internal",
                            format="xlsx", had_user_edits=False,
                            was_rejected=False,
                            conversation_id=ctx.conversation_id,
                        ),
                        db=ctx.db,
                    )

                    xlsx_url = download_url
                    xlsx_artifact_id = new_id
                # rationale: batch orchestrator guard; persistence errors do
                # not block the return of extracted results
                except Exception as exc:
                    xlsx_persistence_error = str(exc)[:300]
                    logger.warning(
                        "batch_xlsx_persistence_failed",
                        batch_run_id=batch_run_id,
                        error=xlsx_persistence_error,
                    )

    # If integrity failed, raise so the caller can return ToolResult.error.
    if integrity_failure_detail is not None:
        raise IntegrityGateFailure(integrity_failure_detail)

    xlsx_s = time.monotonic() - phase_start
    xlsx_ms = round(xlsx_s * 1000, 1)
    record_batch_phase_duration(
        phase="xlsx", seconds=xlsx_s, agent_industry=industry,
    )
    record_batch_phase_outcome(
        phase="xlsx",
        status="error" if xlsx_persistence_error else "success",
    )
    progress_log.append({"phase": "xlsx", "ms": xlsx_ms})
    await ctx.emit_progress(
        phase="synthesize", percent=85.0,
        message="XLSX ready" if xlsx_url else "XLSX skipped",
    )

    # Phase 3b: cross-document intelligence.
    await ctx.emit_progress(
        phase="cross_intel", percent=85.0,
        message="Cross-document analysis",
    )
    phase_start = time.monotonic()
    cross_intel = await run_cross_document_intelligence(
        results, plan, ctx.agent_prompt,
    )
    intel_s = time.monotonic() - phase_start
    intel_ms = round(intel_s * 1000, 1)
    record_batch_phase_duration(
        phase="cross_intel", seconds=intel_s, agent_industry=industry,
    )
    record_batch_phase_outcome(phase="cross_intel", status="success")
    progress_log.append({"phase": "cross_intel", "ms": intel_ms})
    await ctx.emit_progress(
        phase="done", percent=100.0,
        message=f"Complete — {len(successful)} docs processed",
    )

    ci: dict[str, Any] = {}
    if cross_intel.statistical:
        s = cross_intel.statistical
        ci["statistical_summary"] = {
            "field_distributions": s.field_distributions,
            "categorical_frequencies": s.categorical_frequencies,
            "completeness_by_document": s.completeness_by_document,
        }
    if cross_intel.comparative:
        ci["comparison_matrix"] = {
            "fields": cross_intel.comparative.fields,
            "documents": cross_intel.comparative.documents,
            "rankings": cross_intel.comparative.rankings,
        }
    if cross_intel.insights:
        ci["insights"] = cross_intel.insights

    flags = (
        cross_intel.statistical.consistency_flags[:50]
        if cross_intel.statistical else []
    )

    return {
        "batch_run_id": batch_run_id,
        "plan_summary": plan.summary,
        "categories": [
            {
                "id": c.category_id, "name": c.display_name,
                "file_count": len(c.file_ids),
                "role": c.role.value if hasattr(c.role, "value") else c.role,
            }
            for c in plan.categories
        ],
        "total_processed": len(successful),
        "total_failed": len(failed),
        "resumed_from_checkpoint": len(existing_checkpoints),
        "results": [
            {
                "file_id": r.file_id, "filename": r.filename,
                "category": r.category_id, "extracted_data": r.extracted_data,
                "confidence": r.confidence, "risk_assessment": r.risk_assessment,
                "completeness_score": r.completeness_score,
                "content_truncated": r.content_truncated,
            }
            for r in successful
        ],
        "errors": [
            {"file_id": r.file_id, "filename": r.filename, "error": r.error}
            for r in failed
        ],
        "cross_document_intelligence": ci,
        "consistency_flags": flags,
        "spreadsheet_url": xlsx_url,
        "artifact_id": xlsx_artifact_id,
        "persistence_error": xlsx_persistence_error,
        "truncated_by_timeout": truncated_by_timeout,
        "progress_log": progress_log,
    }


class IntegrityGateFailure(Exception):  # noqa: N818 - established public API
    """Raised when the batch XLSX fails the integrity gate. Caller
    translates into ``ToolResult.error`` / ``BatchRunRow.status='failed'``.
    """


__all__ = [
    "IntegrityGateFailure",
    "OrchestratorContext",
    "run_batch_pipeline",
]
