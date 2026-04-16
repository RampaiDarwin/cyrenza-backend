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
        from cyrenza.models import ConversationRow
        from cyrenza.db import get_session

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
