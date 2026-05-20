"""Phase H Week 5 — async work loop.

The worker tick claims items from ``async_work_queue``, runs a bounded
sub-task per item, hands each to the initiative decider, and either
surfaces the result, queues it for the daily brief, updates silently,
escalates, or parks. Failed items retry with exponential backoff
(1m / 5m / 30m); items beyond ``max_attempts`` move to status='failed'
(DLQ — visible via the admin endpoint).

Concurrency: the tick runs every ~60s via the existing scheduler.
Each tick claims up to ``settings.matter_async_concurrency`` items
(default 8) and processes them. Claims are atomic via SQL UPDATE
WHERE status='queued' returning the row id — no Redis locking needed
for v1 since the scheduler runs single-instance per pod.

Per-matter rate limit: at most one cycle per matter per 5 minutes.
Enforced at claim time by checking the matter's
``last_proactive_message_at`` (or, if we haven't sent a proactive
yet, the most recent ``async_work_queue.completed_at``).

The actual sub-task — what work the agent does in a single 60-second
cycle — is implemented as a stub in :func:`_run_sub_task` for v1.
The full agent invocation will land in a Week 6 follow-on. v1 ships:

  * Trigger ingestion + queue mechanics
  * Claim / retry / DLQ
  * Initiative decider integration
  * Audit trail (``agent_initiative_decisions``)
  * Cost guard (per-tenant async-work budget check)

What the stub does today: load the matter's view, log what trigger
fired, mark "workplan unchanged" → initiative decider returns
silent_update by default. This validates the full pipeline plumbing
without burning LLM budget on partial implementations.
"""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import structlog
from sqlalchemy import and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.matters.view import load_matter_view
from cyrenza.models import (
    AgentInitiativeDecisionRow,
    AsyncWorkQueueRow,
    MatterRow,
    MatterWorkplanRow,
)
from cyrenza.workers.initiative_decider import (
    InitiativeDecision,
    _SubTaskResult,
    decide_initiative,
)

logger = structlog.get_logger(__name__)


# Retry backoff schedule (matches the plan's 1m / 5m / 30m).
_RETRY_BACKOFFS_SECONDS = [60, 300, 1800]


async def run_async_worker_tick(
    *,
    db: AsyncSession,
    max_items: int = 8,
    worker_id: str | None = None,
    now: datetime | None = None,
) -> dict[str, int]:
    """One tick of the async worker. Claims up to ``max_items`` items,
    processes each (bounded), commits results.

    Called from the scheduler (every ~60s). Returns a small dict of
    counters for telemetry: ``{claimed, succeeded, failed, dlq_moved}``.

    Worker id defaults to a process-scoped uuid; pods running multiple
    ticks concurrently get different ids and the claim semantics
    handle mutual exclusion via ``status='queued'`` + UPDATE WHERE.
    """
    worker_id = worker_id or f"worker-{uuid.uuid4().hex[:12]}"
    now = now or datetime.now(timezone.utc)
    counters = {"claimed": 0, "succeeded": 0, "failed": 0, "dlq_moved": 0}

    # Move expired retries back to status='queued' before we claim.
    moved_back = await _release_expired_claims(db, now=now)
    if moved_back:
        logger.info("phase_h_async_releases", count=moved_back)

    items = await claim_work(
        db=db, max_items=max_items, worker_id=worker_id, now=now,
    )
    counters["claimed"] = len(items)
    if not items:
        return counters

    for item in items:
        try:
            await process_work_item(item=item, db=db, now=now)
            counters["succeeded"] += 1
        # rationale: background worker best-effort; failure logged + the scheduler picks the work up on the next tick
        except Exception as exc:
            # Bump attempts, capture last_error, decide retry vs DLQ.
            await _record_failure(item=item, db=db, error=exc, now=now)
            if item.attempts + 1 >= item.max_attempts:
                counters["dlq_moved"] += 1
                logger.warning(
                    "phase_h_async_item_dlq",
                    async_work_id=item.id,
                    matter_id=item.matter_id,
                    error=str(exc)[:200],
                )
            else:
                counters["failed"] += 1
        await db.commit()

    return counters


async def claim_work(
    *,
    db: AsyncSession,
    max_items: int,
    worker_id: str,
    now: datetime | None = None,
) -> list[AsyncWorkQueueRow]:
    """Atomically mark up to ``max_items`` queued items as claimed by
    ``worker_id``. Returns the rows for processing.

    Uses an SQL UPDATE WHERE status='queued' to claim atomically. With
    a single scheduler instance per pod (today's deploy shape), no
    distributed lock is needed; with multi-pod scheduling, the WHERE
    status='queued' clause still serialises claims at the row level.
    """
    now = now or datetime.now(timezone.utc)
    # Find queue ids to claim. Order by created_at to keep FIFO.
    # Phase H.6 — items with claim_after_at in the future stay
    # invisible to the claim until that time arrives. That's how
    # multi-stage plans defer Stage 2 and incomplete-followups wait
    # on a sync ETA.
    stmt = (
        select(AsyncWorkQueueRow)
        .where(AsyncWorkQueueRow.status == "queued")
        .where(
            (AsyncWorkQueueRow.claim_after_at.is_(None))
            | (AsyncWorkQueueRow.claim_after_at <= now)
        )
        .order_by(AsyncWorkQueueRow.created_at.asc())
        .limit(max_items)
    )
    rows = (await db.execute(stmt)).scalars().all()
    if not rows:
        return []

    claimed: list[AsyncWorkQueueRow] = []
    for row in rows:
        # Per-matter debounce — at most one claim per matter per 5 min.
        # Cheap check: did this matter complete an item in the last 5
        # minutes? If yes, skip.
        if await _matter_in_debounce_window(
            matter_id=row.matter_id, db=db, now=now,
        ):
            continue

        upd = (
            update(AsyncWorkQueueRow)
            .where(AsyncWorkQueueRow.id == row.id)
            .where(AsyncWorkQueueRow.status == "queued")
            .values(
                status="claimed",
                claimed_by=worker_id,
                claimed_at=now,
            )
        )
        result = await db.execute(upd)
        if result.rowcount == 1:
            await db.refresh(row)
            claimed.append(row)
    await db.commit()
    return claimed


async def process_work_item(
    *,
    item: AsyncWorkQueueRow,
    db: AsyncSession,
    now: datetime | None = None,
) -> None:
    """Run a single async-work item end-to-end:

      1. Load the matter and its workplan.
      2. Run the bounded sub-task (≤ 60s wall, ≤ 5 tools, ≤ 1 LLM call
         beyond the initiative decider).
      3. Hand the result to :func:`decide_initiative`.
      4. Persist the decision (``agent_initiative_decisions``).
      5. Mark the queue item as done.

    On exception, the caller (``run_async_worker_tick``) handles
    retry / DLQ via :func:`_record_failure`.
    """
    now = now or datetime.now(timezone.utc)

    # Mark in_progress so a follower tick doesn't pick it up if our
    # claim was stale (defense in depth — the WHERE status='queued'
    # claim should already prevent this).
    await db.execute(
        update(AsyncWorkQueueRow)
        .where(AsyncWorkQueueRow.id == item.id)
        .values(status="in_progress")
    )

    matter = await db.get(MatterRow, item.matter_id)
    if matter is None:
        raise RuntimeError(
            f"async work item {item.id}: matter {item.matter_id} missing"
        )

    # Phase H.6 — branch on follow-on trigger kinds before the
    # workplan-maintenance path. Multi-stage / incomplete / re-evaluate
    # produce a threaded assistant MessageRow under the parent, not a
    # workplan write + initiative decision.
    if item.trigger_kind in (
        "multi_stage_followup", "incomplete_followup", "re_evaluate",
    ):
        from cyrenza.workers.followup_runner import run_followup_message
        await run_followup_message(item=item, matter=matter, db=db)
        # Mark queue item done.
        await db.execute(
            update(AsyncWorkQueueRow)
            .where(AsyncWorkQueueRow.id == item.id)
            .values(status="done", completed_at=datetime.now(timezone.utc))
        )
        await db.commit()
        return

    workplan = await db.execute(
        select(MatterWorkplanRow)
        .where(MatterWorkplanRow.matter_id == matter.id)
    )
    workplan = workplan.scalar_one_or_none()

    # Run the bounded sub-task. v1 stub returns a "no-op" result so the
    # full pipeline downstream can be exercised without burning LLM
    # budget. The Week 6 follow-on swaps this for the real agent
    # invocation.
    try:
        sub_task_result = await asyncio.wait_for(
            _run_sub_task(item=item, matter=matter, workplan=workplan, db=db),
            timeout=60,
        )
    except asyncio.TimeoutError:
        sub_task_result = _SubTaskResult(
            work_done_summary=(
                "Sub-task hit 60s wall-clock timeout; no progress recorded."
            ),
            workplan_changed=False,
        )

    # Initiative decider — what do we do with this?
    decision = await decide_initiative(
        matter=matter,
        workplan=workplan,
        trigger_kind=item.trigger_kind,
        trigger_payload=item.trigger_payload or {},
        sub_task_result=sub_task_result,
        db=db,
        now=now,
    )

    # Persist the decision. When the decider chose surfaced_now, the
    # user-facing message text lives on the row so the inbox endpoint
    # can render it without joining anywhere else.
    decision_row = AgentInitiativeDecisionRow(
        id=str(uuid.uuid4()),
        tenant_id=item.tenant_id,
        matter_id=item.matter_id,
        trigger_kind=item.trigger_kind,
        trigger_payload=item.trigger_payload or {},
        work_done_summary=sub_task_result.work_done_summary,
        decision=decision.action,
        decision_reason=decision.reason,
        surfaced_via=(
            decision.channel if decision.action == "surfaced_now" else None
        ),
        proactive_message_text=(
            decision.message if decision.action == "surfaced_now" else None
        ),
    )
    db.add(decision_row)
    await db.flush()

    # Surface to the user when surfaced_now was decided.
    if decision.action == "surfaced_now":
        from cyrenza.workers.delivery import deliver_proactive_message
        await deliver_proactive_message(
            matter=matter,
            decision_id=decision_row.id,
            channel=decision.channel or "in_app",
            message=decision.message,
            db=db, now=now,
        )

    # Mark the queue item done.
    await db.execute(
        update(AsyncWorkQueueRow)
        .where(AsyncWorkQueueRow.id == item.id)
        .values(
            status="done",
            completed_at=now,
            initiative_decision_id=decision_row.id,
        )
    )

    logger.info(
        "phase_h_async_item_done",
        async_work_id=item.id,
        matter_id=item.matter_id,
        trigger_kind=item.trigger_kind,
        decision=decision.action,
        decision_id=decision_row.id,
    )


# =============================================================================
# Sub-task runner — Phase H Week 6 (real bounded LLM call)
# =============================================================================


async def _run_sub_task(
    *,
    item: AsyncWorkQueueRow,
    matter: MatterRow,
    workplan: MatterWorkplanRow | None,
    db: AsyncSession,
) -> _SubTaskResult:
    """Phase H Week 6 — real bounded sub-task runner.

    Delegates to :mod:`cyrenza.workers.sub_task_runner`, which makes
    one bounded LLM call (Haiku-class, JSON output, ≤ 60s wall) reading
    the matter view + the trigger, then applies workplan updates and
    returns a :class:`_SubTaskResult` for the initiative decider.

    On LLM unavailability, the runner returns a "no-op" result so the
    decider lands on ``silent_update`` — same fail-open posture as the
    rest of the pipeline.
    """
    from cyrenza.workers.sub_task_runner import run_sub_task as _real_run

    return await _real_run(
        item=item, matter=matter, workplan=workplan, db=db,
    )


# =============================================================================
# Failure / retry / DLQ
# =============================================================================


async def _record_failure(
    *,
    item: AsyncWorkQueueRow,
    db: AsyncSession,
    error: Exception,
    now: datetime,
) -> None:
    """Bump attempts, capture the error, decide retry-or-DLQ."""
    new_attempts = item.attempts + 1
    if new_attempts >= item.max_attempts:
        # DLQ.
        await db.execute(
            update(AsyncWorkQueueRow)
            .where(AsyncWorkQueueRow.id == item.id)
            .values(
                status="failed",
                attempts=new_attempts,
                last_error=str(error)[:2000],
                completed_at=now,
            )
        )
        # Phase H.7 — when a follow-on item lands in DLQ, mark the
        # parent message's followup_status='failed' so the FE can show
        # "promise didn't come through" and the daily brief can surface
        # it. Pre-H.6 trigger kinds (vault_upload, watcher_firing, etc.)
        # don't carry a parent_message_id so this is a no-op for them.
        if item.trigger_kind in (
            "multi_stage_followup",
            "incomplete_followup",
            "re_evaluate",
        ):
            try:
                from cyrenza.models import MessageRow as _MessageRow
                parent_id = (
                    (item.trigger_payload or {}).get("parent_message_id")
                )
                if parent_id:
                    await db.execute(
                        update(_MessageRow)
                        .where(_MessageRow.id == parent_id)
                        .where(_MessageRow.tenant_id == item.tenant_id)
                        .values(followup_status="failed")
                    )
            # rationale: best-effort follow-on status update; failure
            # to mark must not fail the DLQ path
            except Exception:
                pass
        return

    # Tier-1 fix — retry path now uses claim_after_at (not the
    # claimed-status hack with a future claimed_at). One mechanism
    # gates "is this item claimable yet": the claim filter checks
    # claim_after_at; status reflects real lifecycle (queued / claimed
    # / in_progress / done / failed / parked). Retries return to
    # status='queued' with a future claim_after_at, the same shape a
    # deferred-followon item uses. The two paths now coexist cleanly:
    # a follow-on whose retry is in flight keeps its deferred-eligibility
    # semantics rather than being overwritten by a status flip.
    backoff_idx = min(new_attempts, len(_RETRY_BACKOFFS_SECONDS) - 1)
    next_attempt_at = now + timedelta(seconds=_RETRY_BACKOFFS_SECONDS[backoff_idx])
    await db.execute(
        update(AsyncWorkQueueRow)
        .where(AsyncWorkQueueRow.id == item.id)
        .values(
            status="queued",
            claimed_by=None,
            claimed_at=None,
            claim_after_at=next_attempt_at,
            attempts=new_attempts,
            last_error=str(error)[:2000],
        )
    )


async def _release_expired_claims(
    db: AsyncSession, *, now: datetime, claim_lease_seconds: int = 600,
) -> int:
    """Move ``status='claimed'`` items whose claim is older than the
    claim lease back to ``queued``. Catches stale claims from worker
    pods that crashed mid-cycle.

    Tier-1 fix — this helper now only handles crashed-worker
    recovery. Retry backoff is gated by ``claim_after_at`` (not by
    overloading ``claimed_at`` with a future timestamp), so the
    semantics are clean: ``claimed_at`` reflects the actual moment of
    claim; ``claim_after_at`` reflects when the item is eligible to be
    claimed again.
    """
    cutoff = now - timedelta(seconds=claim_lease_seconds)
    upd = (
        update(AsyncWorkQueueRow)
        .where(AsyncWorkQueueRow.status == "claimed")
        .where(AsyncWorkQueueRow.claimed_at <= cutoff)
        .where(AsyncWorkQueueRow.attempts < AsyncWorkQueueRow.max_attempts)
        .values(status="queued", claimed_by=None, claimed_at=None)
    )
    result = await db.execute(upd)
    return result.rowcount or 0


async def _matter_in_debounce_window(
    *, matter_id: str, db: AsyncSession, now: datetime,
) -> bool:
    """Check if this matter completed an item in the last 5 minutes.
    Per-matter rate limit so a flurry of triggers can't hammer one
    matter."""
    cutoff = now - timedelta(minutes=5)
    stmt = (
        select(AsyncWorkQueueRow.id)
        .where(AsyncWorkQueueRow.matter_id == matter_id)
        .where(AsyncWorkQueueRow.status == "done")
        .where(AsyncWorkQueueRow.completed_at >= cutoff)
        .limit(1)
    )
    return (await db.execute(stmt)).scalar_one_or_none() is not None


# Proactive delivery moved to cyrenza.workers.delivery in Week 7.

__all__ = [
    "run_async_worker_tick",
    "claim_work",
    "process_work_item",
]
