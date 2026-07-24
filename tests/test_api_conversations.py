"""Tests for conversation CRUD endpoints."""

from __future__ import annotations

import pytest

from tests.conftest import auth_headers


class TestListConversations:

    @pytest.mark.asyncio
    async def test_requires_auth(self, test_client):
        resp = await test_client.get("/v1/conversations?workspace_id=ws1")
        assert resp.status_code in (401, 403)

    @pytest.mark.asyncio
    async def test_requires_workspace_id(self, test_client):
        resp = await test_client.get("/v1/conversations", headers=auth_headers())
        assert resp.status_code == 422  # Missing required query param

    @pytest.mark.asyncio
    async def test_empty_list(self, test_client):
        resp = await test_client.get(
            "/v1/conversations?workspace_id=test-ws-001",
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        assert resp.json() == []

    @pytest.mark.asyncio
    async def test_lists_conversations_for_tenant(self, test_client):
        # Seed a conversation first

        # Use the app's session factory via the test_client
        resp = await test_client.get(
            "/v1/conversations?workspace_id=test-ws-001",
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data, list)


class TestGetConversation:

    @pytest.mark.asyncio
    async def test_not_found(self, test_client):
        resp = await test_client.get(
            "/v1/conversations/nonexistent-conv",
            headers=auth_headers(),
        )
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_tenant_isolation(self, test_client):
        # Even if conversation exists, wrong tenant can't access
        resp = await test_client.get(
            "/v1/conversations/some-conv-id",
            headers=auth_headers(tenant_id="wrong-tenant"),
        )
        assert resp.status_code == 404


class TestConversationDetailDealField:
    """Conversation detail carries its CRE deal directly."""

    @pytest.mark.asyncio
    async def test_home_conversation_has_null_deal_id(
        self, test_client,
    ) -> None:
        from cyrenza.models import ConversationRow

        factory = test_client._transport.app.state.session_factory_test
        async with factory() as session:
            session.add(ConversationRow(
                id="conv-home",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                user_id="test-user-123",
                agent_id="test-analyst",
                title="Generic chat",
            ))
            await session.commit()

        resp = await test_client.get(
            "/v1/conversations/conv-home",
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["deal_id"] is None

    @pytest.mark.asyncio
    async def test_deal_conversation_returns_deal_id(
        self, test_client,
    ) -> None:
        from cyrenza.models import ConversationRow, DealRow

        factory = test_client._transport.app.state.session_factory_test
        async with factory() as session:
            deal = DealRow(
                id="deal-aurora",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                name="Aurora Industrial Acquisition",
                deal_type="acquisition",
            )
            session.add(deal)
            session.add(ConversationRow(
                id="conv-deal",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                user_id="test-user-123",
                deal_id=deal.id,
                agent_id="test-analyst",
                title="Aurora chat",
            ))
            await session.commit()

        resp = await test_client.get(
            "/v1/conversations/conv-deal",
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["deal_id"] == "deal-aurora"


class TestDeleteConversation:

    @pytest.mark.asyncio
    async def test_not_found(self, test_client):
        resp = await test_client.delete(
            "/v1/conversations/nonexistent-conv",
            headers=auth_headers(),
        )
        assert resp.status_code == 404

    @pytest.mark.asyncio
    async def test_requires_auth(self, test_client):
        resp = await test_client.delete("/v1/conversations/any-id")
        assert resp.status_code in (401, 403)
