"""Phase H Week 5 — async work loop tests.

Locks the contract for the queue + worker + initiative decider:

  * enqueue_trigger creates queue rows; respects async_work_enabled
  * claim_work atomically claims status='queued' rows
  * process_work_item runs end-to-end: sub-task → decider → audit → done
  * Failures retry with exponential backoff; max_attempts → DLQ
  * Per-matter debounce: at most one cycle per matter per 5 minutes
  * Initiative decider hard rules short-circuit before LLM
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from cyrenza.matters import resolve_matter
from cyrenza.models import (
    AgentInitiativeDecisionRow,
    AsyncWorkQueueRow,
)
from cyrenza.workers import (
    InitiativeDecision,
    TriggerKind,
    claim_work,
    decide_initiative,
    enqueue_trigger,
    process_work_item,
    run_async_worker_tick,
)
from cyrenza.workers.initiative_decider import _SubTaskResult


# =============================================================================
# enqueue_trigger
# =============================================================================


@pytest.mark.asyncio
async def test_enqueue_trigger_creates_queue_row(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
        assigned_agent_id="cy_finance_credit_memo",
    )
    row = await enqueue_trigger(
        matter=matter,
        trigger_kind=TriggerKind.VAULT_UPLOAD,
        trigger_payload={"file_id": "f-123"},
        db=db_session,
    )
    assert row is not None
    assert row.matter_id == matter.id
    assert row.tenant_id == matter.tenant_id
    assert row.agent_id == "cy_finance_credit_memo"
    assert row.trigger_kind == "vault_upload"
    assert row.trigger_payload == {"file_id": "f-123"}
    assert row.status == "queued"
    assert row.attempts == 0


@pytest.mark.asyncio
async def test_enqueue_trigger_returns_none_when_async_disabled(
    db_session,
) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    matter.async_work_enabled = False
    await db_session.flush()
    row = await enqueue_trigger(
        matter=matter,
        trigger_kind=TriggerKind.VAULT_UPLOAD,
        db=db_session,
    )
    assert row is None


@pytest.mark.asyncio
async def test_enqueue_trigger_rejects_unknown_trigger_kind(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    with pytest.raises(ValueError, match="Unknown trigger_kind"):
        await enqueue_trigger(
            matter=matter,
            trigger_kind="not_a_real_kind",
            db=db_session,
        )


@pytest.mark.asyncio
async def test_enqueue_trigger_accepts_string_or_enum(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    by_enum = await enqueue_trigger(
        matter=matter, trigger_kind=TriggerKind.WATCHER_FIRING, db=db_session,
    )
    by_str = await enqueue_trigger(
        matter=matter, trigger_kind="watcher_firing", db=db_session,
    )
    assert by_enum.trigger_kind == "watcher_firing"
    assert by_str.trigger_kind == "watcher_firing"


# =============================================================================
# claim_work
# =============================================================================


@pytest.mark.asyncio
async def test_claim_work_claims_oldest_first(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    # Enqueue three items.
    items = []
    for i in range(3):
        r = await enqueue_trigger(
            matter=matter, trigger_kind="watcher_firing",
            trigger_payload={"i": i}, db=db_session,
        )
        items.append(r)
    await db_session.commit()

    claimed = await claim_work(
        db=db_session, max_items=2, worker_id="w1",
    )
    assert len(claimed) == 2
    # FIFO ordering — the two oldest claimed.
    assert claimed[0].id == items[0].id
    assert claimed[1].id == items[1].id
    assert all(c.status == "claimed" for c in claimed)
    assert all(c.claimed_by == "w1" for c in claimed)


@pytest.mark.asyncio
async def test_claim_work_skips_items_in_debounce_window(db_session) -> None:
    """Per-matter debounce: if an item completed in the last 5 min,
    new items for that matter are skipped at claim time."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    # Seed a recently-completed item.
    now = datetime.now(timezone.utc)
    completed = await enqueue_trigger(
        matter=matter, trigger_kind="vault_upload", db=db_session,
    )
    completed.status = "done"
    completed.completed_at = now - timedelta(minutes=2)
    await db_session.flush()

    # Enqueue a fresh item.
    fresh = await enqueue_trigger(
        matter=matter, trigger_kind="vault_upload", db=db_session,
    )
    await db_session.commit()

    claimed = await claim_work(
        db=db_session, max_items=10, worker_id="w1", now=now,
    )
    # The fresh item should NOT be claimed because the matter is in
    # debounce window.
    assert all(c.id != fresh.id for c in claimed)


# =============================================================================
# process_work_item — end-to-end
# =============================================================================


@pytest.mark.asyncio
async def test_process_work_item_writes_decision_and_marks_done(
    db_session, monkeypatch,
) -> None:
    """A full async cycle: claim → run sub-task → decider → audit → done."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    # The decider would normally call out to an LLM. Force the
    # silent_update path via the trivial-outcome rule (workplan
    # unchanged + benign trigger) so we don't hit the LLM call.
    item = await enqueue_trigger(
        matter=matter, trigger_kind="vault_upload",
        trigger_payload={"file_id": "f-1"}, db=db_session,
    )
    await db_session.commit()
    item.status = "claimed"  # simulate claim_work having run
    await db_session.flush()

    await process_work_item(item=item, db=db_session)

    # Queue row should be done with an initiative_decision_id.
    await db_session.refresh(item)
    assert item.status == "done"
    assert item.completed_at is not None
    assert item.initiative_decision_id is not None

    # An audit row should exist.
    from sqlalchemy import select
    decisions = (await db_session.execute(
        select(AgentInitiativeDecisionRow)
        .where(AgentInitiativeDecisionRow.matter_id == matter.id)
    )).scalars().all()
    assert len(decisions) == 1
    # The v1 stub plus trivial-outcome rule produces silent_update.
    assert decisions[0].decision in (
        "silent_update", "queued_for_brief", "parked",
    )


# =============================================================================
# Failure / retry / DLQ
# =============================================================================


@pytest.mark.asyncio
async def test_run_tick_records_failure_and_schedules_retry(
    db_session, monkeypatch,
) -> None:
    """When the sub-task raises, the worker bumps attempts, captures
    last_error, and schedules a retry (status stays 'claimed' until
    backoff passes)."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    item = await enqueue_trigger(
        matter=matter, trigger_kind="vault_upload", db=db_session,
    )
    await db_session.commit()

    # Force the sub-task to raise.
    from cyrenza.workers import matter_async_loop as loop_mod

    async def boom(*a, **kw):
        raise RuntimeError("synthetic sub-task failure")

    monkeypatch.setattr(loop_mod, "_run_sub_task", boom)

    counters = await run_async_worker_tick(db=db_session, max_items=1)
    assert counters["claimed"] == 1
    assert counters["failed"] == 1

    await db_session.refresh(item)
    assert item.attempts == 1
    assert "synthetic sub-task failure" in (item.last_error or "")
    # Tier-1 fix — retry contract changed. Item returns to status='queued'
    # with claim_after_at set to the backoff window. The claim filter
    # gates re-eligibility on claim_after_at, not on status='claimed'.
    assert item.status == "queued"
    assert item.claim_after_at is not None
    assert item.claimed_at is None


@pytest.mark.asyncio
async def test_max_attempts_moves_to_dlq(db_session, monkeypatch) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    item = await enqueue_trigger(
        matter=matter, trigger_kind="vault_upload", db=db_session,
    )
    item.attempts = 2  # one more failure → DLQ (max_attempts=3)
    await db_session.commit()

    from cyrenza.workers import matter_async_loop as loop_mod

    async def boom(*a, **kw):
        raise RuntimeError("synthetic")

    monkeypatch.setattr(loop_mod, "_run_sub_task", boom)

    counters = await run_async_worker_tick(db=db_session, max_items=1)
    assert counters["dlq_moved"] == 1

    await db_session.refresh(item)
    assert item.status == "failed"
    assert item.attempts == 3


# =============================================================================
# Initiative decider — hard rules short-circuit before LLM
# =============================================================================


@pytest.mark.asyncio
async def test_decider_parks_when_async_disabled(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    matter.async_work_enabled = False
    await db_session.flush()

    decision = await decide_initiative(
        matter=matter, workplan=None, trigger_kind="vault_upload",
        trigger_payload={},
        sub_task_result=_SubTaskResult(
            work_done_summary="x", workplan_changed=True,
        ),
        db=db_session,
    )
    assert decision.action == "parked"
    assert "async_work_enabled" in decision.reason


@pytest.mark.asyncio
async def test_decider_silent_when_proactive_surfacing_disabled(
    db_session,
) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    matter.proactive_surfacing_enabled = False
    await db_session.flush()

    decision = await decide_initiative(
        matter=matter, workplan=None, trigger_kind="vault_upload",
        trigger_payload={},
        sub_task_result=_SubTaskResult(
            work_done_summary="x", workplan_changed=True,
        ),
        db=db_session,
    )
    assert decision.action == "silent_update"


@pytest.mark.asyncio
async def test_decider_silent_for_trivial_outcome(db_session) -> None:
    """No workplan change + non-material trigger → silent_update."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    decision = await decide_initiative(
        matter=matter, workplan=None, trigger_kind="vault_upload",
        trigger_payload={},
        sub_task_result=_SubTaskResult(
            work_done_summary="nothing changed", workplan_changed=False,
        ),
        db=db_session,
    )
    assert decision.action == "silent_update"


@pytest.mark.asyncio
async def test_decider_surfaces_when_blocker_resolved_with_deadline(
    db_session,
) -> None:
    """Strong positive signal: blocker resolved AND deadline near
    → surfaced_now via the soft-rule shortcut (no LLM call)."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    decision = await decide_initiative(
        matter=matter, workplan=None, trigger_kind="delegation_complete",
        trigger_payload={"delegation_id": "d-1"},
        sub_task_result=_SubTaskResult(
            work_done_summary=(
                "Restructuring specialist confirmed Section 365 treatment "
                "of the convertible note."
            ),
            workplan_changed=True,
            blocker_resolved=True,
            deadline_within_48h=True,
            proposed_user_message=(
                "The Restructuring specialist confirmed bankruptcy treatment "
                "of the convertible note; we can finalise the credit memo."
            ),
        ),
        db=db_session,
    )
    assert decision.action == "surfaced_now"
    assert decision.channel == "in_app"
    assert decision.confidence >= 0.9


@pytest.mark.asyncio
async def test_decider_quiet_hours_park_unless_urgent(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    matter.quiet_hours_start_utc = 22
    matter.quiet_hours_end_utc = 6  # late-night window 22:00 → 06:00 UTC
    await db_session.flush()
    # Pin the clock to 03:00 UTC — solidly inside the quiet window.
    inside_quiet = datetime(2026, 5, 10, 3, 0, 0, tzinfo=timezone.utc)

    # Non-urgent — workplan changed but no deadline / no new blocker.
    decision = await decide_initiative(
        matter=matter, workplan=None, trigger_kind="vault_upload",
        trigger_payload={},
        sub_task_result=_SubTaskResult(
            work_done_summary="x", workplan_changed=True,
        ),
        db=db_session,
        now=inside_quiet,
    )
    assert decision.action == "parked"
    assert "quiet hours" in decision.reason

    # Urgent — new blocker added; quiet hours do NOT block.
    decision = await decide_initiative(
        matter=matter, workplan=None, trigger_kind="watcher_firing",
        trigger_payload={},
        sub_task_result=_SubTaskResult(
            work_done_summary="urgent", workplan_changed=True,
            new_blocker_added=True, deadline_within_48h=True,
            blocker_resolved=False,
        ),
        db=db_session,
        now=inside_quiet,
    )
    # Quiet hours do NOT short-circuit when an urgent signal applies.
    # Where the decision lands (LLM / soft-rule) is implementation detail;
    # what's locked here is that quiet-hours didn't block surfacing.
    assert decision.action != "parked"


@pytest.mark.asyncio
async def test_decider_caps_daily_proactive_messages(db_session) -> None:
    """Once the daily cap is hit, further surfaces queue for the
    daily brief instead of interrupting."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    matter.max_proactive_messages_per_day = 1
    await db_session.flush()

    # Pre-seed the cap as already hit.
    now = datetime.now(timezone.utc)
    already = AgentInitiativeDecisionRow(
        id="d1", tenant_id=matter.tenant_id, matter_id=matter.id,
        trigger_kind="vault_upload", trigger_payload={},
        work_done_summary="prior", decision="surfaced_now",
        decision_reason="prior", surfaced_via="in_app",
    )
    db_session.add(already)
    already.created_at = now - timedelta(hours=1)
    await db_session.flush()

    decision = await decide_initiative(
        matter=matter, workplan=None, trigger_kind="delegation_complete",
        trigger_payload={},
        sub_task_result=_SubTaskResult(
            work_done_summary="x", workplan_changed=True,
            blocker_resolved=True, deadline_within_48h=True,
        ),
        db=db_session,
    )
    assert decision.action == "queued_for_brief"
    assert "cap" in decision.reason.lower()
