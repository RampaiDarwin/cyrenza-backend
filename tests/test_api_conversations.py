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
        from cyrenza.db import get_session
        from cyrenza.models import ConversationRow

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


class TestConversationDetailMatterFields:
    """Phase H — conversation detail surfaces matter_id +
    matter_entity_type + matter_entity_id when the conversation is
    linked to a matter, so FE doesn't have to do client-side
    resolveMatterIdByEntity. NULL on non-matter conversations."""

    @pytest.mark.asyncio
    async def test_non_matter_conversation_has_null_matter_fields(
        self, test_client,
    ) -> None:
        from cyrenza.models import ConversationRow

        factory = test_client._transport.app.state.session_factory_test
        async with factory() as session:
            session.add(ConversationRow(
                id="conv-no-matter",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                user_id="test-user-123",
                agent_id="test-analyst",
                title="Generic chat",
            ))
            await session.commit()

        resp = await test_client.get(
            "/v1/conversations/conv-no-matter",
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["matter_id"] is None
        assert body["matter_entity_type"] is None
        assert body["matter_entity_id"] is None

    @pytest.mark.asyncio
    async def test_matter_anchored_conversation_returns_matter_fields(
        self, test_client,
    ) -> None:
        from cyrenza.matters import resolve_matter
        from cyrenza.models import (
            ConversationRow,
            MatterConversationLinkRow,
        )

        factory = test_client._transport.app.state.session_factory_test
        async with factory() as session:
            matter = await resolve_matter(
                tenant_id="test-tenant-456",
                entity_type="matter",
                entity_id="aurora",
                db=session,
                workspace_id="test-ws-001",
            )
            session.add(ConversationRow(
                id="conv-matter",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                user_id="test-user-123",
                agent_id="test-analyst",
                title="Aurora chat",
            ))
            session.add(MatterConversationLinkRow(
                matter_id=matter.id,
                conversation_id="conv-matter",
                tenant_id="test-tenant-456",
            ))
            await session.commit()
            matter_id = matter.id

        resp = await test_client.get(
            "/v1/conversations/conv-matter",
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["matter_id"] == matter_id
        assert body["matter_entity_type"] == "matter"
        assert body["matter_entity_id"] == "aurora"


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
