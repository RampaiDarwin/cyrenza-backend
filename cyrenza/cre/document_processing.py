"""Durable orchestration for Deal-document production.

Vault ingestion proves that a file is safe and recoverable.  This module owns
the next boundary: deterministic specialist tables followed by governed
document interpretation.  A database row is committed before execution is
spawned, so a process exit cannot silently lose the assignment.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import and_, or_, select, update

from cyrenza.db_typing import affected_rows
from cyrenza.models import (
    DealDocumentInterpretationRunRow,
    DealDocumentRow,
    VaultFileRow,
)

logger = structlog.get_logger(__name__)

_ACTIVE_STATUSES = frozenset({"queued", "processing", "retrying"})
_BACKOFF_BASE_SECONDS = 60
_BACKOFF_MAX_SECONDS = 3600


async def enqueue_deal_document_processing(
    session,
    *,
    document: DealDocumentRow,
    force: bool = False,
) -> DealDocumentInterpretationRunRow:
    """Persist one idempotent processing job in the caller's transaction."""
    if not force:
        existing = await session.scalar(
            select(DealDocumentInterpretationRunRow)
            .where(
                DealDocumentInterpretationRunRow.deal_document_id == document.id,
                DealDocumentInterpretationRunRow.status.in_(_ACTIVE_STATUSES),
            )
            .order_by(DealDocumentInterpretationRunRow.created_at.desc())
            .limit(1)
        )
        if existing is not None:
            return existing
    run = DealDocumentInterpretationRunRow(
        tenant_id=document.tenant_id,
        workspace_id=document.workspace_id,
        deal_id=document.deal_id,
        deal_document_id=document.id,
        status="queued",
        declared_document_kind=document.document_kind,
    )
    session.add(run)
    await session.flush()
    return run


async def enqueue_ready_deal_document(
    session,
    *,
    document: DealDocumentRow,
    vault_file: VaultFileRow,
    force: bool = False,
) -> DealDocumentInterpretationRunRow | None:
    """Enqueue only after Vault has admitted the immutable source as safe."""
    if vault_file.status != "ready" or vault_file.security_status != "clean":
        return None
    return await enqueue_deal_document_processing(
        session,
        document=document,
        force=force,
    )


def schedule_deal_document_processing(run_id: str) -> None:
    """Start a committed run; periodic recovery remains the durable fallback."""
    from cyrenza.observability.task_manager import spawn

    spawn(
        f"cre_document_processing:{run_id}",
        process_deal_document_run(run_id),
    )


async def process_deal_document_run(
    run_id: str,
    *,
    session_factory=None,
) -> None:
    """Claim and execute one queued/retrying run exactly once per attempt."""
    if session_factory is None:
        from cyrenza.db import get_worker_session_factory

        session_factory = get_worker_session_factory()
    now = datetime.now(UTC)
    async with session_factory() as session:
        claim = await session.execute(
            update(DealDocumentInterpretationRunRow)
            .where(
                DealDocumentInterpretationRunRow.id == run_id,
                DealDocumentInterpretationRunRow.status.in_({"queued", "retrying"}),
                DealDocumentInterpretationRunRow.attempts < DealDocumentInterpretationRunRow.max_attempts,
            )
            .values(
                status="processing",
                attempts=DealDocumentInterpretationRunRow.attempts + 1,
                next_retry_at=None,
                started_at=now,
                completed_at=None,
                error=None,
            )
        )
        if affected_rows(claim) != 1:
            await session.rollback()
            return
        await session.commit()
        run = await session.get(DealDocumentInterpretationRunRow, run_id)
        if run is None:
            return
        document_id = run.deal_document_id

    try:
        await _execute_document_pipeline(
            document_id,
            run_id=run_id,
            session_factory=session_factory,
        )
    # rationale: the durable worker boundary must convert every pipeline failure into retry or terminal state
    except Exception as exc:
        logger.exception(
            "cre_document_processing_attempt_failed",
            run_id=run_id,
            deal_document_id=document_id,
            error=str(exc),
        )
        await _record_attempt_failure(
            run_id,
            error=str(exc),
            session_factory=session_factory,
        )


async def _execute_document_pipeline(
    document_id: str,
    *,
    run_id: str,
    session_factory,
) -> None:
    async with session_factory() as session:
        document = await session.get(DealDocumentRow, document_id)
        if document is None:
            raise RuntimeError("Deal document no longer exists")
        vault_file = await session.get(VaultFileRow, document.vault_file_id)
        if vault_file is None:
            raise RuntimeError("Canonical Vault source no longer exists")
        if vault_file.status != "ready" or vault_file.security_status != "clean":
            raise RuntimeError("Vault source has not passed security scanning")
        document_kind = document.document_kind
        relevance_status = document.relevance_status
        document_type = vault_file.document_type

    # Specialist tables are deterministic components of the same production
    # job.  They never replace the general evidence-contract interpretation.
    if relevance_status != "irrelevant":
        await _execute_specialist_tables(
            document_id,
            document_kind=document_kind,
            document_type=document_type,
            session_factory=session_factory,
        )

    from cyrenza.cre.document_interpretation import interpret_deal_document

    result = await interpret_deal_document(
        document_id,
        run_id=run_id,
        session_factory=session_factory,
    )
    if result.status == "failed":
        raise RuntimeError(result.error or "Document interpretation failed")


async def _execute_specialist_tables(
    document_id: str,
    *,
    document_kind: str,
    document_type: str,
    session_factory,
) -> None:
    from cyrenza.cre.native_review_tables import has_native_table_for_document
    from cyrenza.cre.source_tables import SUPPORTED_CRE_TABLE_TYPES

    if document_type not in SUPPORTED_CRE_TABLE_TYPES:
        return

    core_result: Any | None = None
    if document_kind == "rent_roll":
        from cyrenza.cre.rent_roll_ingestion import ingest_rent_roll_document

        core_result = await ingest_rent_roll_document(
            document_id,
            session_factory=session_factory,
        )
    elif document_kind == "operating_statement":
        from cyrenza.cre.operating_statement_ingestion import (
            ingest_operating_statement_document,
        )

        core_result = await ingest_operating_statement_document(
            document_id,
            session_factory=session_factory,
        )
    elif document_kind in {"lease", "lease_amendment"}:
        from cyrenza.cre.lease_ingestion import ingest_lease_document

        core_result = await ingest_lease_document(
            document_id,
            session_factory=session_factory,
        )

    if core_result is not None and getattr(core_result, "status", None) == "failed":
        raise RuntimeError(getattr(core_result, "error", None) or f"{document_kind} specialist extraction failed")

    should_run_native = has_native_table_for_document(document_kind)
    if core_result is not None:
        should_run_native = getattr(core_result, "status", None) == "extracted"
    if should_run_native:
        from cyrenza.cre.native_table_ingestion import ingest_native_review_document

        native_result = await ingest_native_review_document(
            document_id,
            session_factory=session_factory,
        )
        if native_result.status == "failed":
            raise RuntimeError(native_result.error or "Native review-table extraction failed")


async def _record_attempt_failure(
    run_id: str,
    *,
    error: str,
    session_factory,
) -> None:
    async with session_factory() as session:
        run = await session.get(DealDocumentInterpretationRunRow, run_id)
        if run is None or run.status == "completed":
            return
        run.error = error[:2000]
        if run.attempts >= run.max_attempts:
            run.status = "failed"
            run.outcome = "failed"
            run.next_retry_at = None
            run.completed_at = datetime.now(UTC)
        else:
            run.status = "retrying"
            run.outcome = None
            run.completed_at = None
            run.next_retry_at = _next_retry_at(run.attempts)
        await session.commit()


def _next_retry_at(attempts: int) -> datetime:
    delay = min(
        _BACKOFF_BASE_SECONDS * (2 ** max(0, attempts - 1)),
        _BACKOFF_MAX_SECONDS,
    )
    return datetime.now(UTC) + timedelta(seconds=delay)


def _is_due(
    run: DealDocumentInterpretationRunRow,
    *,
    now: datetime,
    stale_before: datetime,
) -> bool:
    if run.status == "queued":
        return True
    if run.status == "retrying":
        due = run.next_retry_at
        if due is None:
            return True
        if due.tzinfo is None:
            due = due.replace(tzinfo=UTC)
        return due <= now
    if run.status != "processing":
        return False
    started_at = run.started_at or run.created_at
    if started_at.tzinfo is None:
        started_at = started_at.replace(tzinfo=UTC)
    return started_at <= stale_before


async def recover_document_processing_runs(
    *,
    session_factory=None,
    stale_after_minutes: int = 15,
    batch_size: int = 25,
) -> int:
    """Requeue due work and abandoned processing attempts after a crash."""
    if session_factory is None:
        from cyrenza.db import get_worker_session_factory

        session_factory = get_worker_session_factory()
    now = datetime.now(UTC)
    stale_before = now - timedelta(minutes=stale_after_minutes)
    async with session_factory() as session:
        exhausted = list(
            (
                await session.scalars(
                    select(DealDocumentInterpretationRunRow).where(
                        DealDocumentInterpretationRunRow.status.in_(_ACTIVE_STATUSES),
                        DealDocumentInterpretationRunRow.attempts >= DealDocumentInterpretationRunRow.max_attempts,
                    )
                )
            ).all()
        )
        for row in exhausted:
            row.status = "failed"
            row.outcome = "failed"
            row.next_retry_at = None
            row.completed_at = now
            row.error = row.error or ("Processing stopped after the maximum number of attempts")
        rows = list(
            (
                await session.scalars(
                    select(DealDocumentInterpretationRunRow)
                    .where(
                        DealDocumentInterpretationRunRow.status.in_(_ACTIVE_STATUSES),
                        DealDocumentInterpretationRunRow.attempts < DealDocumentInterpretationRunRow.max_attempts,
                        or_(
                            DealDocumentInterpretationRunRow.status == "queued",
                            and_(
                                DealDocumentInterpretationRunRow.status == "retrying",
                                or_(
                                    DealDocumentInterpretationRunRow.next_retry_at.is_(None),
                                    DealDocumentInterpretationRunRow.next_retry_at <= now,
                                ),
                            ),
                            and_(
                                DealDocumentInterpretationRunRow.status == "processing",
                                or_(
                                    DealDocumentInterpretationRunRow.started_at.is_(None),
                                    DealDocumentInterpretationRunRow.started_at <= stale_before,
                                ),
                            ),
                        ),
                    )
                    .order_by(DealDocumentInterpretationRunRow.created_at)
                    .limit(batch_size)
                )
            ).all()
        )
        due = [row for row in rows if _is_due(row, now=now, stale_before=stale_before)][:batch_size]
        for row in due:
            if row.status == "processing":
                row.status = "retrying"
                row.next_retry_at = now
                row.error = "Recovered after an interrupted processing attempt"
        await session.commit()
        run_ids = [row.id for row in due]
    for run_id in run_ids:
        schedule_deal_document_processing(run_id)
    if run_ids:
        logger.info("cre_document_processing_recovered", count=len(run_ids))
    return len(run_ids)


__all__ = [
    "enqueue_deal_document_processing",
    "enqueue_ready_deal_document",
    "process_deal_document_run",
    "recover_document_processing_runs",
    "schedule_deal_document_processing",
]
