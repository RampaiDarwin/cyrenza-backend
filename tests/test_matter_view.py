"""Phase H Week 3 — MatterView aggregator + ## MATTER STATE rendering.

The MatterView is the single-source-of-truth read path: callers ask
for ``load_matter_view`` and get a structured object with the matter
row, its workplan, and the joined history. The render helper turns
this into the system-prompt block the agent reads at the top of every
entity-scoped turn.

These tests lock:
  * load_matter_view shape — empty branches degrade silently
  * load_matter_view returns workplan when present
  * render_matter_state_block returns "" on empty input (saves prompt budget)
  * render_matter_state_block contains expected sections when populated
  * render_matter_state_block carries the SSoT phrase
"""
from __future__ import annotations

import pytest

from cyrenza.matters import (
    MatterView,
    WorkplanUpdate,
    load_matter_view,
    load_or_create_workplan,
    render_matter_state_block,
    resolve_matter,
    update_workplan,
)
from cyrenza.matters.view import (
    RecentArtifact,
    RecentConversation,
    RecentVaultFile,
)


@pytest.mark.asyncio
async def test_load_view_returns_view_with_no_history(db_session) -> None:
    """A freshly-created matter has no workplan and no history. The
    view loads cleanly with empty lists everywhere."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    view = await load_matter_view(matter=matter, db=db_session)
    assert view.matter.id == matter.id
    assert view.workplan is None
    assert view.recent_conversations == []
    assert view.recent_artifacts == []
    assert view.recent_vault_files == []
    assert view.top_memories == []
    assert view.delegated_work_in_flight == []


@pytest.mark.asyncio
async def test_load_view_returns_workplan_when_present(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )
    await update_workplan(
        matter_id=matter.id, expected_revision=0,
        update_payload=WorkplanUpdate(
            summary="Reserve adequacy review in progress.",
            next_planned_move="Pull defense budget and re-run bridge.",
        ),
        db=db_session,
    )
    view = await load_matter_view(matter=matter, db=db_session)
    assert view.workplan is not None
    assert view.workplan.summary == "Reserve adequacy review in progress."
    assert view.workplan.next_planned_move == (
        "Pull defense budget and re-run bridge."
    )
    assert view.workplan.revision == 1


@pytest.mark.asyncio
async def test_load_view_filters_delegated_work_to_in_flight(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )
    await update_workplan(
        matter_id=matter.id, expected_revision=0,
        update_payload=WorkplanUpdate(
            delegated_work=[
                {
                    "delegation_id": "d1",
                    "to_agent_id": "cy_legal_bankruptcy",
                    "sub_question": "convertible note treatment",
                    "status": "in_progress",
                    "started_at": "2026-05-09",
                },
                {
                    "delegation_id": "d2",
                    "to_agent_id": "cy_finance_credit",
                    "sub_question": "earn-out clawback",
                    "status": "done",
                    "started_at": "2026-05-08",
                },
            ],
        ),
        db=db_session,
    )
    view = await load_matter_view(matter=matter, db=db_session)
    assert len(view.delegated_work_in_flight) == 1
    assert view.delegated_work_in_flight[0]["delegation_id"] == "d1"


# =============================================================================
# render_matter_state_block
# =============================================================================


def test_render_returns_empty_when_view_is_bare() -> None:
    """A view with no workplan + no history returns "" — saves prompt
    budget. The prompt assembler skips empty matter blocks."""
    from cyrenza.matters.view import MatterView
    from cyrenza.models import MatterRow

    bare_matter = MatterRow(
        id="m1", tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", name="Aurora — Cabrera",
        status="active", priority="normal",
        async_work_enabled=True, proactive_surfacing_enabled=True,
        max_proactive_messages_per_day=3,
    )
    view = MatterView(matter=bare_matter, workplan=None)
    assert render_matter_state_block(view) == ""


@pytest.mark.asyncio
async def test_render_includes_summary_and_next_move(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
        name="Aurora — Cabrera FLSA action",
    )
    await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )
    await update_workplan(
        matter_id=matter.id, expected_revision=0,
        update_payload=WorkplanUpdate(
            summary="Reserve adequacy review in progress.",
            next_planned_move="Pull the defense budget and re-run the bridge.",
        ),
        db=db_session,
    )
    view = await load_matter_view(matter=matter, db=db_session)
    block = render_matter_state_block(view)

    # Header carries the matter name + entity
    # Industry-adaptive noun — "MATTER" for legal/default, "DEAL" for
    # finance, "PROPERTY" for real estate, etc.
    assert "## MATTER STATE — Aurora — Cabrera FLSA action" in block
    # Summary + next move land in the prose
    assert "Reserve adequacy review in progress." in block
    assert "Pull the defense budget and re-run the bridge." in block
    # SSoT phrasing is part of the block — locks the architectural intent
    # ("matter record" with lowercase matter for the legal/default case)
    assert "matter record is the canonical source of truth" in block


@pytest.mark.asyncio
async def test_render_lists_open_items_with_status(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )
    await update_workplan(
        matter_id=matter.id, expected_revision=0,
        update_payload=WorkplanUpdate(
            open_items=[
                {
                    "item_id": "oi1",
                    "description": "Reserve memo for Cabrera",
                    "status": "blocked",
                    "blocker_id": "b1",
                },
                {
                    "item_id": "oi2",
                    "description": "Working capital reconciliation",
                    "status": "in_progress",
                },
            ],
        ),
        db=db_session,
    )
    view = await load_matter_view(matter=matter, db=db_session)
    block = render_matter_state_block(view)
    assert "Open items (2):" in block
    assert "Reserve memo for Cabrera" in block
    assert "blocked" in block
    assert "in_progress" in block


@pytest.mark.asyncio
async def test_render_lists_recent_decisions_with_rationale(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )
    await update_workplan(
        matter_id=matter.id, expected_revision=0,
        update_payload=WorkplanUpdate(
            decisions=[
                {
                    "decision_id": "d1",
                    "decision": "Indemnity cap held at 1× purchase price",
                    "rationale": "Matches firm pattern across 4 prior SaaS deals",
                    "made_at": "2026-05-07",
                },
            ],
        ),
        db=db_session,
    )
    view = await load_matter_view(matter=matter, db=db_session)
    block = render_matter_state_block(view)
    assert "Recent decisions" in block
    assert "Indemnity cap held at 1× purchase price" in block
    assert "Matches firm pattern" in block


@pytest.mark.asyncio
async def test_render_lists_blockers(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )
    await update_workplan(
        matter_id=matter.id, expected_revision=0,
        update_payload=WorkplanUpdate(
            blockers=[
                {
                    "blocker_id": "b1",
                    "description": "Awaiting outside-counsel defense budget",
                    "since": "2026-05-04",
                    "source": "awaiting_external",
                },
            ],
        ),
        db=db_session,
    )
    view = await load_matter_view(matter=matter, db=db_session)
    block = render_matter_state_block(view)
    assert "Blockers (1):" in block
    assert "Awaiting outside-counsel defense budget" in block
    assert "awaiting_external" in block


@pytest.mark.asyncio
async def test_render_lists_delegated_work_in_flight(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )
    await update_workplan(
        matter_id=matter.id, expected_revision=0,
        update_payload=WorkplanUpdate(
            delegated_work=[
                {
                    "delegation_id": "d1",
                    "to_agent_id": "cy_legal_bankruptcy_counsel",
                    "sub_question": "Section 365 treatment of convertible note",
                    "status": "in_progress",
                    "started_at": "2026-05-09",
                },
            ],
        ),
        db=db_session,
    )
    view = await load_matter_view(matter=matter, db=db_session)
    block = render_matter_state_block(view)
    assert "Delegated work in flight:" in block
    assert "cy_legal_bankruptcy_counsel" in block
    assert "Section 365 treatment of convertible note" in block


# =============================================================================
# Single-source-of-truth invariants
# =============================================================================


@pytest.mark.asyncio
async def test_render_uses_industry_adaptive_noun(db_session) -> None:
    """The rendered block adapts its noun to the matter's entity_type
    so the prompt reads naturally per-vertical: MATTER for legal,
    DEAL for finance, PROPERTY for real estate, etc."""
    from cyrenza.matters.view import render_matter_state_block

    cases = [
        ("matter", "## MATTER STATE", "matter record"),
        ("deal", "## DEAL STATE", "deal record"),
        ("property", "## PROPERTY STATE", "property record"),
        ("engagement", "## ENGAGEMENT STATE", "engagement record"),
        ("project", "## PROJECT STATE", "project record"),
        ("client", "## CLIENT STATE", "client record"),
    ]
    for entity_type, expected_header, expected_ssot in cases:
        matter = await resolve_matter(
            tenant_id="t1", entity_type=entity_type,
            entity_id=f"x-{entity_type}", db=db_session,
        )
        await load_or_create_workplan(
            matter_id=matter.id, tenant_id="t1", db=db_session,
        )
        # Touch the workplan so render returns non-empty.
        await update_workplan(
            matter_id=matter.id, expected_revision=0,
            update_payload=WorkplanUpdate(summary=f"working on a {entity_type}"),
            db=db_session,
        )
        view = await load_matter_view(matter=matter, db=db_session)
        block = render_matter_state_block(view)
        assert expected_header in block, (
            f"entity_type={entity_type!r}: expected header "
            f"{expected_header!r}; block: {block!r}"
        )
        assert expected_ssot in block, (
            f"entity_type={entity_type!r}: expected SSoT phrase "
            f"{expected_ssot!r}; block: {block!r}"
        )


def test_matter_view_module_exports_load_and_render() -> None:
    """The matters module's public surface includes the SSoT read path
    + the render helper. Drift on these export names breaks the
    pipeline integration."""
    from cyrenza.matters import (
        MatterView,
        load_matter_view,
        render_matter_state_block,
    )
    assert callable(load_matter_view)
    assert callable(render_matter_state_block)
    assert MatterView is not None


@pytest.mark.asyncio
async def test_render_block_explicitly_states_ssot_contract(db_session) -> None:
    """The rendered block must explicitly tell the agent the matter row
    is the canonical record. This is the SSoT contract surfaced into
    the agent's operating context every turn."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    await load_or_create_workplan(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )
    await update_workplan(
        matter_id=matter.id, expected_revision=0,
        update_payload=WorkplanUpdate(
            summary="Reserve work in progress.",
        ),
        db=db_session,
    )
    view = await load_matter_view(matter=matter, db=db_session)
    block = render_matter_state_block(view)
    # The SSoT phrase — "<noun> record is the canonical source of
    # truth" — is what tells the agent how to read the state. The
    # noun adapts to the entity_type ("matter" / "deal" / "property"
    # / etc.) so the contract reads naturally per-vertical.
    assert "is the canonical source of truth" in block
    # For a matter-type entity, the noun is "matter".
    assert "matter record" in block


# =============================================================================
# Prompt-assembly integration
# =============================================================================


def test_build_system_prompt_includes_matter_state_block() -> None:
    """When matter_state_block is provided, build_system_prompt
    includes it. Empty / None means the section is skipped."""
    from cyrenza.pipeline.prompt import build_system_prompt
    spec = {
        "agent_id": "test-agent",
        "name": "Test",
        "system_prompt": "You are a test agent.",
    }
    out = build_system_prompt(
        spec,
        matter_state_block=(
            "## MATTER STATE — Aurora\n\nReserve work in progress.\n"
        ),
    )
    assert "## MATTER STATE — Aurora" in out
    assert "Reserve work in progress." in out


def test_build_system_prompt_skips_empty_matter_state() -> None:
    from cyrenza.pipeline.prompt import build_system_prompt
    spec = {
        "agent_id": "test-agent",
        "name": "Test",
        "system_prompt": "You are a test agent.",
    }
    out = build_system_prompt(spec, matter_state_block="")
    assert "## MATTER STATE" not in out
    out_none = build_system_prompt(spec, matter_state_block=None)
    assert "## MATTER STATE" not in out_none


# =============================================================================
# ChatRequest entity-scope fields
# =============================================================================


def test_chat_request_carries_entity_scope_fields() -> None:
    """ChatRequest now accepts entity_type + entity_id so the FE can
    scope a turn to a matter. Both default to None; either alone is
    ignored by the resolver."""
    from cyrenza.models import ChatRequest

    req = ChatRequest(
        message="Update the Cabrera reserve memo.",
        workspace_id="ws-1",
        entity_type="matter",
        entity_id="aurora-cabrera",
    )
    assert req.entity_type == "matter"
    assert req.entity_id == "aurora-cabrera"

    # Defaults are None — backwards compatible with all existing callers.
    bare = ChatRequest(message="Hi", workspace_id="ws-1")
    assert bare.entity_type is None
    assert bare.entity_id is None
