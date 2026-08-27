"""Tests for POST /v1/chat/completions endpoint."""

from __future__ import annotations

from datetime import date
from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.models import (
    ConversationRow,
    DealProfessionalWorkComponentRow,
    DealProfessionalWorkRow,
    DealRow,
    DealValuationRunRow,
    MessageRow,
    PropertyRow,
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
        tool_call = response.json()["messages"][0]["tool_calls"][0]
        assert tool_call == {
            "tool_use_id": "safe-reload-tool",
            "tool_name": "deal_workspace",
            "display_label": "Finding Deals",
            "preview_text": None,
            "is_error": False,
            "execution_time_ms": 12.3,
            "full_size_bytes": 900,
            "presentation": {
                "presentation_id": None,
                "kind": "collection",
                "title": "Deals",
                "summary": None,
                "columns": [{
                    "key": "deal",
                    "label": "Deal",
                    "align": None,
                }],
                "rows": [{
                    "id": None,
                    "href": None,
                    "reference": None,
                    "values": {"deal": "Northbank"},
                }],
                "empty_message": None,
            },
        }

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
        mock_redis = AsyncMock()
        mock_redis.get = AsyncMock(return_value=None)
        mock_redis.incr = AsyncMock(return_value=1)
        mock_redis.expire = AsyncMock(return_value=True)

        with patch("cyrenza.routers.chat.get_redis", return_value=mock_redis), \
             patch("cyrenza.db.get_redis", return_value=mock_redis):
            resp = await test_client.post(
                "/v1/chat/completions",
                headers=auth_headers(),
                json={
                    "message": "What is the debt-to-equity ratio?",
                    "stream": False,
                    "workspace_id": "test-ws-001",
                },
            )
            # Reaches pipeline (may fail internally without real LLM)
            assert resp.status_code != 401
            assert resp.status_code != 422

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
    async def test_concierge_selects_internal_skill_autonomously(self, test_client):
        captured = {}
        mock_redis = AsyncMock()

        async def _run_pipeline_sync(**kwargs):
            captured["request"] = kwargs["request"]
            return {"ok": True}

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
                    "agent_id": "cyrenza",
                },
            )
        assert resp.status_code == 200, resp.text
        assert captured["request"].agent_id is None

    @pytest.mark.asyncio
    async def test_professional_context_persists_and_can_be_widened(self, test_client):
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
            work = DealProfessionalWorkRow(
                id="chat-context-work",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                deal_id=deal.id,
                assignment_type="lease_review",
                subject_type="deal",
                title="Current-Effective Lease Review",
                purpose="Establish controlling lease terms.",
                status="in_progress",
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
            session.add_all([property_row, deal, work, conversation])
            await session.commit()

        captured = []

        async def _run_pipeline_sync(**kwargs):
            captured.append(kwargs["request"])
            return {"ok": True}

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
                    "professional_context": {
                        "professional_work_id": "chat-context-work",
                        "surface": "tabular",
                    },
                },
            )
            inherited = await test_client.post(
                "/v1/chat/completions",
                headers=auth_headers(),
                json={**base_body, "message": "What still needs attention?"},
            )
            widened = await test_client.post(
                "/v1/chat/completions",
                headers=auth_headers(),
                json={**base_body, "professional_context": None},
            )

        assert narrowed.status_code == 200, narrowed.text
        assert inherited.status_code == 200, inherited.text
        assert widened.status_code == 200, widened.text
        assert (
            captured[0].professional_context.professional_work_id
            == "chat-context-work"
        )
        assert (
            captured[1].professional_context.professional_work_id
            == "chat-context-work"
        )
        assert captured[2].professional_context is None

        async with factory() as session:
            stored = await session.get(ConversationRow, "chat-context-conversation")
            assert "active_professional_context" not in (stored.metadata_ or {})

    @pytest.mark.asyncio
    async def test_valuation_component_is_valid_analysis_context(self, test_client):
        factory = test_client._transport.app.state.session_factory_test
        async with factory() as session:
            property_row = PropertyRow(
                id="chat-valuation-property",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                name="Valuation Context Property",
                asset_class="office",
            )
            deal = DealRow(
                id="chat-valuation-deal",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                property_id=property_row.id,
                name="Valuation Context Deal",
                deal_type="acquisition",
                stage="underwriting",
                currency="USD",
            )
            work = DealProfessionalWorkRow(
                id="chat-valuation-work",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                deal_id=deal.id,
                assignment_type="valuation_analysis",
                subject_type="deal",
                title="Governed valuation",
                purpose="Establish an evidence-backed indicated value.",
                status="in_progress",
                created_by_user_id="test-user-123",
            )
            run = DealValuationRunRow(
                id="chat-valuation-run",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                deal_id=deal.id,
                professional_work_id=work.id,
                valuation_date=date(2026, 8, 24),
                currency="USD",
                methods=["direct_capitalization"],
                source_snapshot={"field_ids": ["noi"]},
                assumptions={"cap_rate": "0.075"},
                method_results=[{"indicated_value": "100000000"}],
                conclusion={"reconciled_value": "100000000"},
                input_hash="f" * 64,
                created_by_user_id="test-user-123",
            )
            component = DealProfessionalWorkComponentRow(
                id="chat-valuation-component",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                deal_id=deal.id,
                professional_work_id=work.id,
                component_type="valuation_run",
                valuation_run_id=run.id,
                created_by_user_id="test-user-123",
            )
            session.add_all([property_row, deal, work, run, component])
            await session.commit()

        captured = {}

        async def _run_pipeline_sync(**kwargs):
            captured["request"] = kwargs["request"]
            return {"ok": True}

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
                    "message": "Continue the valuation review.",
                    "stream": False,
                    "workspace_id": "test-ws-001",
                    "deal_id": deal.id,
                    "professional_context": {
                        "professional_work_id": work.id,
                        "surface": "analysis",
                        "component_id": run.id,
                    },
                },
            )

        assert response.status_code == 200, response.text
        assert captured["request"].professional_context.component_id == run.id

    @pytest.mark.asyncio
    async def test_direct_internal_skill_selection_is_rejected(self, test_client):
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
        assert resp.status_code == 403
        assert "skills are internal" in resp.json()["detail"]
