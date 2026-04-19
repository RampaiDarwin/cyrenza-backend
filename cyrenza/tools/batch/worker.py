"""Tier A2 — batch-run recovery worker.

Drains ``batch_runs`` rows whose producer crashed mid-pipeline. The
tool is the primary execution path; this worker only picks up the
orphans it leaves behind:

* Rows with ``status='processing'`` whose ``updated_at`` is older
  than :data:`_STALE_PROCESSING_SECONDS` — the pod died between
  "insert BatchRunRow" and "update status to completed/failed".
* Rows with ``status='retrying'`` whose ``next_retry_at <= now``
  (produced when a prior run failed deterministically and the row
  was rescheduled).

For each picked-up row the worker:

1. Increments ``attempts``, sets ``status='processing'``,
   updates ``updated_at``.
2. Opens a fresh session, rehydrates an :class:`OrchestratorContext`
   from the row's ``payload`` + ``agent_context``, and invokes
   :func:`run_batch_pipeline` — which auto-resumes from any existing
   :class:`BatchExtractionRow` checkpoints.
3. On success: ``status='completed'`` + ``result_data``.
4. On failure: backoff :data:`_RETRY_DELAYS_SECONDS` then DLQ at
   ``attempts >= max_attempts``.

Mirrors the firm-knowledge drainer's retry backoff + DLQ shape for
ops uniformity.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import structlog
from sqlalchemy import or_, select, update

from cyrenza.models import BatchRunRow
from cyrenza.tools.batch.orchestrator import (
    OrchestratorContext,
    run_batch_pipeline,
)

logger = structlog.get_logger(__name__)


# Mirror cyrenza.knowledge.ingest._RETRY_DELAYS_SECONDS.
_RETRY_DELAYS_SECONDS: tuple[int, ...] = (10, 60, 300)

# A row in ``status='processing'`` whose ``updated_at`` hasn't moved
# in this many seconds is considered stale (producer crash).
_STALE_PROCESSING_SECONDS: int = 600


def _next_retry_at(attempts: int) -> datetime:
    """Exponential-ish backoff. ``attempts`` is the count AFTER this
    failure (so the first failure gets ``delays[0]``)."""
    idx = max(0, min(len(_RETRY_DELAYS_SECONDS) - 1, attempts - 1))
    delay = _RETRY_DELAYS_SECONDS[idx]
    return datetime.now(timezone.utc) + timedelta(seconds=delay)


async def _rehydrate_orchestrator_context(row: BatchRunRow, db, redis):
    """Build an :class:`OrchestratorContext` from a persisted row.
    Used by both the recovery path and tests."""
    agent_ctx = row.agent_context or {}

    async def _noop_progress(**_kwargs):
        return None

    return OrchestratorContext(
        tenant_id=row.tenant_id,
        workspace_id=row.workspace_id,
        user_id=row.user_id,
        conversation_id=row.conversation_id,
        message_id=None,
        db=db,
        redis=redis,
        agent_prompt=agent_ctx.get("agent_prompt", ""),
        agent_name=agent_ctx.get("agent_name", "batch_process"),
        agent_industry=agent_ctx.get("agent_industry", ""),
        tool_results_this_turn={},
        emit_progress=_noop_progress,
    )


async def drain_batch_runs(db, redis, *, max_batch: int = 5) -> int:
    """Pick up and recover stale/retrying ``batch_runs`` rows.

    Returns the count of rows processed this tick (successful OR
    failed — the count is "rows we touched"). The caller commits.
    """
    now = datetime.now(timezone.utc)
    stale_cutoff = now - timedelta(seconds=_STALE_PROCESSING_SECONDS)

    stmt = select(BatchRunRow).where(
        or_(
            # Retrying rows whose backoff has expired.
            (BatchRunRow.status == "retrying") & (
                (BatchRunRow.next_retry_at.is_(None))
                | (BatchRunRow.next_retry_at <= now)
            ),
            # Stale processing rows — producer crashed.
            (BatchRunRow.status == "processing") & (
                BatchRunRow.updated_at <= stale_cutoff
            ),
        ),
    ).order_by(BatchRunRow.updated_at.asc()).limit(max_batch)

    due = (await db.execute(stmt)).scalars().all()
    if not due:
        return 0

    processed = 0
    for row in due:
        processed += 1

        # Claim the row. Increment attempts + set processing so a
        # concurrent drainer doesn't pick the same row up.
        row.attempts = (row.attempts or 0) + 1
        row.status = "processing"
        row.next_retry_at = None
        await db.flush()

        if row.attempts > (row.max_attempts or 3):
            # DLQ — exhausted retries.
            row.status = "failed"
            row.last_error = (
                (row.last_error or "") + " [DLQ: max_attempts reached]"
            )[:500]
            logger.warning(
                "batch_run_dlq", batch_run_id=row.id,
                attempts=row.attempts,
            )
            continue

        payload = row.payload or {}
        file_ids = list(payload.get("file_ids") or [])
        instruction = payload.get("instruction") or ""
        generate_spreadsheet = bool(payload.get("generate_spreadsheet", True))

        try:
            ctx = await _rehydrate_orchestrator_context(row, db, redis)
            result_data = await run_batch_pipeline(
                batch_run_id=row.id, ctx=ctx,
                file_ids=file_ids, instruction=instruction,
                generate_spreadsheet=generate_spreadsheet,
            )
            row.status = "completed"
            row.result_data = result_data
            row.last_error = None
            logger.info(
                "batch_run_recovered",
                batch_run_id=row.id, attempts=row.attempts,
            )
        # rationale: worker best-effort per row — one failure must not kill the
        # drainer loop. The row's retry metadata captures the error for the
        # next tick.
        except Exception as exc:
            row.last_error = str(exc)[:500]
            if row.attempts >= (row.max_attempts or 3):
                row.status = "failed"
                logger.error(
                    "batch_run_dlq",
                    batch_run_id=row.id, attempts=row.attempts,
                    error=str(exc)[:300],
                )
            else:
                row.status = "retrying"
                row.next_retry_at = _next_retry_at(row.attempts)
                logger.warning(
                    "batch_run_retry_scheduled",
                    batch_run_id=row.id, attempts=row.attempts,
                    next_retry_at=row.next_retry_at.isoformat(),
                    error=str(exc)[:300],
                )

    return processed


__all__ = [
    "drain_batch_runs",
    "_next_retry_at",
    "_rehydrate_orchestrator_context",
    "_RETRY_DELAYS_SECONDS",
    "_STALE_PROCESSING_SECONDS",
]
