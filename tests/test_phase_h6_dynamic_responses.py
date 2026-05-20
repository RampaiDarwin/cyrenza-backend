"""Phase H.6 — dynamic-response capabilities + memory bridges.

Locks the contract that:

  * The finalizer parses ``[PLAN:multi_stage:N]`` and ``[INCOMPLETE:...]``
    markers, strips them from visible text, and queues follow-on jobs.
  * The async loop honors ``claim_after_at`` so deferred follow-ons
    don't get claimed before their ETA.
  * The follow-up runner produces threaded assistant ``MessageRow``
    rows under the parent with the right ``parent_message_id`` /
    ``stage_index`` / ``audience`` / ``matter_revision_at_write``.
  * The connector-sync release path resets ``claim_after_at`` to NULL
    on items waiting for that connector.
  * The staleness helper detects deadline / blocker / decision /
    correction signals after the message's revision stamp.
  * The audience block renders the right guidance per audience.
  * Memories scoped to a matter render as a section in the matter
    state block.
  * Decision-type memories above min_importance get promoted into the
    workplan idempotently.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from cyrenza.matters import (
    check_message_staleness,
    promote_decisions_for_matter,
    render_matter_state_block,
    resolve_matter,
)
from cyrenza.matters.view import load_matter_view
from cyrenza.matters.workplan import (
    WorkplanUpdate,
    load_or_create_workplan,
    update_workplan,
)
from cyrenza.memory.store import store_memory
from cyrenza.models import (
    AgentConsultationRow,
    AsyncWorkQueueRow,
    ConversationRow,
    MatterConversationLinkRow,
    MatterWorkplanRow,
    MemoryRow,
    MessageRow,
    TenantRow,
    UserRow,
    WorkspaceRow,
)
from cyrenza.pipeline._response_followups import parse_followup_intents
from cyrenza.pipeline.prompt import _render_audience_block
from cyrenza.workers.followup_release import (
    release_incomplete_followups_for_connector,
)


# =============================================================================
# Marker parser — [PLAN:...] + [INCOMPLETE:...]
# =============================================================================


def test_parse_plan_marker_extracts_stages_and_strips_text() -> None:
    text = (
        "Here is what I'll do:\n"
        "[PLAN:multi_stage:3]\n"
        "Stage 1 (now): Inline analysis of clauses 1-5\n"
        "Stage 2 (~30min): Court-filing context once Clio sync completes\n"
        "Stage 3 (~2h): Draft motion-in-limine\n"
        "[/PLAN]\n"
        "Stage 1 follows below."
    )
    intents = parse_followup_intents(text)
    assert len(intents.plan_stages) == 3
    assert intents.plan_stages[0].stage_index == 1
    assert intents.plan_stages[0].eta_seconds == 0  # "now"
    assert intents.plan_stages[1].stage_index == 2
    assert intents.plan_stages[1].eta_seconds == 30 * 60
    assert intents.plan_stages[2].stage_index == 3
    assert intents.plan_stages[2].eta_seconds == 2 * 3600
    # Marker block stripped from visible text.
    assert "[PLAN:" not in intents.cleaned_text
    assert "[/PLAN]" not in intents.cleaned_text
    assert "Stage 1 follows below" in intents.cleaned_text


def test_parse_incomplete_marker_extracts_intents_and_strips() -> None:
    text = (
        "Here's the inline analysis.\n"
        "[INCOMPLETE:\n"
        "  waiting_on: connector:clio:court_filings\n"
        "  eta_minutes: 30\n"
        '  promised_delivery: "Updated analysis once today filings land"\n'
        "]\n"
        "I'll follow up."
    )
    intents = parse_followup_intents(text)
    assert len(intents.incomplete_intents) == 1
    intent = intents.incomplete_intents[0]
    assert intent.waiting_on == "connector:clio:court_filings"
    assert intent.eta_seconds == 30 * 60
    assert "Updated analysis" in intent.promised_delivery
    assert "[INCOMPLETE:" not in intents.cleaned_text


def test_parse_returns_unchanged_when_no_markers() -> None:
    text = "A plain response with no follow-up directives."
    intents = parse_followup_intents(text)
    assert intents.cleaned_text == text
    assert intents.plan_stages == []
    assert intents.incomplete_intents == []
    assert intents.has_followups is False


def test_parse_plan_dedups_same_stage_index() -> None:
    """If the agent emits stage 2 twice (typo), keep one entry."""
    text = (
        "[PLAN:multi_stage:2]\n"
        "Stage 1 (now): a\n"
        "Stage 2 (~10m): b\n"
        "Stage 2 (~20m): c\n"
        "[/PLAN]"
    )
    intents = parse_followup_intents(text)
    indices = [s.stage_index for s in intents.plan_stages]
    assert indices == [1, 2]


# =============================================================================
# Audience block
# =============================================================================


def test_audience_block_renders_known_audience() -> None:
    block = _render_audience_block("partner")
    assert "## AUDIENCE: partner" in block
    assert "senior practitioner" in block.lower()


def test_audience_block_renders_unknown_audience_with_default() -> None:
    """Unknown audiences still render — verticals can pin their own
    (broker/adjuster/analyst) without a code change."""
    block = _render_audience_block("broker")
    assert "## AUDIENCE: broker" in block
    assert "broker" in block.lower()


def test_audience_block_empty_when_no_audience() -> None:
    assert _render_audience_block("") == ""


# =============================================================================
# Staleness helper
# =============================================================================


async def _seed_user_and_workspace(db_session, tenant_id: str = "t1") -> None:
    """Tests need a tenant + workspace + user before MessageRow inserts
    succeed (the model has FKs)."""
    db_session.add(TenantRow(
        id=tenant_id, name="t", slug=tenant_id,
        plan="enterprise",
        enabled_industries=["finance", "legal"],
    ))
    db_session.add(UserRow(
        id="u1", tenant_id=tenant_id,
        email="u@cyrenza.com", username="u",
        password_hash="x", role="admin", status="active",
        email_verified=True,
    ))
    db_session.add(WorkspaceRow(
        id="ws-1", tenant_id=tenant_id, name="ws", slug="ws",
        owner_id="u1", is_personal=True,
    ))


@pytest.mark.asyncio
async def test_staleness_silent_when_no_revision_stamp(db_session) -> None:
    """A message without ``matter_revision_at_write`` set returns
    is_stale=False with no reasons — pre-H.6 messages keep working."""
    await _seed_user_and_workspace(db_session)
    db_session.add(ConversationRow(
        id="c1", tenant_id="t1", workspace_id="ws-1",
        user_id="u1", agent_id="test-analyst",
    ))
    msg = MessageRow(
        id="m1", conversation_id="c1", tenant_id="t1",
        role="assistant", content="x", sequence=1,
    )
    db_session.add(msg)
    await db_session.commit()

    report = await check_message_staleness(message=msg, db=db_session)
    assert report.is_stale is False
    assert report.reasons == []
    assert report.revision_at_write is None


@pytest.mark.asyncio
async def test_staleness_silent_when_revision_unchanged(db_session) -> None:
    """A message whose stamp matches the current revision is not stale."""
    await _seed_user_and_workspace(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    workplan = await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )
    db_session.add(ConversationRow(
        id="c1", tenant_id="t1", workspace_id="ws-1",
        user_id="u1", agent_id="test-analyst",
    ))
    db_session.add(MatterConversationLinkRow(
        matter_id=matter.id, conversation_id="c1", tenant_id="t1",
    ))
    msg = MessageRow(
        id="m1", conversation_id="c1", tenant_id="t1",
        role="assistant", content="x", sequence=1,
        matter_revision_at_write=workplan.revision,
    )
    db_session.add(msg)
    await db_session.commit()

    report = await check_message_staleness(message=msg, db=db_session)
    assert report.is_stale is False
    assert report.reasons == []


@pytest.mark.asyncio
async def test_staleness_fires_on_new_blocker_after_message(db_session) -> None:
    await _seed_user_and_workspace(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    workplan = await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )
    db_session.add(ConversationRow(
        id="c1", tenant_id="t1", workspace_id="ws-1",
        user_id="u1", agent_id="test-analyst",
    ))
    db_session.add(MatterConversationLinkRow(
        matter_id=matter.id, conversation_id="c1", tenant_id="t1",
    ))
    msg = MessageRow(
        id="m1", conversation_id="c1", tenant_id="t1",
        role="assistant", content="x", sequence=1,
        matter_revision_at_write=workplan.revision,
    )
    db_session.add(msg)
    await db_session.flush()
    # Backdate the message so the blocker's "since" lands AFTER it.
    msg.created_at = datetime.now(timezone.utc) - timedelta(hours=2)
    await db_session.commit()

    # Add a blocker with since = 1 hour ago (after the message).
    await update_workplan(
        matter_id=matter.id,
        expected_revision=workplan.revision,
        update_payload=WorkplanUpdate(
            blockers=[{
                "blocker_id": "b1",
                "description": "client awaiting signature",
                "since": (
                    datetime.now(timezone.utc) - timedelta(hours=1)
                ).isoformat(),
                "source": "test",
            }],
        ),
        db=db_session,
    )
    await db_session.commit()

    report = await check_message_staleness(message=msg, db=db_session)
    assert report.is_stale is True
    codes = {r.code for r in report.reasons}
    assert "new_blocker_added" in codes


@pytest.mark.asyncio
async def test_staleness_fires_on_correction_after_message(db_session) -> None:
    """A user correction memory tagged to the matter, dated after the
    message, fires the memory_correction_after_write rule."""
    await _seed_user_and_workspace(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    workplan = await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )
    db_session.add(ConversationRow(
        id="c1", tenant_id="t1", workspace_id="ws-1",
        user_id="u1", agent_id="test-analyst",
    ))
    db_session.add(MatterConversationLinkRow(
        matter_id=matter.id, conversation_id="c1", tenant_id="t1",
    ))
    msg = MessageRow(
        id="m1", conversation_id="c1", tenant_id="t1",
        role="assistant", content="x", sequence=1,
        matter_revision_at_write=workplan.revision,
    )
    db_session.add(msg)
    await db_session.flush()
    msg.created_at = datetime.now(timezone.utc) - timedelta(hours=2)

    # Bump the workplan revision so the staleness check actually
    # evaluates rules (delta > 0 is the gate).
    await update_workplan(
        matter_id=matter.id,
        expected_revision=workplan.revision,
        update_payload=WorkplanUpdate(summary="state moved"),
        db=db_session,
    )

    # Correction memory dated AFTER the message, scoped to the matter.
    correction = MemoryRow(
        tenant_id="t1", user_id="u1", workspace_id="ws-1",
        content="Always cite the trial-court docket number first.",
        memory_type="user_correction",
        importance=0.9,
        entity_type="matter",
        entity_id="aurora",
    )
    db_session.add(correction)
    await db_session.flush()
    correction.created_at = datetime.now(timezone.utc) - timedelta(minutes=30)
    await db_session.commit()

    report = await check_message_staleness(message=msg, db=db_session)
    assert report.is_stale is True
    codes = {r.code for r in report.reasons}
    assert "memory_correction_after_write" in codes


# =============================================================================
# Memory bridge — render in matter state block
# =============================================================================


@pytest.mark.asyncio
async def test_matter_state_block_renders_memories_section(
    db_session,
) -> None:
    await _seed_user_and_workspace(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    # Add a workplan with summary so the block renders at all.
    await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )
    workplan = await db_session.execute(
        select(MatterWorkplanRow).where(
            MatterWorkplanRow.matter_id == matter.id
        )
    )
    workplan = workplan.scalar_one()
    await update_workplan(
        matter_id=matter.id,
        expected_revision=workplan.revision,
        update_payload=WorkplanUpdate(
            summary="Patent litigation against ACME",
        ),
        db=db_session,
    )

    # Seed three memory types scoped to this matter.
    db_session.add(MemoryRow(
        tenant_id="t1", user_id="u1", workspace_id="ws-1",
        content="Always lead damages with the conservative model.",
        memory_type="user_correction",
        entity_type="matter", entity_id="aurora",
    ))
    db_session.add(MemoryRow(
        tenant_id="t1", user_id="u1", workspace_id="ws-1",
        content="Client decided to settle by Q3 if offer >= $4M.",
        memory_type="decision",
        entity_type="matter", entity_id="aurora",
    ))
    db_session.add(MemoryRow(
        tenant_id="t1", user_id="u1", workspace_id="ws-1",
        content="Prefers Bluebook for citations.",
        memory_type="preference",
        entity_type="matter", entity_id="aurora",
    ))
    await db_session.commit()

    view = await load_matter_view(matter=matter, db=db_session)
    block = render_matter_state_block(view)
    assert "What I've learned about this matter" in block
    assert "**Correction:**" in block
    assert "Decision:" in block
    assert "Preference:" in block


# =============================================================================
# Memory bridge — auto-promote decision memory to workplan
# =============================================================================


@pytest.mark.asyncio
async def test_promote_decisions_writes_workplan_entry(db_session) -> None:
    await _seed_user_and_workspace(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    db_session.add(MemoryRow(
        id="mem-decision-1", tenant_id="t1",
        user_id="u1", workspace_id="ws-1",
        content="Settle by Q3 if offer >= $4M.",
        memory_type="decision", importance=0.9,
        entity_type="matter", entity_id="aurora",
    ))
    await db_session.commit()

    promoted = await promote_decisions_for_matter(
        matter=matter, db=db_session,
    )
    assert promoted == 1

    workplan = await db_session.execute(
        select(MatterWorkplanRow).where(
            MatterWorkplanRow.matter_id == matter.id
        )
    )
    workplan = workplan.scalar_one()
    decisions = workplan.decisions or []
    # Tier-1 fix — decision_id is now the content-derived hash. The
    # promoter's source_memory_id field preserves the link back to the
    # originating memory.
    from cyrenza.matters.workplan import derive_decision_id
    expected_id = derive_decision_id("Settle by Q3 if offer >= $4M.")
    assert any(
        isinstance(d, dict)
        and d.get("decision_id") == expected_id
        and d.get("source_memory_id") == "mem-decision-1"
        for d in decisions
    )


@pytest.mark.asyncio
async def test_promote_decisions_idempotent_on_repeat(db_session) -> None:
    """Running promotion twice over the same memory writes only once."""
    await _seed_user_and_workspace(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    db_session.add(MemoryRow(
        id="mem-d-2", tenant_id="t1",
        user_id="u1", workspace_id="ws-1",
        content="Use the conservative valuation model.",
        memory_type="decision", importance=0.9,
        entity_type="matter", entity_id="aurora",
    ))
    await db_session.commit()

    n1 = await promote_decisions_for_matter(matter=matter, db=db_session)
    n2 = await promote_decisions_for_matter(matter=matter, db=db_session)
    assert n1 == 1
    assert n2 == 0


@pytest.mark.asyncio
async def test_promote_decisions_skips_below_min_importance(db_session) -> None:
    await _seed_user_and_workspace(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    db_session.add(MemoryRow(
        tenant_id="t1", user_id="u1", workspace_id="ws-1",
        content="A casual note about the matter.",
        memory_type="decision", importance=0.4,  # below 0.7 default
        entity_type="matter", entity_id="aurora",
    ))
    await db_session.commit()

    promoted = await promote_decisions_for_matter(
        matter=matter, db=db_session,
    )
    assert promoted == 0


# =============================================================================
# Connector-sync release — incomplete_followup
# =============================================================================


@pytest.mark.asyncio
async def test_release_incomplete_followups_clears_claim_after(
    db_session,
) -> None:
    """An incomplete-followup queued waiting on connector:clio (type-level)
    gets its claim_after_at cleared when a clio sync completes. The
    type-level wait fires regardless of which resources the sync
    touched (resource-level granularity is locked separately in
    test_phase_h7_finishing.py)."""
    await _seed_user_and_workspace(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    future = datetime.now(timezone.utc) + timedelta(minutes=30)
    job = AsyncWorkQueueRow(
        tenant_id="t1", matter_id=matter.id,
        agent_id="legal_litigation",
        trigger_kind="incomplete_followup",
        trigger_payload={
            "parent_message_id": "m-parent-1",
            "conversation_id": "c1",
            "waiting_on": "connector:clio",
            "promised_delivery": "x",
        },
        status="queued",
        claim_after_at=future,
    )
    db_session.add(job)
    await db_session.commit()

    released = await release_incomplete_followups_for_connector(
        tenant_id="t1", connector_type="clio", db=db_session,
    )
    assert released == 1
    refreshed = (await db_session.execute(
        select(AsyncWorkQueueRow).where(AsyncWorkQueueRow.id == job.id)
    )).scalar_one()
    assert refreshed.claim_after_at is None


@pytest.mark.asyncio
async def test_release_incomplete_followups_ignores_other_connector(
    db_session,
) -> None:
    await _seed_user_and_workspace(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    future = datetime.now(timezone.utc) + timedelta(minutes=30)
    db_session.add(AsyncWorkQueueRow(
        tenant_id="t1", matter_id=matter.id,
        agent_id="legal_litigation",
        trigger_kind="incomplete_followup",
        trigger_payload={
            "parent_message_id": "m-parent-2",
            "conversation_id": "c1",
            "waiting_on": "connector:quickbooks:invoices",
            "promised_delivery": "x",
        },
        status="queued",
        claim_after_at=future,
    ))
    await db_session.commit()

    # Clio finished — should not release the QuickBooks-waiting item.
    released = await release_incomplete_followups_for_connector(
        tenant_id="t1", connector_type="clio", db=db_session,
    )
    assert released == 0


@pytest.mark.asyncio
async def test_release_incomplete_followups_wildcard_matches_any(
    db_session,
) -> None:
    """A waiting_on of ``connector:*`` matches every connector type."""
    await _seed_user_and_workspace(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    future = datetime.now(timezone.utc) + timedelta(minutes=30)
    db_session.add(AsyncWorkQueueRow(
        tenant_id="t1", matter_id=matter.id,
        agent_id="legal_litigation",
        trigger_kind="incomplete_followup",
        trigger_payload={
            "parent_message_id": "m-parent-3",
            "conversation_id": "c1",
            "waiting_on": "connector:*",
            "promised_delivery": "x",
        },
        status="queued",
        claim_after_at=future,
    ))
    await db_session.commit()

    released = await release_incomplete_followups_for_connector(
        tenant_id="t1", connector_type="quickbooks", db=db_session,
    )
    assert released == 1


# =============================================================================
# Async loop honors claim_after_at
# =============================================================================


@pytest.mark.asyncio
async def test_claim_work_skips_items_with_future_claim_after_at(
    db_session,
) -> None:
    from cyrenza.workers.matter_async_loop import claim_work
    await _seed_user_and_workspace(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    future = datetime.now(timezone.utc) + timedelta(minutes=30)
    db_session.add(AsyncWorkQueueRow(
        tenant_id="t1", matter_id=matter.id,
        agent_id="legal_litigation",
        trigger_kind="multi_stage_followup",
        trigger_payload={
            "parent_message_id": "m-x",
            "conversation_id": "c1",
            "stage_index": 2,
            "stage_description": "soon-but-not-yet",
        },
        status="queued",
        claim_after_at=future,
    ))
    await db_session.commit()

    claimed = await claim_work(
        db=db_session, max_items=5, worker_id="test-worker",
    )
    # Future-dated item must NOT be claimed.
    assert all(c.claim_after_at is None or c.claim_after_at <= datetime.now(timezone.utc)
               for c in claimed)
    assert len(claimed) == 0


@pytest.mark.asyncio
async def test_claim_work_picks_up_item_after_claim_after_at(
    db_session,
) -> None:
    from cyrenza.workers.matter_async_loop import claim_work
    await _seed_user_and_workspace(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    db_session.add(AsyncWorkQueueRow(
        tenant_id="t1", matter_id=matter.id,
        agent_id="legal_litigation",
        trigger_kind="multi_stage_followup",
        trigger_payload={
            "parent_message_id": "m-x",
            "conversation_id": "c1",
            "stage_index": 2,
            "stage_description": "now-eligible",
        },
        status="queued",
        claim_after_at=past,
    ))
    await db_session.commit()

    claimed = await claim_work(
        db=db_session, max_items=5, worker_id="test-worker",
    )
    assert len(claimed) == 1
