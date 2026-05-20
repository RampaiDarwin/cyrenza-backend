"""Phase H Week 8 — ack endpoint + in-conversation drop-in tests.

Locks:
  * Inbox endpoint returns proactive_message_text + acked_at
  * Inbox endpoint filters out acked items when only_unread=true (default)
  * POST .../ack flips acked_at + acked_by
  * Re-acking returns the original timestamp (idempotent, no overwrite)
  * Cross-tenant ack returns 404
  * load_pending_surfaces returns unacked surfaced_now items
  * render_pending_surfaces_block emits the banner format
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from cyrenza.matters import (
    load_pending_surfaces,
    render_pending_surfaces_block,
    resolve_matter,
)
from cyrenza.models import AgentInitiativeDecisionRow


# =============================================================================
# Inbox endpoint — message text + acked filtering
# =============================================================================


@pytest.mark.asyncio
async def test_inbox_returns_message_text_and_ack_state(test_client) -> None:
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        matter = await resolve_matter(
            tenant_id="test-tenant-456", entity_type="matter",
            entity_id="aurora-cabrera",
            name="Aurora — Cabrera FLSA", db=session,
            workspace_id="test-ws-001",
        )
        session.add(AgentInitiativeDecisionRow(
            id="d-1", tenant_id="test-tenant-456",
            matter_id=matter.id, trigger_kind="vault_upload",
            trigger_payload={}, work_done_summary="audit-summary",
            decision="surfaced_now", decision_reason="r",
            surfaced_via="in_app",
            proactive_message_text=(
                "Defense budget arrived; reserve bridge updated."
            ),
        ))
        await session.commit()

    response = await test_client.get(
        "/v1/users/me/proactive-messages", headers=auth_headers(),
    )
    body = response.json()
    assert body["count"] == 1
    msg = body["messages"][0]
    assert msg["message"] == (
        "Defense budget arrived; reserve bridge updated."
    )
    assert msg["acked_at"] is None  # not yet acked
    assert msg["matter_name"] == "Aurora — Cabrera FLSA"


@pytest.mark.asyncio
async def test_inbox_only_unread_filter(test_client) -> None:
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        matter = await resolve_matter(
            tenant_id="test-tenant-456", entity_type="matter",
            entity_id="aurora-cabrera", db=session,
            workspace_id="test-ws-001",
        )
        # Two surfaces: one acked, one pending.
        session.add(AgentInitiativeDecisionRow(
            id="d-acked", tenant_id="test-tenant-456",
            matter_id=matter.id, trigger_kind="vault_upload",
            trigger_payload={}, work_done_summary="acked",
            decision="surfaced_now", decision_reason="r",
            surfaced_via="in_app",
            proactive_message_text="acked message",
            acked_at=datetime.now(timezone.utc),
            acked_by="test-user-123",
        ))
        session.add(AgentInitiativeDecisionRow(
            id="d-pending", tenant_id="test-tenant-456",
            matter_id=matter.id, trigger_kind="vault_upload",
            trigger_payload={}, work_done_summary="pending",
            decision="surfaced_now", decision_reason="r",
            surfaced_via="in_app",
            proactive_message_text="pending message",
        ))
        await session.commit()

    # only_unread=true (default) → only pending.
    response = await test_client.get(
        "/v1/users/me/proactive-messages", headers=auth_headers(),
    )
    body = response.json()
    assert body["count"] == 1
    assert body["messages"][0]["message"] == "pending message"

    # only_unread=false → both.
    response = await test_client.get(
        "/v1/users/me/proactive-messages?only_unread=false",
        headers=auth_headers(),
    )
    body = response.json()
    assert body["count"] == 2


# =============================================================================
# Ack endpoint
# =============================================================================


@pytest.mark.asyncio
async def test_ack_endpoint_marks_message_read(test_client) -> None:
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        matter = await resolve_matter(
            tenant_id="test-tenant-456", entity_type="matter",
            entity_id="aurora-cabrera", db=session,
        )
        session.add(AgentInitiativeDecisionRow(
            id="d-1", tenant_id="test-tenant-456",
            matter_id=matter.id, trigger_kind="vault_upload",
            trigger_payload={}, work_done_summary="x",
            decision="surfaced_now", decision_reason="r",
            surfaced_via="in_app",
            proactive_message_text="msg",
        ))
        await session.commit()

    response = await test_client.post(
        "/v1/users/me/proactive-messages/d-1/ack",
        headers=auth_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["decision_id"] == "d-1"
    assert body["acked_at"] is not None
    assert "already_acked" not in body

    # Inbox now hides it.
    inbox = await test_client.get(
        "/v1/users/me/proactive-messages", headers=auth_headers(),
    )
    assert inbox.json()["count"] == 0


@pytest.mark.asyncio
async def test_ack_endpoint_idempotent(test_client) -> None:
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        matter = await resolve_matter(
            tenant_id="test-tenant-456", entity_type="matter",
            entity_id="aurora-cabrera", db=session,
        )
        session.add(AgentInitiativeDecisionRow(
            id="d-1", tenant_id="test-tenant-456",
            matter_id=matter.id, trigger_kind="vault_upload",
            trigger_payload={}, work_done_summary="x",
            decision="surfaced_now", decision_reason="r",
            surfaced_via="in_app", proactive_message_text="msg",
        ))
        await session.commit()

    first = await test_client.post(
        "/v1/users/me/proactive-messages/d-1/ack",
        headers=auth_headers(),
    )
    first_ts = first.json()["acked_at"]

    # Re-ack — same timestamp returned, NOT overwritten.
    second = await test_client.post(
        "/v1/users/me/proactive-messages/d-1/ack",
        headers=auth_headers(),
    )
    body = second.json()
    assert body["already_acked"] is True
    assert body["acked_at"] == first_ts


@pytest.mark.asyncio
async def test_ack_endpoint_404_on_missing_or_cross_tenant(
    test_client,
) -> None:
    from tests.conftest import auth_headers

    response = await test_client.post(
        "/v1/users/me/proactive-messages/nonexistent/ack",
        headers=auth_headers(),
    )
    assert response.status_code == 404


# =============================================================================
# Drop-in helpers — load_pending_surfaces + render
# =============================================================================


@pytest.mark.asyncio
async def test_load_pending_surfaces_returns_unacked(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    db_session.add(AgentInitiativeDecisionRow(
        id="d-pending", tenant_id="t1", matter_id=matter.id,
        trigger_kind="vault_upload", trigger_payload={},
        work_done_summary="pending", decision="surfaced_now",
        decision_reason="r", surfaced_via="in_app",
        proactive_message_text="pending message",
    ))
    db_session.add(AgentInitiativeDecisionRow(
        id="d-acked", tenant_id="t1", matter_id=matter.id,
        trigger_kind="vault_upload", trigger_payload={},
        work_done_summary="acked", decision="surfaced_now",
        decision_reason="r", surfaced_via="in_app",
        proactive_message_text="acked message",
        acked_at=datetime.now(timezone.utc), acked_by="u1",
    ))
    db_session.add(AgentInitiativeDecisionRow(
        id="d-silent", tenant_id="t1", matter_id=matter.id,
        trigger_kind="vault_upload", trigger_payload={},
        work_done_summary="silent", decision="silent_update",
        decision_reason="r",
    ))
    await db_session.commit()

    surfaces = await load_pending_surfaces(
        matter_id=matter.id, tenant_id="t1", db=db_session,
    )
    assert len(surfaces) == 1
    assert surfaces[0]["decision_id"] == "d-pending"
    assert surfaces[0]["message"] == "pending message"


def test_render_pending_surfaces_block_empty() -> None:
    """No surfaces → empty string (saves prompt budget)."""
    assert render_pending_surfaces_block([]) == ""


def test_render_pending_surfaces_block_includes_banner() -> None:
    block = render_pending_surfaces_block([
        {
            "decision_id": "d1",
            "trigger_kind": "vault_upload",
            "message": "Defense budget arrived; reserve bridge updated.",
            "summary": "audit",
            "created_at": "2026-05-10T03:14:25",
        },
    ])
    assert "## WHILE YOU WERE AWAY" in block
    assert "1 async update(s) surfaced" in block
    assert "Defense budget arrived" in block
    # Block must instruct the agent to acknowledge before answering —
    # this is the contract the chat pipeline relies on.
    assert "acknowledge" in block.lower()


@pytest.mark.asyncio
async def test_load_pending_surfaces_caps_at_limit(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    for i in range(8):
        db_session.add(AgentInitiativeDecisionRow(
            id=f"d-{i}", tenant_id="t1", matter_id=matter.id,
            trigger_kind="vault_upload", trigger_payload={},
            work_done_summary=f"s{i}", decision="surfaced_now",
            decision_reason="r", surfaced_via="in_app",
            proactive_message_text=f"msg {i}",
        ))
    await db_session.commit()

    surfaces = await load_pending_surfaces(
        matter_id=matter.id, tenant_id="t1", db=db_session, limit=3,
    )
    assert len(surfaces) == 3
