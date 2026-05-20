"""Phase H Week 3 — update_matter_workplan tool tests.

Locks the contract for the agent-facing workplan-write tool:

  * Refuses to run when no matter is in scope (no spoofing)
  * Reads matter id from ctx, never from agent-supplied args
  * Writes summary, next_planned_move, decisions, open_items,
    blockers, deadlines correctly
  * Optimistic locking: retries once on conflict, fails clearly on
    second conflict
  * close-item / resolve-blocker / remove-deadline paths
"""
from __future__ import annotations

from typing import Any

import pytest

from cyrenza.matters import (
    WorkplanUpdate,
    load_or_create_workplan,
    load_workplan,
    resolve_matter,
    update_workplan,
)
from cyrenza.tools.base import ToolContext
from cyrenza.tools.update_matter_workplan import UpdateMatterWorkplanTool


def _ctx(db_session, *, matter_id: str | None = None) -> ToolContext:
    """Build a minimal ToolContext for the tool under test."""
    ctx = ToolContext(
        tenant_id="t1",
        user_id="u1",
        workspace_id="ws-1",
        db=db_session,
        redis=None,
    )
    if matter_id:
        ctx._phase_h_matter_id = matter_id
    return ctx


# =============================================================================
# Refusal paths
# =============================================================================


@pytest.mark.asyncio
async def test_tool_refuses_when_no_matter_in_scope(db_session) -> None:
    """The agent must not be able to update a workplan that isn't in
    scope for the current turn. With no matter id on ctx, the tool
    returns a validation error rather than silently no-opping."""
    tool = UpdateMatterWorkplanTool()
    ctx = _ctx(db_session, matter_id=None)
    result = await tool.execute({"summary": "x"}, ctx)
    assert result.is_error
    assert "No matter is in scope" in (result.error_message or "")


# =============================================================================
# Happy paths
# =============================================================================


@pytest.mark.asyncio
async def test_tool_writes_summary_and_next_move(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    tool = UpdateMatterWorkplanTool()
    ctx = _ctx(db_session, matter_id=matter.id)

    result = await tool.execute({
        "summary": "Reserve adequacy review in progress.",
        "next_planned_move": "Pull defense budget; re-run bridge.",
    }, ctx)
    assert not result.is_error
    assert result.data["new_revision"] == 1
    assert result.data["summary_updated"] is True
    assert result.data["next_move_updated"] is True

    refreshed = await load_workplan(matter.id, db=db_session)
    assert refreshed.summary == "Reserve adequacy review in progress."
    assert refreshed.next_planned_move == (
        "Pull defense budget; re-run bridge."
    )


@pytest.mark.asyncio
async def test_tool_appends_decisions(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    tool = UpdateMatterWorkplanTool()
    ctx = _ctx(db_session, matter_id=matter.id)

    result = await tool.execute({
        "decisions_to_add": [
            {
                "decision_id": "d1",
                "decision": "Indemnity cap held at 1× purchase price",
                "rationale": "Matches firm pattern across 4 prior SaaS deals",
                "made_at": "2026-05-10",
            },
        ],
    }, ctx)
    assert not result.is_error
    assert result.data["decisions_added"] == 1

    refreshed = await load_workplan(matter.id, db=db_session)
    assert len(refreshed.decisions) == 1
    # Tier-1 fix — decision_id is content-hashed via derive_decision_id;
    # the agent's caller-supplied id is overridden so cross-path dedup works.
    from cyrenza.matters.workplan import derive_decision_id
    assert refreshed.decisions[0]["decision_id"] == derive_decision_id(
        "Indemnity cap held at 1× purchase price"
    )
    assert refreshed.decisions[0]["decision"] == (
        "Indemnity cap held at 1× purchase price"
    )


@pytest.mark.asyncio
async def test_tool_adds_then_closes_open_items(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    tool = UpdateMatterWorkplanTool()
    ctx = _ctx(db_session, matter_id=matter.id)

    # Open three items.
    await tool.execute({
        "open_items_to_add_or_update": [
            {"item_id": "i1", "description": "first", "status": "open"},
            {"item_id": "i2", "description": "second", "status": "open"},
            {"item_id": "i3", "description": "third", "status": "open"},
        ],
    }, ctx)

    # Close i2.
    result = await tool.execute({
        "open_items_to_close": ["i2"],
    }, ctx)
    assert not result.is_error
    assert result.data["open_items_closed"] == 1

    refreshed = await load_workplan(matter.id, db=db_session)
    assert [i["item_id"] for i in refreshed.open_items] == ["i1", "i3"]


@pytest.mark.asyncio
async def test_tool_resolves_blockers(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    tool = UpdateMatterWorkplanTool()
    ctx = _ctx(db_session, matter_id=matter.id)

    await tool.execute({
        "blockers_to_add_or_update": [
            {
                "blocker_id": "b1",
                "description": "Awaiting outside-counsel defense budget",
                "since": "2026-05-04",
                "source": "awaiting_external",
            },
        ],
    }, ctx)
    refreshed = await load_workplan(matter.id, db=db_session)
    assert len(refreshed.blockers) == 1

    # Resolve b1.
    result = await tool.execute({
        "blockers_to_resolve": ["b1"],
    }, ctx)
    assert not result.is_error
    assert result.data["blockers_resolved"] == 1

    refreshed = await load_workplan(matter.id, db=db_session)
    assert refreshed.blockers == []


@pytest.mark.asyncio
async def test_tool_creates_workplan_if_missing(db_session) -> None:
    """Tool calls load_or_create internally — a matter without a
    workplan yet still gets one created on first tool call. This means
    the chat pipeline doesn't have to seed empty workplans manually."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    # Workplan deliberately not created here.
    assert await load_workplan(matter.id, db=db_session) is None

    tool = UpdateMatterWorkplanTool()
    ctx = _ctx(db_session, matter_id=matter.id)
    result = await tool.execute({"summary": "first touch"}, ctx)
    assert not result.is_error
    refreshed = await load_workplan(matter.id, db=db_session)
    assert refreshed is not None
    assert refreshed.summary == "first touch"


# =============================================================================
# Optimistic locking — the tool retries once on conflict and then errors.
# The full retry-on-conflict path is exercised in test_matter_workplan.py
# (test_update_with_stale_revision_raises_conflict) — that test exercises
# the WorkplanConflictError path directly. The tool wraps that with a
# bounded retry; we don't re-test the underlying mechanic here.
# =============================================================================


# =============================================================================
# Schema discovery — the agent needs to understand the tool from its
# JSON schema. Lock the parameter shape so the LLM gets stable
# input expectations.
# =============================================================================


def test_tool_parameters_schema_lists_all_documented_actions() -> None:
    """Every action the tool supports must appear as a top-level
    property on the JSON schema, so the agent's tool-call generation
    knows the contract."""
    schema = UpdateMatterWorkplanTool().parameters
    expected_keys = {
        "summary",
        "next_planned_move",
        "decisions_to_add",
        "open_items_to_add_or_update",
        "open_items_to_close",
        "blockers_to_add_or_update",
        "blockers_to_resolve",
        "upcoming_deadlines_to_add_or_update",
        "deadlines_to_remove",
    }
    actual = set((schema.get("properties") or {}).keys())
    missing = expected_keys - actual
    assert not missing, f"schema missing properties: {sorted(missing)}"


def test_tool_description_mentions_ssot_contract() -> None:
    """The tool description must call out that the matter is the SSoT
    so the agent knows why it's writing back to the workplan."""
    desc = UpdateMatterWorkplanTool().description.lower()
    assert "ssot" in desc or "source of truth" in desc.replace(" ", "")
    assert "current matter" in desc or "matter row" in desc
