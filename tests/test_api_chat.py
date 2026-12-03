"""Tests for POST /v1/chat/completions endpoint."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.models import (
    ConversationRow,
    DealRow,
    MessageRow,
    ProfessionalWorkRow,
    PropertyRow,
    TabularTableRow,
    UserActionRequestRow,
)
from tests.conftest import auth_headers


class TestChatCompletions:

    @pytest.mark.asyncio
    async def test_conversation_reload_returns_pending_user_action(self, test_client):
        factory = test_client._transport.app.state.session_factory_test
        async with factory() as session:
            conversation = ConversationRow(
                id="pending-action-conversation",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                user_id="test-user-123",
                title="Evidence request",
            )
            action = UserActionRequestRow(
                id="pending-action-request",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                conversation_id=conversation.id,
                message_id="pending-action-message",
                action_kind="upload",
                reason="missing_evidence",
                prompt_text="Attach the current rent roll.",
                options=[{"id": "evidence_attached", "label": "Evidence attached"}],
                allow_freeform=True,
                request_payload={
                    "required_document_kinds": ["rent_roll"],
                    "accepted_extensions": ["xlsx", "csv"],
                    "multiple": False,
                },
                target={"object_type": "deal", "object_id": "deal-1"},
                status="pending",
                requested_by_user_id="test-user-123",
            )
            session.add_all([conversation, action])
            await session.commit()

        response = await test_client.get(
            "/v1/conversations/pending-action-conversation",
            headers=auth_headers(),
        )
        assert response.status_code == 200, response.text
        pending = response.json()["pending_user_action"]
        assert pending["choice_id"] == "pending-action-request"
        assert pending["action_kind"] == "upload"
        assert pending["required_document_kinds"] == ["rent_roll"]
        assert pending["accepted_extensions"] == ["xlsx", "csv"]
        assert pending["multiple"] is False

    @pytest.mark.asyncio
    async def test_conversation_reload_projects_private_tool_state(self, test_client):
        factory = test_client._transport.app.state.session_factory_test
        async with factory() as session:
            conversation = ConversationRow(
                id="safe-reload-conversation",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                user_id="test-user-123",
                title="Safe reload",
                message_count=1,
            )
            message = MessageRow(
                id="safe-reload-message",
                tenant_id="test-tenant-456",
                conversation_id=conversation.id,
                role="assistant",
                content="I found one Deal.",
                sequence=1,
                tool_calls=[{
                    "id": "safe-reload-tool",
                    "name": "deal_workspace",
                    "input": {"query": "private model input"},
                    "result_content": '{"internal": "private"}',
                    "result_is_error": False,
                    "result_full_size_bytes": 900,
                    "execution_time_ms": 12.34,
                    "display_label": "Finding Deals",
                    "presentation": {
                        "kind": "collection",
                        "title": "Deals",
                        "columns": [{"key": "deal", "label": "Deal"}],
                        "rows": [{
                            "href": "https://unsafe.example/deal",
                            "values": {
                                "deal": "Northbank",
                                "private": {"raw": True},
                            },
                        }],
                    },
                }],
            )
            session.add_all([conversation, message])
            await session.commit()

        response = await test_client.get(
            "/v1/conversations/safe-reload-conversation",
            headers=auth_headers(),
        )
        assert response.status_code == 200, response.text
        restored_message = response.json()["messages"][0]
        assert "tool_calls" not in restored_message
        assert "thinking_content" not in restored_message
        assert "thinking_tokens" not in restored_message
        assert "agent_id" not in restored_message
        assert "model" not in restored_message
        assert "context_manifest" not in restored_message
        assert "metadata" not in restored_message
        from cyrenza.pipeline.presentation import public_assistant_result_id
        assert restored_message["results"] == [{
            "result_id": public_assistant_result_id(
                {"id": "safe-reload-tool"},
                {"kind": "collection", "title": "Deals"},
            ),
            "kind": "presentation",
            "presentation": {
                "kind": "collection",
                "title": "Deals",
                "columns": [{
                    "key": "deal",
                    "label": "Deal",
                }],
                "rows": [{
                    "values": {"deal": "Northbank"},
                }],
            },
        }]
        serialized = response.text
        assert "private model input" not in serialized
        assert '"internal":"private"' not in serialized
        assert "deal_workspace" not in serialized
        assert "Finding Deals" not in serialized
        assert "execution_time_ms" not in serialized

    @pytest.mark.asyncio
    async def test_requires_auth(self, test_client):
        resp = await test_client.post(
            "/v1/chat/completions",
            json={"message": "hello", "stream": False},
        )
        assert resp.status_code in (401, 403)

    @pytest.mark.asyncio
    async def test_requires_message(self, test_client):
        resp = await test_client.post(
            "/v1/chat/completions",
            headers=auth_headers(),
            json={"stream": False},
        )
        assert resp.status_code == 422  # Missing required field

    @pytest.mark.asyncio
    async def test_valid_request_accepted(self, test_client):
        """Valid chat request with auth and workspace reaches the pipeline."""
        captured = {}
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=None)
        mock_redis.incr = AsyncMock(return_value=1)
        mock_redis.expire = AsyncMock(return_value=True)

        async def _run_pipeline_sync(**kwargs):
            captured["request"] = kwargs["request"]
            return {
                "conversation_id": "test-conversation",
                "message_id": "test-message",
                "content": "Debt-to-equity compares debt with invested equity.",
            }

        with patch(
            "cyrenza.pipeline.stream.run_pipeline_sync",
            side_effect=_run_pipeline_sync,
        ), patch(
            "cyrenza.routers.chat.get_redis", return_value=mock_redis,
        ), patch(
            "cyrenza.db.get_redis", return_value=mock_redis,
        ):
            resp = await test_client.post(
                "/v1/chat/completions",
                headers=auth_headers(),
                json={
                    "message": "What is the debt-to-equity ratio?",
                    "stream": False,
                    "workspace_id": "test-ws-001",
                },
            )
            assert resp.status_code == 200, resp.text
            assert captured["request"].workspace_id == "test-ws-001"

    @pytest.mark.asyncio
    async def test_workspace_access_validated(self, test_client):
        """Request with invalid workspace_id is rejected."""
        resp = await test_client.post(
            "/v1/chat/completions",
            headers=auth_headers(),
            json={
                "message": "hello",
                "stream": False,
                "workspace_id": "nonexistent-workspace",
            },
        )
        assert resp.status_code in (404, 403)

    @pytest.mark.asyncio
    async def test_assistant_receives_instruction_without_agent_selection(self, test_client):
        captured = {}
        mock_redis = AsyncMock()

        async def _run_pipeline_sync(**kwargs):
            captured["request"] = kwargs["request"]
            return {
                "conversation_id": "test-conversation",
                "message_id": "test-message",
                "content": "Underwriting is ready.",
            }

        with (
            patch(
                "cyrenza.pipeline.stream.run_pipeline_sync",
                side_effect=_run_pipeline_sync,
            ),
            patch("cyrenza.routers.chat.get_redis", return_value=mock_redis),
        ):
            resp = await test_client.post(
                "/v1/chat/completions",
                headers=auth_headers(),
                json={
                    "message": "Underwrite this acquisition.",
                    "stream": False,
                    "workspace_id": "test-ws-001",
                },
            )
        assert resp.status_code == 200, resp.text
        assert not hasattr(captured["request"], "agent_id")

    @pytest.mark.asyncio
    async def test_tabular_context_persists_and_can_be_cleared(self, test_client):
        factory = test_client._transport.app.state.session_factory_test
        async with factory() as session:
            property_row = PropertyRow(
                id="chat-context-property",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                name="Chat Context Property",
                asset_class="industrial",
            )
            deal = DealRow(
                id="chat-context-deal",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                property_id=property_row.id,
                name="Chat Context Deal",
                deal_type="acquisition",
                stage="due_diligence",
            )
            authority_work = ProfessionalWorkRow(
                id="chat-context-authority-work",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                deal_context_id=deal.id,
                assignment_type="lease_review",
                title="Current-Effective Lease Review",
                purpose="Establish controlling lease terms.",
                status="in_progress",
                responsibility_manifest={
                    "cyrenza_produces": ["source-connected lease review"],
                    "client_provides": ["complete lease evidence"],
                    "client_retains": ["professional judgment and authority"],
                },
                created_by_user_id="test-user-123",
            )
            table = TabularTableRow(
                id="chat-context-table",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                deal_id=deal.id,
                professional_work_id=authority_work.id,
                title="Current-Effective Lease Review",
                table_kind="flexible",
                row_subject_type="lease",
                status="draft",
                owner_user_id="test-user-123",
                created_by_user_id="test-user-123",
            )
            conversation = ConversationRow(
                id="chat-context-conversation",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                user_id="test-user-123",
                deal_id=deal.id,
                title="Lease review",
            )
            session.add_all([
                property_row,
                deal,
                authority_work,
                table,
                conversation,
            ])
            await session.commit()

        captured = []

        async def _run_pipeline_sync(**kwargs):
            captured.append(kwargs["request"])
            return {
                "conversation_id": "chat-context-conversation",
                "message_id": "test-message",
                "content": "Lease review is ready.",
            }

        base_body = {
            "message": "Review the current-effective lease terms.",
            "stream": False,
            "workspace_id": "test-ws-001",
            "conversation_id": "chat-context-conversation",
        }
        with patch(
            "cyrenza.pipeline.stream.run_pipeline_sync",
            side_effect=_run_pipeline_sync,
        ), patch(
            "cyrenza.routers.chat.get_redis",
            return_value=AsyncMock(),
        ):
            narrowed = await test_client.post(
                "/v1/chat/completions",
                headers=auth_headers(),
                json={
                    **base_body,
                    "deal_id": "chat-context-deal",
                    "tabular_context": {
                        "tabular_id": "chat-context-table",
                    },
                },
            )
            focused_history = await test_client.get(
                "/v1/conversations/chat-context-conversation", headers=auth_headers(),
            )
            inherited = await test_client.post(
                "/v1/chat/completions",
                headers=auth_headers(),
                json={**base_body, "message": "What still needs attention?"},
            )
            widened = await test_client.post(
                "/v1/chat/completions",
                headers=auth_headers(),
                json={**base_body, "tabular_context": None},
            )

        assert narrowed.status_code == 200, narrowed.text
        assert inherited.status_code == 200, inherited.text
        assert widened.status_code == 200, widened.text
        assert captured[0].tabular_context.tabular_id == "chat-context-table"
        assert captured[0]._execution_context.professional_work_id == (
            "chat-context-authority-work"
        )
        assert captured[1].tabular_context.tabular_id == "chat-context-table"
        assert captured[1]._execution_context.professional_work_id == (
            "chat-context-authority-work"
        )
        assert captured[2].tabular_context is None
        assert captured[2]._execution_context is None
        assert focused_history.status_code == 200, focused_history.text
        assert focused_history.json()["tabular_id"] == "chat-context-table"
        cleared_history = await test_client.get(
            "/v1/conversations/chat-context-conversation", headers=auth_headers(),
        )
        assert "tabular_id" not in cleared_history.json()

        async with factory() as session:
            stored = await session.get(ConversationRow, "chat-context-conversation")
            assert "active_tabular_context" not in (stored.metadata_ or {})

    @pytest.mark.asyncio
    async def test_independent_tabular_is_valid_context_without_a_deal(self, test_client):
        factory = test_client._transport.app.state.session_factory_test
        async with factory() as session:
            work = ProfessionalWorkRow(
                id="chat-independent-work",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                deal_context_id=None,
                assignment_type="lease_review",
                title="Lease evidence review",
                purpose="Establish current lease terms from the supplied evidence.",
                status="in_progress",
                expected_outputs=["source-connected lease schedule"],
                responsibility_manifest={
                    "cyrenza_produces": ["reviewable work"],
                    "client_provides": ["evidence"],
                    "client_retains": ["final authority"],
                },
                created_by_user_id="test-user-123",
            )
            table = TabularTableRow(
                id="chat-independent-table",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                deal_id=None,
                professional_work_id=work.id,
                title="Lease evidence review",
                table_kind="flexible",
                row_subject_type="document",
                status="draft",
                owner_user_id="test-user-123",
                created_by_user_id="test-user-123",
            )
            session.add_all([work, table])
            await session.commit()

        captured = {}

        async def _run_pipeline_sync(**kwargs):
            captured["request"] = kwargs["request"]
            return {
                "conversation_id": "test-conversation",
                "message_id": "test-message",
                "content": "Lease work is ready.",
            }

        with patch(
            "cyrenza.pipeline.stream.run_pipeline_sync",
            side_effect=_run_pipeline_sync,
        ), patch(
            "cyrenza.routers.chat.get_redis",
            return_value=AsyncMock(),
        ):
            response = await test_client.post(
                "/v1/chat/completions",
                headers=auth_headers(),
                json={
                    "message": "Continue establishing the lease terms.",
                    "stream": False,
                    "workspace_id": "test-ws-001",
                    "tabular_context": {
                        "tabular_id": "chat-independent-table",
                    },
                },
            )

        assert response.status_code == 200, response.text
        assert captured["request"].deal_id is None
        assert captured["request"].tabular_context.tabular_id == (
            "chat-independent-table"
        )
        assert captured["request"]._execution_context.professional_work_id == (
            "chat-independent-work"
        )

    @pytest.mark.asyncio
    async def test_internal_production_context_is_not_public_api(self, test_client):
        response = await test_client.post(
            "/v1/chat/completions",
            headers=auth_headers(),
            json={
                "message": "Continue the valuation review.",
                "stream": False,
                "workspace_id": "test-ws-001",
                "professional_context": {
                    "professional_work_id": "internal-work",
                    "surface": "assistant",
                    "component_id": "internal-component",
                },
            },
        )

        assert response.status_code == 422
        assert response.json()["detail"][0]["loc"] == [
            "body",
            "professional_context",
        ]
    @pytest.mark.asyncio
    async def test_direct_agent_selection_is_rejected(self, test_client):
        resp = await test_client.post(
            "/v1/chat/completions",
            headers=auth_headers(),
            json={
                "message": "Underwrite this acquisition.",
                "stream": False,
                "workspace_id": "test-ws-001",
                "agent_id": "cre-underwriting",
            },
        )
        assert resp.status_code == 422
        assert resp.json()["detail"][0]["loc"] == ["body", "agent_id"]
