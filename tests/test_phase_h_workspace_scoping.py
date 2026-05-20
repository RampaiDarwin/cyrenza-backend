"""Phase H — workspace-membership scoping for proactive surfaces.

Locks the contract that:

  * ``list_user_visible_workspace_ids`` returns workspaces the user
    owns + workspaces they're a member of.
  * The proactive-messages inbox does NOT return notifications for
    matters in another user's personal workspace.
  * The daily-brief reassignment-suggestion collector does NOT return
    suggestions for matters in another user's personal workspace.
  * The daily-brief matter-async-items collector does NOT return
    queued_for_brief items for matters in another user's personal
    workspace.
  * Shared workspaces show their matters' surfaces to every member.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from cyrenza.app_utils import list_user_visible_workspace_ids
from cyrenza.matters import resolve_matter
from cyrenza.models import (
    AgentConsultationRow,
    AgentInitiativeDecisionRow,
    MatterConversationLinkRow,
    TenantRow,
    UserRow,
    WorkspaceMemberRow,
    WorkspaceRow,
)


async def _seed_two_users_with_personal_workspaces(db_session) -> None:
    """Two users in the same tenant, each with their own personal
    workspace. The default Cyrenza shape — no shared work yet."""
    db_session.add(TenantRow(
        id="t1", name="t", slug="t1",
        plan="enterprise",
        enabled_industries=["legal", "finance"],
    ))
    for uid in ("alice", "bob"):
        db_session.add(UserRow(
            id=uid, tenant_id="t1",
            email=f"{uid}@cyrenza.com", username=uid,
            password_hash="x", role="member", status="active",
            email_verified=True,
        ))
        db_session.add(WorkspaceRow(
            id=f"ws-{uid}", tenant_id="t1",
            name=f"{uid} personal", slug=f"{uid}-personal",
            owner_id=uid, is_personal=True,
        ))


async def _seed_shared_workspace_with_two_members(db_session) -> None:
    """Two users in a shared workspace. The collaboration mode."""
    db_session.add(WorkspaceRow(
        id="ws-shared", tenant_id="t1",
        name="Litigation Team", slug="lit-team",
        owner_id="alice", is_personal=False,
    ))
    db_session.add(WorkspaceMemberRow(
        workspace_id="ws-shared", user_id="bob", role="member",
    ))


# =============================================================================
# list_user_visible_workspace_ids
# =============================================================================


@pytest.mark.asyncio
async def test_visible_workspaces_includes_owned_personal(db_session) -> None:
    await _seed_two_users_with_personal_workspaces(db_session)
    await db_session.commit()

    visible = await list_user_visible_workspace_ids(
        tenant_id="t1", user_id="alice", session=db_session,
    )
    assert "ws-alice" in visible
    assert "ws-bob" not in visible


@pytest.mark.asyncio
async def test_visible_workspaces_includes_shared_membership(
    db_session,
) -> None:
    await _seed_two_users_with_personal_workspaces(db_session)
    await _seed_shared_workspace_with_two_members(db_session)
    await db_session.commit()

    visible_alice = await list_user_visible_workspace_ids(
        tenant_id="t1", user_id="alice", session=db_session,
    )
    visible_bob = await list_user_visible_workspace_ids(
        tenant_id="t1", user_id="bob", session=db_session,
    )
    # Alice owns the shared workspace + her personal workspace.
    assert set(visible_alice) == {"ws-alice", "ws-shared"}
    # Bob is a member of the shared + owns his personal.
    assert set(visible_bob) == {"ws-bob", "ws-shared"}


@pytest.mark.asyncio
async def test_visible_workspaces_empty_for_unknown_user(db_session) -> None:
    await _seed_two_users_with_personal_workspaces(db_session)
    await db_session.commit()

    visible = await list_user_visible_workspace_ids(
        tenant_id="t1", user_id="charlie-doesnt-exist", session=db_session,
    )
    assert visible == []


# =============================================================================
# Inbox: list_user_proactive_messages
# =============================================================================


@pytest.mark.asyncio
async def test_inbox_does_not_leak_other_users_personal_workspace_matters(
    test_client,
) -> None:
    """Two users in the same tenant. Each has their own personal
    workspace + a matter in it. Each should only see their own matter's
    surfaces in the proactive-messages inbox."""
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        # Set up two more users with personal workspaces, alongside the
        # default "test-user-123" / "test-ws-001" the test_client seeds.
        for uid in ("alice", "bob"):
            session.add(UserRow(
                id=uid, tenant_id="test-tenant-456",
                email=f"{uid}@cyrenza.com", username=uid,
                password_hash="x", role="member", status="active",
                email_verified=True,
            ))
            session.add(WorkspaceRow(
                id=f"ws-{uid}", tenant_id="test-tenant-456",
                name=f"{uid} personal", slug=f"{uid}-personal",
                owner_id=uid, is_personal=True,
            ))
        # Alice's matter in Alice's personal workspace.
        alice_matter = await resolve_matter(
            tenant_id="test-tenant-456",
            entity_type="matter", entity_id="alice-aurora",
            db=session, workspace_id="ws-alice",
        )
        # Bob's matter in Bob's personal workspace.
        bob_matter = await resolve_matter(
            tenant_id="test-tenant-456",
            entity_type="matter", entity_id="bob-polaris",
            db=session, workspace_id="ws-bob",
        )
        # surfaced_now decision on each matter.
        session.add(AgentInitiativeDecisionRow(
            id="d-alice", tenant_id="test-tenant-456",
            matter_id=alice_matter.id, trigger_kind="vault_upload",
            trigger_payload={}, work_done_summary="alice work",
            decision="surfaced_now",
            decision_reason="r", surfaced_via="in_app",
            proactive_message_text="alice message",
        ))
        session.add(AgentInitiativeDecisionRow(
            id="d-bob", tenant_id="test-tenant-456",
            matter_id=bob_matter.id, trigger_kind="vault_upload",
            trigger_payload={}, work_done_summary="bob work",
            decision="surfaced_now",
            decision_reason="r", surfaced_via="in_app",
            proactive_message_text="bob message",
        ))
        await session.commit()

    # Alice's inbox shouldn't include Bob's personal-workspace matter.
    response = await test_client.get(
        "/v1/users/me/proactive-messages",
        headers=auth_headers(user_id="alice"),
    )
    assert response.status_code == 200
    body = response.json()
    decision_ids = {m["decision_id"] for m in body["messages"]}
    assert "d-alice" in decision_ids
    assert "d-bob" not in decision_ids


@pytest.mark.asyncio
async def test_inbox_shows_shared_workspace_matters_to_all_members(
    test_client,
) -> None:
    """A shared workspace's matter surfaces should reach every member."""
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        for uid in ("alice", "bob"):
            session.add(UserRow(
                id=uid, tenant_id="test-tenant-456",
                email=f"{uid}@cyrenza.com", username=uid,
                password_hash="x", role="member", status="active",
                email_verified=True,
            ))
        session.add(WorkspaceRow(
            id="ws-shared", tenant_id="test-tenant-456",
            name="Litigation Team", slug="lit-team",
            owner_id="alice", is_personal=False,
        ))
        session.add(WorkspaceMemberRow(
            workspace_id="ws-shared", user_id="bob", role="member",
        ))
        shared_matter = await resolve_matter(
            tenant_id="test-tenant-456",
            entity_type="matter", entity_id="team-aurora",
            db=session, workspace_id="ws-shared",
        )
        session.add(AgentInitiativeDecisionRow(
            id="d-shared", tenant_id="test-tenant-456",
            matter_id=shared_matter.id, trigger_kind="vault_upload",
            trigger_payload={}, work_done_summary="team work",
            decision="surfaced_now",
            decision_reason="r", surfaced_via="in_app",
            proactive_message_text="team message",
        ))
        await session.commit()

    # Alice (owner) sees it.
    r_alice = await test_client.get(
        "/v1/users/me/proactive-messages",
        headers=auth_headers(user_id="alice"),
    )
    assert "d-shared" in {
        m["decision_id"] for m in r_alice.json()["messages"]
    }
    # Bob (member) also sees it.
    r_bob = await test_client.get(
        "/v1/users/me/proactive-messages",
        headers=auth_headers(user_id="bob"),
    )
    assert "d-shared" in {
        m["decision_id"] for m in r_bob.json()["messages"]
    }


# =============================================================================
# Daily brief — reassignment suggestions are workspace-scoped
# =============================================================================


@pytest.mark.asyncio
async def test_brief_reassignment_does_not_leak_across_personal_workspaces(
    db_session,
) -> None:
    from cyrenza.scheduler.brief_composer import (
        _collect_matter_reassignment_suggestions,
    )
    await _seed_two_users_with_personal_workspaces(db_session)
    # Bob has a matter in his personal workspace with sustained
    # cross-archetype delegation that would trip the suggestion.
    bob_matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="bob-aurora", db=db_session,
        assigned_agent_id="legal_litigation",
        workspace_id="ws-bob",
    )
    db_session.add(MatterConversationLinkRow(
        matter_id=bob_matter.id, conversation_id="c1", tenant_id="t1",
    ))
    for i in range(8):
        db_session.add(AgentConsultationRow(
            id=f"con-{i}", tenant_id="t1", conversation_id="c1",
            user_id="bob",
            from_agent="legal_litigation",
            to_agent="legal_corporate",
            sub_question="?", answer_text="x",
        ))
    await db_session.commit()

    # Alice asks for her brief — must NOT receive Bob's matter
    # reassignment suggestion.
    items = await _collect_matter_reassignment_suggestions(
        db_session, tenant_id="t1", user_id="alice",
    )
    assert items == []

    # Bob asks for his — gets the suggestion.
    items_bob = await _collect_matter_reassignment_suggestions(
        db_session, tenant_id="t1", user_id="bob",
    )
    assert len(items_bob) == 1
    assert items_bob[0].extra["suggested_agent_id"] == "legal_corporate"


# =============================================================================
# Daily brief — matter async items are workspace-scoped
# =============================================================================


@pytest.mark.asyncio
async def test_brief_matter_async_items_workspace_scoped(db_session) -> None:
    from cyrenza.scheduler.brief_composer import (
        _collect_matter_async_items,
    )
    await _seed_two_users_with_personal_workspaces(db_session)
    bob_matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="bob-aurora", db=db_session,
        workspace_id="ws-bob",
    )
    db_session.add(AgentInitiativeDecisionRow(
        id="d-bob", tenant_id="t1", matter_id=bob_matter.id,
        trigger_kind="vault_upload", trigger_payload={},
        work_done_summary="bob's matter activity",
        decision="queued_for_brief",
        decision_reason="r", surfaced_via=None,
    ))
    await db_session.commit()

    items_alice = await _collect_matter_async_items(
        db_session, tenant_id="t1", user_id="alice",
        window_start=datetime.now(timezone.utc) - timedelta(hours=24),
    )
    assert items_alice == []

    items_bob = await _collect_matter_async_items(
        db_session, tenant_id="t1", user_id="bob",
        window_start=datetime.now(timezone.utc) - timedelta(hours=24),
    )
    assert len(items_bob) == 1
    assert items_bob[0].source_id == "d-bob"
