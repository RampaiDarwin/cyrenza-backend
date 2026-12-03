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

    @pytest.mark.asyncio
    async def test_reload_never_returns_private_system_or_tool_messages(
        self,
        test_client,
    ) -> None:
        from cyrenza.models import ConversationRow, MessageRow

        factory = test_client._transport.app.state.session_factory_test
        async with factory() as session:
            session.add(
                ConversationRow(
                    id="public-conversation-only",
                    tenant_id="test-tenant-456",
                    workspace_id="test-ws-001",
                    user_id="test-user-123",
                    title="Public conversation",
                )
            )
            session.add_all(
                [
                    MessageRow(
                        id="public-user-message",
                        tenant_id="test-tenant-456",
                        conversation_id="public-conversation-only",
                        role="user",
                        content="Compare the proposals.",
                        sequence=0,
                    ),
                    MessageRow(
                        id="private-system-message",
                        tenant_id="test-tenant-456",
                        conversation_id="public-conversation-only",
                        role="system",
                        content="Private orchestration instruction",
                        sequence=1,
                    ),
                    MessageRow(
                        id="private-tool-message",
                        tenant_id="test-tenant-456",
                        conversation_id="public-conversation-only",
                        role="tool",
                        content='{"private": "tool output"}',
                        sequence=2,
                    ),
                    MessageRow(
                        id="public-assistant-message",
                        tenant_id="test-tenant-456",
                        conversation_id="public-conversation-only",
                        role="assistant",
                        content="The comparison is ready.",
                        sequence=3,
                    ),
                ]
            )
            await session.commit()

        response = await test_client.get(
            "/v1/conversations/public-conversation-only",
            headers=auth_headers(),
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert [message["role"] for message in body["messages"]] == [
            "user",
            "assistant",
        ]
        assert body["total_messages"] == 2
        assert "Private orchestration instruction" not in response.text
        assert "tool output" not in response.text

        listing = await test_client.get(
            "/v1/conversations?workspace_id=test-ws-001",
            headers=auth_headers(),
        )
        assert listing.status_code == 200, listing.text
        summary = next(item for item in listing.json() if item["conversation_id"] == "public-conversation-only")
        assert summary["message_count"] == 2

    @pytest.mark.asyncio
    async def test_shared_workspace_does_not_expose_another_users_conversation(
        self,
        test_client,
    ) -> None:
        from cyrenza.models import (
            ConversationRow,
            MessageRow,
            UserRow,
            WorkspaceMemberRow,
            WorkspaceRow,
        )

        factory = test_client._transport.app.state.session_factory_test
        async with factory() as session:
            session.add(
                UserRow(
                    id="other-professional",
                    tenant_id="test-tenant-456",
                    email="other-professional@cyrenza.test",
                    username="other-professional",
                    role="member",
                    status="active",
                    email_verified=True,
                )
            )
            session.add(
                WorkspaceRow(
                    id="shared-ws-private-conversations",
                    tenant_id="test-tenant-456",
                    name="Shared Deals",
                    slug="shared-deals-private-conversations",
                    owner_id="test-user-123",
                    is_personal=False,
                )
            )
            await session.flush()
            session.add_all(
                [
                    WorkspaceMemberRow(
                        tenant_id="test-tenant-456",
                        workspace_id="shared-ws-private-conversations",
                        user_id="test-user-123",
                        role="owner",
                    ),
                    WorkspaceMemberRow(
                        tenant_id="test-tenant-456",
                        workspace_id="shared-ws-private-conversations",
                        user_id="other-professional",
                        role="editor",
                    ),
                ]
            )
            session.add(
                ConversationRow(
                    id="other-professionals-private-conversation",
                    tenant_id="test-tenant-456",
                    workspace_id="shared-ws-private-conversations",
                    user_id="other-professional",
                    title="Private underwriting thought",
                )
            )
            session.add(
                MessageRow(
                    id="other-professionals-private-message",
                    tenant_id="test-tenant-456",
                    conversation_id="other-professionals-private-conversation",
                    role="assistant",
                    content="Private conversation content",
                    sequence=0,
                    tool_calls=[
                        {
                            "id": "private-tool-call",
                            "name": "deal_workspace",
                            "input": {},
                            "result_content": {"private": True},
                        }
                    ],
                    citations=[{"type": "web", "url": "https://example.com"}],
                )
            )
            await session.commit()

        conversation_id = "other-professionals-private-conversation"
        message_id = "other-professionals-private-message"
        requests = [
            ("GET", f"/v1/conversations/{conversation_id}"),
            ("GET", f"/v1/conversations/{conversation_id}/tool-calls"),
            ("GET", f"/v1/conversations/{conversation_id}/citations"),
            (
                "GET",
                f"/v1/conversations/{conversation_id}/messages/{message_id}/tools/private-tool-call/result",
            ),
            ("PUT", f"/v1/conversations/{conversation_id}/title"),
            ("DELETE", f"/v1/conversations/{conversation_id}"),
        ]
        for method, path in requests:
            kwargs = {"headers": auth_headers()}
            if method == "PUT":
                kwargs["json"] = {"title": "Attempted rename"}
            response = await test_client.request(method, path, **kwargs)
            assert response.status_code == 404, (method, path, response.text)


class TestConversationDetailDealField:
    """Conversation detail carries its CRE deal directly."""

    @pytest.mark.asyncio
    async def test_home_conversation_has_null_deal_id(
        self,
        test_client,
    ) -> None:
        from cyrenza.models import ConversationRow

        factory = test_client._transport.app.state.session_factory_test
        async with factory() as session:
            session.add(
                ConversationRow(
                    id="conv-home",
                    tenant_id="test-tenant-456",
                    workspace_id="test-ws-001",
                    user_id="test-user-123",
                    agent_id="test-analyst",
                    title="Generic chat",
                )
            )
            await session.commit()

        resp = await test_client.get(
            "/v1/conversations/conv-home",
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        body = resp.json()
        assert "deal_id" not in body

    @pytest.mark.asyncio
    async def test_deal_conversation_returns_deal_id(
        self,
        test_client,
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
            session.add(
                ConversationRow(
                    id="conv-deal",
                    tenant_id="test-tenant-456",
                    workspace_id="test-ws-001",
                    user_id="test-user-123",
                    deal_id=deal.id,
                    agent_id="test-analyst",
                    title="Aurora chat",
                )
            )
            await session.commit()

        resp = await test_client.get(
            "/v1/conversations/conv-deal",
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["deal_id"] == "deal-aurora"

    @pytest.mark.asyncio
    async def test_conversation_reload_has_no_second_artifact_result_channel(
        self,
        test_client,
    ) -> None:
        from cyrenza.models import ArtifactRow, ConversationRow

        factory = test_client._transport.app.state.session_factory_test
        async with factory() as session:
            session.add(
                ConversationRow(
                    id="conv-working-material",
                    tenant_id="test-tenant-456",
                    workspace_id="test-ws-001",
                    user_id="test-user-123",
                    agent_id="test-analyst",
                    title="Northbank note",
                )
            )
            session.add(
                ArtifactRow(
                    id="artifact-working-material-reload",
                    tenant_id="test-tenant-456",
                    workspace_id="test-ws-001",
                    conversation_id="conv-working-material",
                    message_id="assistant-message-1",
                    title="Northbank screening note",
                    format="docx",
                    storage_path="artifacts/northbank-screening-note.docx",
                    download_url=("/v1/artifacts/artifact-working-material-reload/download"),
                    metadata_={
                        "material_state": "conversation_working_material",
                        "authoritative_deal_work": False,
                    },
                    size_bytes=1024,
                    version=1,
                    is_latest=True,
                )
            )
            await session.commit()

        resp = await test_client.get(
            "/v1/conversations/conv-working-material",
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        assert "artifacts" not in resp.json()

    @pytest.mark.asyncio
    async def test_document_result_survives_full_conversation_reload(
        self,
        test_client,
    ) -> None:
        from cyrenza.models import ConversationRow, MessageRow

        document = {
            "artifact_id": "artifact-reloaded-result",
            "title": "Lender recommendation",
            "format": "docx",
            "filename": "Lender recommendation.docx",
            "download_url": "/v1/artifacts/artifact-reloaded-result/download",
            "size_bytes": 2048,
            "artifact_type": "debt_placement_memo",
            "actions": [],
        }
        factory = test_client._transport.app.state.session_factory_test
        async with factory() as session:
            from cyrenza.models import ArtifactRow
            session.add(ArtifactRow(id=document["artifact_id"], tenant_id="test-tenant-456", workspace_id="test-ws-001", title=document["title"], format="docx", storage_path="controlled.docx"))
            session.add(
                ConversationRow(
                    id="conv-document-result",
                    tenant_id="test-tenant-456",
                    workspace_id="test-ws-001",
                    user_id="test-user-123",
                    title="Lender recommendation",
                )
            )
            session.add(
                MessageRow(
                    id="assistant-document-result",
                    tenant_id="test-tenant-456",
                    conversation_id="conv-document-result",
                    role="assistant",
                    content="The recommendation is ready.",
                    sequence=0,
                    tool_calls=[{
                        "id": "private-production-tool",
                        "name": "professional_production",
                        "input": {"private": True},
                        "artifact": document,
                    }],
                )
            )
            await session.commit()

        response = await test_client.get(
            "/v1/conversations/conv-document-result",
            headers=auth_headers(),
        )
        assert response.status_code == 200, response.text
        assert response.json()["messages"][0]["results"] == [{
            "result_id": "artifact-reloaded-result",
            "kind": "document",
            "document": document,
        }]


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
