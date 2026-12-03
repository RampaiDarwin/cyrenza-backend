"""Owned, retained conversation navigation controls on isolated fixtures."""

from datetime import UTC, datetime, timedelta

import pytest

from cyrenza.models import ConversationRow
from tests.conftest import auth_headers


async def seed(client):
    factory = client._transport.app.state.session_factory_test
    now = datetime.now(UTC)
    async with factory() as session:
        session.add_all([
            ConversationRow(id="controls-old", tenant_id="test-tenant-456", workspace_id="test-ws-001", user_id="test-user-123",
                            title="Controlled older conversation", metadata_={"retained_marker": "keep"}, created_at=now - timedelta(days=2), updated_at=now - timedelta(days=2)),
            ConversationRow(id="controls-new", tenant_id="test-tenant-456", workspace_id="test-ws-001", user_id="test-user-123",
                            title="Controlled newer conversation", created_at=now, updated_at=now),
        ])
        await session.commit()
    return factory


@pytest.mark.asyncio
async def test_pin_persists_projects_only_its_flag_and_orders_before_newer_work(test_client):
    factory = await seed(test_client)
    async with factory() as session:
        before = (await session.get(ConversationRow, "controls-old")).updated_at
    response = await test_client.put("/v1/conversations/controls-old/pin", headers=auth_headers(), json={"is_pinned": True})
    assert response.status_code == 200, response.text
    assert response.json() == {"conversation_id": "controls-old", "is_pinned": True}
    listing = await test_client.get("/v1/conversations?workspace_id=test-ws-001", headers=auth_headers())
    assert listing.json()[0]["conversation_id"] == "controls-old"
    assert listing.json()[0]["is_pinned"] is True
    detail = await test_client.get("/v1/conversations/controls-old", headers=auth_headers())
    assert detail.json()["is_pinned"] is True
    assert "retained_marker" not in detail.text
    async with factory() as session:
        stored = await session.get(ConversationRow, "controls-old")
        assert stored.metadata_ == {"retained_marker": "keep", "is_pinned": True}
        assert stored.updated_at == before
    response = await test_client.put("/v1/conversations/controls-old/pin", headers=auth_headers(), json={"is_pinned": False})
    assert response.status_code == 200
    listing = await test_client.get("/v1/conversations?workspace_id=test-ws-001", headers=auth_headers())
    assert listing.json()[0]["conversation_id"] == "controls-new"


@pytest.mark.asyncio
async def test_archive_retains_work_and_restore_returns_it_to_history(test_client):
    factory = await seed(test_client)
    archived = await test_client.delete("/v1/conversations/controls-old", headers=auth_headers())
    assert archived.status_code == 204
    async with factory() as session:
        stored = await session.get(ConversationRow, "controls-old")
        assert stored is not None and stored.status == "archived"
    listing = await test_client.get("/v1/conversations?workspace_id=test-ws-001", headers=auth_headers())
    assert not any(row["conversation_id"] == "controls-old" for row in listing.json())
    history = await test_client.get("/v1/conversations?workspace_id=test-ws-001&include_archived=true", headers=auth_headers())
    archived_row = next(row for row in history.json() if row["conversation_id"] == "controls-old")
    assert archived_row["is_archived"] is True
    restored = await test_client.post("/v1/conversations/controls-old/restore", headers=auth_headers())
    assert restored.status_code == 204
    listing = await test_client.get("/v1/conversations?workspace_id=test-ws-001", headers=auth_headers())
    assert any(row["conversation_id"] == "controls-old" for row in listing.json())


@pytest.mark.asyncio
@pytest.mark.parametrize("action,method,body", [("pin", "put", {"is_pinned": True}), ("restore", "post", {})])
async def test_another_person_cannot_change_conversation_navigation(test_client, action, method, body):
    await seed(test_client)
    response = await getattr(test_client, method)(f"/v1/conversations/controls-old/{action}", headers=auth_headers(user_id="another-person"), json=body)
    assert response.status_code in (401, 403, 404)


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [{}, {"is_pinned": "true"}, {"is_pinned": True, "user_id": "another-person"}])
async def test_pin_requires_an_explicit_boolean_and_no_identity_overrides(test_client, body):
    response = await test_client.put("/v1/conversations/controls-old/pin", headers=auth_headers(), json=body)
    assert response.status_code == 422
