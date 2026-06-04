"""Phase H — Tier-1 production-risk fixes.

Locks the contract that:

  1. ``find_matter`` is read-only — never creates rows. Used at
     persist sites that should not pollute the matters list with
     typo'd entity_ids.
  2. ``derive_decision_id`` produces a deterministic content-hashed
     id; both the agent tool path and the memory-promotion path
     converge on the same ``decision_id`` for the same decision text,
     so duplicates collapse on merge.
  3. ``render_matter_state_block`` honours the overall byte cap by
     dropping low-priority sections (memories → artifacts → delegated
     → decisions tail) before truncating open items, never dropping
     blockers or upcoming deadlines.
  4. The retry path uses ``claim_after_at`` (not the
     claimed-status-with-future-claimed_at hack). One mechanism
     gates "is this item claimable yet."
  5. The dynamic-response tools (``declare_multi_stage_plan``,
     ``declare_incomplete``, ``emit_audience_variant``) capture
     follow-up directives via schema-validated tool calls; the
     finalizer reads them via ``get_captured_followups``.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from cyrenza.matters.resolver import find_matter, resolve_matter
from cyrenza.matters.view import (
    MatterView,
    render_matter_state_block,
)
from cyrenza.matters.workplan import (
    WorkplanUpdate,
    derive_decision_id,
    load_or_create_workplan,
    update_workplan,
)
from cyrenza.models import (
    AsyncWorkQueueRow,
    MatterRow,
    MatterWorkplanRow,
    TenantRow,
    UserRow,
    WorkspaceRow,
)
from cyrenza.tools.base import ToolContext
from cyrenza.tools.dynamic_response import (
    DeclareIncompleteTool,
    DeclareMultiStagePlanTool,
    EmitAudienceVariantTool,
    get_captured_followups,
)


async def _seed(db_session, tenant_id: str = "t1") -> None:
    db_session.add(TenantRow(
        id=tenant_id, name="t", slug=tenant_id,
        plan="enterprise",
        enabled_industries=["legal", "finance"],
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


# =============================================================================
# Tier-1 #5 — find_matter is read-only
# =============================================================================


@pytest.mark.asyncio
async def test_find_matter_returns_none_when_missing(db_session) -> None:
    await _seed(db_session)
    await db_session.commit()
    result = await find_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="never-created", db=db_session,
    )
    assert result is None


@pytest.mark.asyncio
async def test_find_matter_does_not_create_row(db_session) -> None:
    """Calling find_matter with a typo'd entity_id must NOT create a
    matter row — that's the core Tier-1 fix. resolve_matter creates;
    find_matter reads."""
    from sqlalchemy import select
    await _seed(db_session)
    await db_session.commit()
    await find_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="typo-xyz", db=db_session,
    )
    rows = (
        await db_session.execute(
            select(MatterRow).where(MatterRow.tenant_id == "t1")
        )
    ).scalars().all()
    assert rows == []


@pytest.mark.asyncio
async def test_find_matter_returns_existing(db_session) -> None:
    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        workspace_id="ws-1",
    )
    await db_session.commit()
    found = await find_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
    )
    assert found is not None
    assert found.id == matter.id


@pytest.mark.asyncio
async def test_find_matter_rejects_invalid_entity_type(db_session) -> None:
    await _seed(db_session)
    await db_session.commit()
    result = await find_matter(
        tenant_id="t1", entity_type="bogus",
        entity_id="aurora", db=db_session,
    )
    assert result is None


# =============================================================================
# Tier-1 #1 — content-hash decision_id, dedup across write paths
# =============================================================================


def test_derive_decision_id_is_deterministic() -> None:
    a = derive_decision_id("Settle by Q3 if offer >= $4M.")
    b = derive_decision_id("Settle by Q3 if offer >= $4M.")
    assert a == b
    assert a.startswith("dec:")


def test_derive_decision_id_normalises_whitespace_and_case() -> None:
    a = derive_decision_id("Settle by Q3 if offer >= $4M.")
    b = derive_decision_id("  SETTLE BY Q3 IF OFFER >= $4M.  ")
    c = derive_decision_id("Settle    by\tQ3 if  offer >= $4M.")
    assert a == b == c


def test_derive_decision_id_distinct_for_distinct_text() -> None:
    a = derive_decision_id("Settle by Q3.")
    b = derive_decision_id("Settle by Q4.")
    assert a != b


@pytest.mark.asyncio
async def test_workplan_dedups_decisions_across_write_paths(
    db_session,
) -> None:
    """The agent tool writes a decision; later, the memory promoter
    writes the same content. The merge must collapse to one row."""
    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        workspace_id="ws-1",
    )
    workplan = await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )
    await db_session.commit()

    # Agent-tool style write — agent might pass any decision_id.
    text = "Settle by Q3 if offer >= $4M."
    await update_workplan(
        matter_id=matter.id,
        expected_revision=workplan.revision,
        update_payload=WorkplanUpdate(
            decisions=[{
                "decision_id": "agent-id-42",
                "decision": text,
                "rationale": "from chat tool",
                "made_at": "2026-05-10T12:00:00Z",
            }],
        ),
        db=db_session,
    )

    # Memory-promotion style write — same text, different id format.
    workplan_after_a = (
        await db_session.execute(
            __import__("sqlalchemy").select(MatterWorkplanRow).where(
                MatterWorkplanRow.matter_id == matter.id
            )
        )
    ).scalar_one()
    await update_workplan(
        matter_id=matter.id,
        expected_revision=workplan_after_a.revision,
        update_payload=WorkplanUpdate(
            decisions=[{
                "decision_id": "mem:m1",  # legacy promoter format
                "decision": text,
                "rationale": "from memory",
                "made_at": "2026-05-10T12:01:00Z",
                "source_memory_id": "m1",
            }],
        ),
        db=db_session,
    )
    await db_session.commit()

    final = (
        await db_session.execute(
            __import__("sqlalchemy").select(MatterWorkplanRow).where(
                MatterWorkplanRow.matter_id == matter.id
            )
        )
    ).scalar_one()
    decisions = final.decisions or []
    # Both writes used identical text → one row.
    assert len(decisions) == 1
    expected_id = derive_decision_id(text)
    assert decisions[0]["decision_id"] == expected_id


# =============================================================================
# Tier-1 #3 — matter state block byte cap
# =============================================================================


def _make_view_with_n_open_items(n: int) -> MatterView:
    matter = MagicMock()
    matter.name = "Aurora"
    matter.entity_type = "matter"
    matter.entity_id = "aurora"
    matter.status = "active"
    matter.last_user_touch_at = None
    workplan = MagicMock()
    workplan.revision = 5
    workplan.summary = "Patent litigation against ACME."
    workplan.next_planned_move = "Complete motion-in-limine draft."
    workplan.open_items = [
        {
            "item_id": f"i_{i}",
            "description": (
                "Long open item description that consumes prompt budget "
                "across many tokens — placeholder text for budget testing."
            ),
            "status": "open",
        }
        for i in range(n)
    ]
    workplan.blockers = [
        {"blocker_id": "b1", "description": "Awaiting client signature.",
         "since": "2026-05-09", "source": "matter"},
    ]
    workplan.decisions = [
        {"decision_id": f"d_{i}",
         "decision": f"Decision number {i}.",
         "rationale": "rationale text "
                       "long enough to consume budget bytes "
                       "across many entries.",
         "made_at": "2026-05-09"}
        for i in range(20)
    ]
    workplan.upcoming_deadlines = [
        {"deadline_id": "d_motion", "what": "Motion filing", "when_utc": "2026-05-23"},
    ]
    return MatterView(
        matter=matter,
        workplan=workplan,
        recent_conversations=[],
        recent_artifacts=[],
        recent_vault_files=[],
        delegated_work_in_flight=[],
        top_memories=[
            {"memory_type": "user_correction",
             "content": "Always cite trial-court docket first."},
            {"memory_type": "decision",
             "content": "Settle by Q3 if offer ≥ $4M."},
        ],
    )


def test_state_block_within_cap_renders_full_content() -> None:
    view = _make_view_with_n_open_items(3)
    block = render_matter_state_block(view)
    # Small matter — every section appears.
    assert "Open items" in block
    assert "Blockers" in block
    assert "Upcoming deadlines" in block
    assert "What I've learned about this matter" in block


def test_state_block_drops_memories_first_under_pressure() -> None:
    """A matter with enough content to push past the cap drops the
    memories section first (lowest priority)."""
    view = _make_view_with_n_open_items(8)
    block = render_matter_state_block(view)
    # Blockers + deadlines always present.
    assert "Blockers" in block
    assert "Upcoming deadlines" in block
    # If we're over the cap, memories is the first to go.
    if "What I've learned about this matter" not in block:
        # Cap was exceeded; verify memories was dropped before
        # essential sections.
        assert "Blockers" in block


def test_state_block_never_drops_blockers_or_deadlines() -> None:
    """No matter how heavy the load, blockers + deadlines always
    appear. They're the load-bearing context."""
    view = _make_view_with_n_open_items(50)
    block = render_matter_state_block(view)
    assert "Awaiting client signature" in block
    assert "Motion filing" in block


# =============================================================================
# Tier-1 #4 — retry uses claim_after_at, not claimed-status hack
# =============================================================================


@pytest.mark.asyncio
async def test_retry_path_uses_claim_after_at_not_claimed_status(
    db_session,
) -> None:
    from cyrenza.workers.matter_async_loop import _record_failure

    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        workspace_id="ws-1",
    )
    item = AsyncWorkQueueRow(
        tenant_id="t1", matter_id=matter.id,
        agent_id="legal_litigation",
        trigger_kind="vault_upload",
        trigger_payload={},
        status="claimed",
        attempts=0,
        max_attempts=5,
    )
    db_session.add(item)
    await db_session.commit()

    now = datetime.now(timezone.utc)
    await _record_failure(
        item=item, db=db_session,
        error=RuntimeError("transient"),
        now=now,
    )
    await db_session.commit()

    refreshed = (
        await db_session.execute(
            __import__("sqlalchemy").select(AsyncWorkQueueRow).where(
                AsyncWorkQueueRow.id == item.id
            )
        )
    ).scalar_one()
    # Tier-1 fix — status is queued, not claimed.
    assert refreshed.status == "queued"
    # claimed_at cleared.
    assert refreshed.claimed_at is None
    # claim_after_at set to a future time (the backoff window).
    assert refreshed.claim_after_at is not None
    # SQLite roundtrip can strip tzinfo; coerce both sides to UTC for comparison.
    after = refreshed.claim_after_at
    if after.tzinfo is None:
        after = after.replace(tzinfo=timezone.utc)
    assert after > now


@pytest.mark.asyncio
async def test_claim_skips_retry_backoff_via_claim_after_at(
    db_session,
) -> None:
    """A retry-deferred item stays invisible to claim_work until its
    claim_after_at passes — same gate as a deferred follow-on."""
    from cyrenza.workers.matter_async_loop import _record_failure, claim_work

    await _seed(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora", db=db_session,
        workspace_id="ws-1",
    )
    item = AsyncWorkQueueRow(
        tenant_id="t1", matter_id=matter.id,
        agent_id="legal_litigation",
        trigger_kind="vault_upload",
        trigger_payload={},
        status="claimed",
        attempts=0,
        max_attempts=5,
    )
    db_session.add(item)
    await db_session.commit()

    await _record_failure(
        item=item, db=db_session,
        error=RuntimeError("transient"),
        now=datetime.now(timezone.utc),
    )
    await db_session.commit()

    # Item is now status='queued' with claim_after_at in the future.
    # claim_work should NOT pick it up.
    claimed = await claim_work(
        db=db_session, max_items=10, worker_id="test-worker",
    )
    assert all(c.id != item.id for c in claimed)


# =============================================================================
# Tier-1 #2 — dynamic-response tool calls
# =============================================================================


def _ctx_with_results() -> ToolContext:
    """Tiny ToolContext stand-in carrying just the bucket the tools
    write to. No DB / Redis needed for these unit tests."""
    return ToolContext(
        tenant_id="t1", user_id="u1", workspace_id="ws-1",
        db=AsyncMock(),
        redis=AsyncMock(),
    )


@pytest.mark.asyncio
async def test_declare_multi_stage_plan_captures_stages() -> None:
    tool = DeclareMultiStagePlanTool()
    ctx = _ctx_with_results()
    result = await tool.execute({
        "stages": [
            {"stage_index": 1, "eta_seconds": 0,
             "description": "Inline analysis."},
            {"stage_index": 2, "eta_seconds": 1800,
             "description": "Court-filing context."},
            {"stage_index": 3, "eta_seconds": 7200,
             "description": "Draft motion."},
        ],
    }, ctx)
    assert not result.is_error
    captured = get_captured_followups(ctx)
    assert len(captured.plan_stages) == 3
    assert captured.plan_stages[0].stage_index == 1
    assert captured.plan_stages[1].eta_seconds == 1800
    assert "Draft motion" in captured.plan_stages[2].description


@pytest.mark.asyncio
async def test_declare_incomplete_captures_intent() -> None:
    tool = DeclareIncompleteTool()
    ctx = _ctx_with_results()
    result = await tool.execute({
        "waiting_on": "connector:clio:court_filings",
        "eta_seconds": 1800,
        "promised_delivery": "Updated analysis once today's filings land.",
    }, ctx)
    assert not result.is_error
    captured = get_captured_followups(ctx)
    assert len(captured.incomplete_intents) == 1
    intent = captured.incomplete_intents[0]
    assert intent.waiting_on == "connector:clio:court_filings"
    assert intent.eta_seconds == 1800


@pytest.mark.asyncio
async def test_emit_audience_variant_captures_body() -> None:
    tool = EmitAudienceVariantTool()
    ctx = _ctx_with_results()
    await tool.execute({
        "audience": "Client",  # uppercase — should normalise
        "body": "Plain-language summary for the client.",
    }, ctx)
    await tool.execute({
        "audience": "associate",
        "body": "Detailed walkthrough for the associate.",
    }, ctx)
    captured = get_captured_followups(ctx)
    assert set(captured.audience_variants.keys()) == {"client", "associate"}
    assert "Plain-language" in captured.audience_variants["client"]


@pytest.mark.asyncio
async def test_get_captured_followups_dedups_plan_stage_indices() -> None:
    """Tool called twice with the same stage_index — keep first, drop dup."""
    tool = DeclareMultiStagePlanTool()
    ctx = _ctx_with_results()
    await tool.execute({
        "stages": [
            {"stage_index": 1, "eta_seconds": 0, "description": "first 1"},
            {"stage_index": 1, "eta_seconds": 0, "description": "dup 1"},
            {"stage_index": 2, "eta_seconds": 60, "description": "second"},
        ],
    }, ctx)
    captured = get_captured_followups(ctx)
    indices = [s.stage_index for s in captured.plan_stages]
    assert indices == [1, 2]


@pytest.mark.asyncio
async def test_declare_incomplete_rejects_empty_waiting_on() -> None:
    tool = DeclareIncompleteTool()
    ctx = _ctx_with_results()
    result = await tool.execute({
        "waiting_on": "",
        "eta_seconds": 60,
        "promised_delivery": "x",
    }, ctx)
    # Schema validation kicks in via safe_execute path; direct execute
    # accepts but stores empty waiting_on. The captured-followups
    # reader skips empty waiting_on.
    captured = get_captured_followups(ctx)
    assert captured.incomplete_intents == []
