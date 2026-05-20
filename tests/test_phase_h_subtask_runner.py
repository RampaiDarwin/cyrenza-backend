"""Phase H Week 6 — sub-task runner + event-hook tests.

Locks the contract for the bounded async sub-task:

  * Sub-task runner returns no-op when LLM is unavailable
  * Sub-task runner parses + applies workplan updates
  * Schema-mismatch responses degrade to no-op
  * Event hooks resolve matters and enqueue triggers idempotently
  * Vault upload hook drops silently when the file isn't matter-scoped
"""
from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza.matters import (
    load_or_create_workplan,
    load_workplan,
    resolve_matter,
)
from cyrenza.matters.event_hooks import (
    maybe_enqueue_for_delegation_complete,
    maybe_enqueue_for_vault_file,
    maybe_enqueue_for_watcher_firing,
)
from cyrenza.models import AsyncWorkQueueRow
from cyrenza.workers.initiative_decider import _SubTaskResult
from cyrenza.workers.sub_task_runner import (
    _apply_workplan_updates,
    _parse_subtask_response,
    run_sub_task,
)


# =============================================================================
# Sub-task runner — LLM stub paths
# =============================================================================


async def _make_item_and_matter(db_session, trigger_kind="vault_upload"):
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    item = AsyncWorkQueueRow(
        id="q1", tenant_id="t1", matter_id=matter.id,
        agent_id="cy_finance", trigger_kind=trigger_kind,
        trigger_payload={"file_id": "f-1"}, status="claimed", attempts=0,
        max_attempts=3,
    )
    db_session.add(item)
    await db_session.flush()
    return item, matter


@pytest.mark.asyncio
async def test_subtask_returns_noop_when_llm_unavailable(db_session) -> None:
    """The runner returns a no-op result when the LLM call fails. The
    initiative decider downstream then lands on silent_update."""
    item, matter = await _make_item_and_matter(db_session)
    workplan = await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )

    with patch(
        "cyrenza.workers.sub_task_runner._call_subtask_llm",
        new=AsyncMock(return_value=None),
    ):
        result = await run_sub_task(
            item=item, matter=matter, workplan=workplan, db=db_session,
        )
    assert isinstance(result, _SubTaskResult)
    assert result.workplan_changed is False
    assert "unavailable" in result.work_done_summary.lower()


@pytest.mark.asyncio
async def test_subtask_returns_noop_when_response_invalid_json(
    db_session,
) -> None:
    item, matter = await _make_item_and_matter(db_session)
    workplan = await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )

    with patch(
        "cyrenza.workers.sub_task_runner._call_subtask_llm",
        new=AsyncMock(return_value="not-json-at-all"),
    ):
        result = await run_sub_task(
            item=item, matter=matter, workplan=workplan, db=db_session,
        )
    assert result.workplan_changed is False
    assert "schema" in result.work_done_summary.lower()


@pytest.mark.asyncio
async def test_subtask_parses_and_applies_workplan_update(db_session) -> None:
    item, matter = await _make_item_and_matter(db_session, "delegation_complete")
    workplan = await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )

    payload = {
        "workplan_summary": "Delegation completed; bridge re-run.",
        "workplan_next_move": "Send updated memo to deal team.",
        "decisions_to_add": [
            {
                "decision_id": "d-1",
                "decision": "Treat note as Section 365 conversion",
                "rationale": "Restructuring specialist confirmed",
            },
        ],
        "blockers_to_resolve": [],
        "open_items_to_close": [],
        "open_items_to_add_or_update": [],
        "blockers_to_add_or_update": [],
        "upcoming_deadlines_to_add_or_update": [],
        "deadlines_to_remove": [],
        "signals": {
            "blocker_resolved": True,
            "new_blocker_added": False,
            "new_decision": True,
            "deadline_within_48h": False,
        },
        "proposed_user_message": (
            "Restructuring specialist confirmed Section 365 treatment. "
            "Memo bridge updated."
        ),
        "work_done_summary": (
            "Recorded the Section 365 decision; updated summary + next move."
        ),
    }
    raw = "```json\n" + __import__("json").dumps(payload) + "\n```"

    with patch(
        "cyrenza.workers.sub_task_runner._call_subtask_llm",
        new=AsyncMock(return_value=raw),
    ):
        result = await run_sub_task(
            item=item, matter=matter, workplan=workplan, db=db_session,
        )

    assert result.workplan_changed is True
    assert result.blocker_resolved is True
    assert result.new_decision is True
    assert "Section 365" in (result.proposed_user_message or "")

    # Workplan actually got the update.
    refreshed = await load_workplan(matter.id, db=db_session)
    assert refreshed.summary == "Delegation completed; bridge re-run."
    assert refreshed.next_planned_move == (
        "Send updated memo to deal team."
    )
    # Tier-1 fix — decision_id is now content-hashed, so we match by
    # decision text instead of caller-supplied id.
    assert any(
        d.get("decision") == "Treat note as Section 365 conversion"
        for d in (refreshed.decisions or [])
    )


@pytest.mark.asyncio
async def test_subtask_no_change_when_payload_empty(db_session) -> None:
    """When the LLM emits an empty-changes payload (everything null /
    empty), workplan_changed is False and no DB write happens."""
    item, matter = await _make_item_and_matter(db_session)
    workplan = await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )

    payload = {
        "workplan_summary": None,
        "workplan_next_move": None,
        "decisions_to_add": [],
        "open_items_to_add_or_update": [],
        "open_items_to_close": [],
        "blockers_to_add_or_update": [],
        "blockers_to_resolve": [],
        "upcoming_deadlines_to_add_or_update": [],
        "deadlines_to_remove": [],
        "signals": {
            "blocker_resolved": False, "new_blocker_added": False,
            "new_decision": False, "deadline_within_48h": False,
        },
        "proposed_user_message": None,
        "work_done_summary": "Trigger did not warrant a workplan change.",
    }
    raw = __import__("json").dumps(payload)

    with patch(
        "cyrenza.workers.sub_task_runner._call_subtask_llm",
        new=AsyncMock(return_value=raw),
    ):
        result = await run_sub_task(
            item=item, matter=matter, workplan=workplan, db=db_session,
        )

    assert result.workplan_changed is False
    refreshed = await load_workplan(matter.id, db=db_session)
    assert refreshed.revision == 0


# =============================================================================
# Parse helper — defensive paths
# =============================================================================


def test_parse_strips_markdown_fence() -> None:
    payload = '```json\n{"work_done_summary": "x"}\n```'
    parsed = _parse_subtask_response(payload)
    assert parsed == {"work_done_summary": "x"}


def test_parse_returns_none_on_invalid_json() -> None:
    assert _parse_subtask_response("not json") is None
    assert _parse_subtask_response("[1,2,3]") is None  # not a dict
    assert _parse_subtask_response("") is None


# =============================================================================
# Event hooks — resolve matter + enqueue trigger idempotently
# =============================================================================


@pytest.mark.asyncio
async def test_vault_hook_drops_when_file_not_matter_scoped(
    db_session,
) -> None:
    """A vault file without entity_type / entity_id is workspace-level
    only; the hook silently does nothing."""
    await maybe_enqueue_for_vault_file(
        tenant_id="t1",
        entity_type=None,
        entity_id=None,
        file_id="f-1",
        filename="random.pdf",
        workspace_id="ws-1",
        db=db_session,
    )
    from sqlalchemy import select
    rows = (await db_session.execute(select(AsyncWorkQueueRow))).scalars().all()
    assert rows == []


@pytest.mark.asyncio
async def test_vault_hook_resolves_matter_and_enqueues(db_session) -> None:
    await maybe_enqueue_for_vault_file(
        tenant_id="t1",
        entity_type="matter",
        entity_id="aurora-cabrera",
        file_id="f-1",
        filename="reserve_memo.docx",
        workspace_id="ws-1",
        db=db_session,
    )
    from sqlalchemy import select
    rows = (await db_session.execute(select(AsyncWorkQueueRow))).scalars().all()
    assert len(rows) == 1
    assert rows[0].trigger_kind == "vault_upload"
    assert rows[0].trigger_payload["file_id"] == "f-1"


@pytest.mark.asyncio
async def test_watcher_hook_resolves_and_enqueues(db_session) -> None:
    await maybe_enqueue_for_watcher_firing(
        tenant_id="t1",
        entity_type="matter",
        entity_id="aurora-cabrera",
        watcher_id="w-1",
        firing_id="fire-1",
        db=db_session,
    )
    from sqlalchemy import select
    rows = (await db_session.execute(select(AsyncWorkQueueRow))).scalars().all()
    assert len(rows) == 1
    assert rows[0].trigger_kind == "watcher_firing"
    assert rows[0].trigger_payload["watcher_id"] == "w-1"
    assert rows[0].trigger_payload["firing_id"] == "fire-1"


@pytest.mark.asyncio
async def test_delegation_hook_drops_when_not_matter_scoped(
    db_session,
) -> None:
    await maybe_enqueue_for_delegation_complete(
        tenant_id="t1",
        entity_type=None,
        entity_id=None,
        delegation_id="del-1",
        from_agent="cy_finance",
        to_agent="cy_legal",
        db=db_session,
    )
    from sqlalchemy import select
    rows = (await db_session.execute(select(AsyncWorkQueueRow))).scalars().all()
    assert rows == []


@pytest.mark.asyncio
async def test_delegation_hook_enqueues_when_scoped(db_session) -> None:
    await maybe_enqueue_for_delegation_complete(
        tenant_id="t1",
        entity_type="matter",
        entity_id="aurora-cabrera",
        delegation_id="del-1",
        from_agent="cy_finance",
        to_agent="cy_legal",
        db=db_session,
    )
    from sqlalchemy import select
    rows = (await db_session.execute(select(AsyncWorkQueueRow))).scalars().all()
    assert len(rows) == 1
    assert rows[0].trigger_kind == "delegation_complete"
    assert rows[0].trigger_payload["from_agent"] == "cy_finance"
    assert rows[0].trigger_payload["to_agent"] == "cy_legal"
