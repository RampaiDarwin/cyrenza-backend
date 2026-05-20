"""Phase H Week 7 — proactive delivery + inbox endpoint + brief integration tests.

Locks:
  * deliver_proactive_message bumps matter.last_proactive_message_at
  * GET /v1/users/me/proactive-messages returns surfaced_now items
    joined with matter metadata
  * Daily-brief composer picks up queued_for_brief items
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from cyrenza.matters import resolve_matter
from cyrenza.models import (
    AgentInitiativeDecisionRow,
    MatterRow,
)
from cyrenza.workers.delivery import deliver_proactive_message


# =============================================================================
# deliver_proactive_message
# =============================================================================


@pytest.mark.asyncio
async def test_delivery_bumps_last_proactive_message_at(db_session) -> None:
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    assert matter.last_proactive_message_at is None

    now = datetime.now(timezone.utc)
    await deliver_proactive_message(
        matter=matter,
        decision_id="d1",
        channel="in_app",
        message="Defense budget arrived; reserve bridge updated.",
        db=db_session,
        now=now,
    )
    await db_session.flush()
    await db_session.refresh(matter)
    assert matter.last_proactive_message_at is not None


@pytest.mark.asyncio
async def test_delivery_handles_all_documented_channels(db_session) -> None:
    """The four channels (in_app, next_conversation, email, slack) all
    return cleanly. Real provider wiring is the only thing left for
    email + slack to actually send."""
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
    )
    for channel in ("in_app", "next_conversation", "email", "slack"):
        await deliver_proactive_message(
            matter=matter, decision_id="d-x", channel=channel,
            message="x", db=db_session,
        )


# =============================================================================
# GET /v1/users/me/proactive-messages
# =============================================================================


@pytest.mark.asyncio
async def test_proactive_messages_endpoint_lists_surfaced_decisions(
    test_client,
) -> None:
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        matter = await resolve_matter(
            tenant_id="test-tenant-456", entity_type="matter",
            entity_id="aurora-cabrera",
            name="Aurora — Cabrera FLSA action", db=session,
            workspace_id="test-ws-001",
        )
        # Seed three decisions: 2 surfaced, 1 silent_update — the
        # endpoint should only return the surfaced ones.
        for i, dec in enumerate([
            "surfaced_now", "surfaced_now", "silent_update",
        ]):
            row = AgentInitiativeDecisionRow(
                id=f"d-{i}", tenant_id="test-tenant-456",
                matter_id=matter.id,
                trigger_kind="vault_upload", trigger_payload={},
                work_done_summary=f"summary {i}",
                decision=dec,
                decision_reason=f"reason {i}",
                surfaced_via="in_app" if dec == "surfaced_now" else None,
            )
            session.add(row)
        await session.commit()

    response = await test_client.get(
        "/v1/users/me/proactive-messages",
        headers=auth_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 2
    summaries = {m["summary"] for m in body["messages"]}
    assert "summary 0" in summaries
    assert "summary 1" in summaries
    # silent_update is not in the list.
    assert "summary 2" not in summaries


@pytest.mark.asyncio
async def test_proactive_messages_endpoint_respects_lookback_window(
    test_client,
) -> None:
    """Items older than the lookback window are excluded."""
    from tests.conftest import auth_headers

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        matter = await resolve_matter(
            tenant_id="test-tenant-456", entity_type="matter",
            entity_id="aurora-cabrera", db=session,
            workspace_id="test-ws-001",
        )
        # One recent, one old (10 days).
        recent = AgentInitiativeDecisionRow(
            id="d-recent", tenant_id="test-tenant-456",
            matter_id=matter.id, trigger_kind="vault_upload",
            trigger_payload={}, work_done_summary="recent",
            decision="surfaced_now", decision_reason="r",
            surfaced_via="in_app",
        )
        old = AgentInitiativeDecisionRow(
            id="d-old", tenant_id="test-tenant-456",
            matter_id=matter.id, trigger_kind="vault_upload",
            trigger_payload={}, work_done_summary="old",
            decision="surfaced_now", decision_reason="r",
            surfaced_via="in_app",
        )
        session.add(recent)
        session.add(old)
        await session.flush()
        # Manually backdate the old row.
        old.created_at = datetime.now(timezone.utc) - timedelta(days=10)
        await session.commit()

    # Default 7-day window — only recent item.
    response = await test_client.get(
        "/v1/users/me/proactive-messages",
        headers=auth_headers(),
    )
    body = response.json()
    summaries = {m["summary"] for m in body["messages"]}
    assert "recent" in summaries
    assert "old" not in summaries

    # 30-day window — both items.
    response = await test_client.get(
        "/v1/users/me/proactive-messages?days=30",
        headers=auth_headers(),
    )
    body = response.json()
    summaries = {m["summary"] for m in body["messages"]}
    assert "recent" in summaries
    assert "old" in summaries


@pytest.mark.asyncio
async def test_proactive_messages_endpoint_requires_auth(
    test_client,
) -> None:
    response = await test_client.get("/v1/users/me/proactive-messages")
    assert response.status_code in (401, 403)


# =============================================================================
# Daily-brief integration
# =============================================================================


async def _seed_user_and_personal_workspace(db_session) -> None:
    """Phase H workspace fix — the matter-async-items collector now
    filters by workspace membership, so tests need a user + their
    personal workspace seeded. Matches production reality (every user
    has their own personal workspace by default)."""
    from cyrenza.models import TenantRow, UserRow, WorkspaceRow
    db_session.add(TenantRow(
        id="t1", name="t", slug="t1",
        plan="enterprise",
        enabled_industries=["legal", "finance"],
    ))
    db_session.add(UserRow(
        id="u1", tenant_id="t1",
        email="u@cyrenza.com", username="u",
        password_hash="x", role="admin", status="active",
        email_verified=True,
    ))
    db_session.add(WorkspaceRow(
        id="ws-1", tenant_id="t1", name="ws", slug="ws",
        owner_id="u1", is_personal=True,
    ))


@pytest.mark.asyncio
async def test_brief_composer_picks_up_queued_for_brief_items(
    db_session,
) -> None:
    """Phase H Week 7 — the brief composer's new collector pulls
    ``decision='queued_for_brief'`` items from the audit log."""
    await _seed_user_and_personal_workspace(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera",
        name="Aurora — Cabrera FLSA", db=db_session,
        workspace_id="ws-1",
    )
    queued = AgentInitiativeDecisionRow(
        id="d-1", tenant_id="t1", matter_id=matter.id,
        trigger_kind="vault_upload", trigger_payload={},
        work_done_summary="Defense budget refreshed; reserve bridge updated.",
        decision="queued_for_brief",
        decision_reason="useful but not urgent",
        surfaced_via=None,
    )
    db_session.add(queued)
    await db_session.commit()

    from cyrenza.scheduler.brief_composer import _collect_matter_async_items
    items = await _collect_matter_async_items(
        db_session,
        tenant_id="t1",
        user_id="u1",
        window_start=datetime.now(timezone.utc) - timedelta(hours=24),
    )
    assert len(items) == 1
    assert items[0].kind == "matter_async_update"
    assert items[0].title == "Aurora — Cabrera FLSA"
    assert "Defense budget refreshed" in items[0].summary
    assert items[0].extra["matter_id"] == matter.id
    assert items[0].extra["trigger_kind"] == "vault_upload"


@pytest.mark.asyncio
async def test_brief_composer_skips_surfaced_now_items(db_session) -> None:
    """surfaced_now items already went to the user's inbox; they must
    NOT show up again in the daily brief."""
    await _seed_user_and_personal_workspace(db_session)
    matter = await resolve_matter(
        tenant_id="t1", entity_type="matter",
        entity_id="aurora-cabrera", db=db_session,
        workspace_id="ws-1",
    )
    db_session.add(AgentInitiativeDecisionRow(
        id="d-surfaced", tenant_id="t1", matter_id=matter.id,
        trigger_kind="vault_upload", trigger_payload={},
        work_done_summary="surfaced separately", decision="surfaced_now",
        decision_reason="r", surfaced_via="in_app",
    ))
    db_session.add(AgentInitiativeDecisionRow(
        id="d-silent", tenant_id="t1", matter_id=matter.id,
        trigger_kind="vault_upload", trigger_payload={},
        work_done_summary="silently updated", decision="silent_update",
        decision_reason="r", surfaced_via=None,
    ))
    await db_session.commit()

    from cyrenza.scheduler.brief_composer import _collect_matter_async_items
    items = await _collect_matter_async_items(
        db_session,
        tenant_id="t1",
        user_id="u1",
        window_start=datetime.now(timezone.utc) - timedelta(hours=24),
    )
    assert items == []
