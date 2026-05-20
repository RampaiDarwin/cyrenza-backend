"""
Trust surface GET endpoints — tool calls and citations.

These endpoints expose data the pipeline already persists so the frontend
can render a clickable audit trail. Slice 3 backend foundation.
"""
from __future__ import annotations

import pytest

from tests.conftest import auth_headers


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _seed_conversation(test_client, *, conversation_id="conv-trust-001"):
    """Seed a basic conversation for trust surface tests."""
    from cyrenza.models import ConversationRow, MessageRow
    from cyrenza import db as _db_module

    async for session in _db_module.get_session():
        conv = ConversationRow(
            id=conversation_id,
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            user_id="test-user-123",
            agent_id="test-analyst",
            title="Trust surface test",
            message_count=2,
        )
        session.add(conv)

        session.add(MessageRow(
            id=f"{conversation_id}-msg-user",
            conversation_id=conversation_id,
            tenant_id="test-tenant-456",
            role="user",
            content="Analyze this NDA",
            sequence=0,
        ))
        session.add(MessageRow(
            id=f"{conversation_id}-msg-asst",
            conversation_id=conversation_id,
            tenant_id="test-tenant-456",
            role="assistant",
            content="## NDA Analysis\n\nThe termination clause...",
            agent_id="test-analyst",
            sequence=1,
            tool_calls=[
                {
                    "id": "tool_use_001",
                    "name": "vault_search",
                    "input": {"query": "NDA clauses"},
                    "result_content": "Found 3 relevant clauses in the vault...",
                    "result_is_error": False,
                    "result_full_size_bytes": 50,
                    "result_truncated": False,
                    "execution_time_ms": 125.3,
                },
                {
                    "id": "tool_use_002",
                    "name": "web_search",
                    "input": {"query": "standard NDA terms"},
                    "result_content": "x" * 5000,  # > 4KB, will be truncated in preview
                    "result_is_error": False,
                    "result_full_size_bytes": 5000,
                    "result_truncated": False,
                    "execution_time_ms": 340.1,
                },
            ],
            metadata_={
                "citations": [
                    {
                        "source_type": "vault",
                        "source_id": "file-nda-001",
                        "source_name": "Master_NDA_Template.pdf",
                        "document_id": "",
                        "chunk_id": "",
                        "confidence": 1.0,
                    },
                    {
                        "source_type": "rag",
                        "source_id": "chunk-abc",
                        "source_name": "Q3_Report.pdf",
                        "document_id": "file-q3-report",
                        "chunk_id": "chunk-abc",
                        "confidence": 0.87,
                    },
                ],
            },
        ))
        await session.commit()
        break


# ---------------------------------------------------------------------------
# Tests — GET /v1/conversations/{id}/tool-calls
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestToolCalls:

    async def test_flattens_tool_calls_chronologically(self, test_client):
        await _seed_conversation(test_client, conversation_id="conv-tools")

        resp = await test_client.get(
            "/v1/conversations/conv-tools/tool-calls",
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["total_count"] == 2
        assert body["tool_calls"][0]["tool_name"] == "vault_search"
        assert body["tool_calls"][0]["tool_use_id"] == "tool_use_001"
        assert body["tool_calls"][0]["execution_time_ms"] == 125.3
        assert body["tool_calls"][1]["tool_name"] == "web_search"

    async def test_output_preview_truncated_to_4kb(self, test_client):
        await _seed_conversation(test_client, conversation_id="conv-trunc")

        resp = await test_client.get(
            "/v1/conversations/conv-trunc/tool-calls",
            headers=auth_headers(),
        )
        body = resp.json()
        # Second tool call has 5000 chars, preview should be 4096
        second_tc = body["tool_calls"][1]
        assert len(second_tc["output_preview"]) == 4096
        assert second_tc["truncated"] is True

    async def test_empty_when_no_tool_calls(self, test_client):
        """Conversation with no tool calls returns empty list."""
        from cyrenza.models import ConversationRow, MessageRow
        from cyrenza import db as _db_module

        async for session in _db_module.get_session():
            session.add(ConversationRow(
                id="conv-no-tools",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                user_id="test-user-123",
                agent_id="test-analyst",
                title="No tools",
            ))
            session.add(MessageRow(
                id="conv-no-tools-msg",
                conversation_id="conv-no-tools",
                tenant_id="test-tenant-456",
                role="assistant",
                content="Simple response without tools",
                sequence=0,
            ))
            await session.commit()
            break

        resp = await test_client.get(
            "/v1/conversations/conv-no-tools/tool-calls",
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        assert resp.json()["tool_calls"] == []
        assert resp.json()["total_count"] == 0

    async def test_tenant_isolation(self, test_client):
        await _seed_conversation(test_client, conversation_id="conv-tools-iso")
        resp = await test_client.get(
            "/v1/conversations/conv-tools-iso/tool-calls",
            headers=auth_headers(tenant_id="other-tenant"),
        )
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Tests — GET /v1/conversations/{id}/citations
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestCitations:

    async def test_returns_deduplicated_citations(self, test_client):
        await _seed_conversation(test_client, conversation_id="conv-cite")

        resp = await test_client.get(
            "/v1/conversations/conv-cite/citations",
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["total_sources"] == 2
        assert body["citations"][0]["source_type"] == "vault"
        assert body["citations"][0]["source_id"] == "file-nda-001"
        assert body["citations"][0]["source_name"] == "Master_NDA_Template.pdf"
        assert body["citations"][1]["source_type"] == "rag"
        assert body["citations"][1]["confidence"] == 0.87

    async def test_empty_for_legacy_messages(self, test_client):
        """Messages without metadata_.citations return empty list."""
        from cyrenza.models import ConversationRow, MessageRow
        from cyrenza import db as _db_module

        async for session in _db_module.get_session():
            session.add(ConversationRow(
                id="conv-legacy",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                user_id="test-user-123",
                agent_id="test-analyst",
                title="Legacy",
            ))
            session.add(MessageRow(
                id="conv-legacy-msg",
                conversation_id="conv-legacy",
                tenant_id="test-tenant-456",
                role="assistant",
                content="Old message without citations",
                sequence=0,
                metadata_={},
            ))
            await session.commit()
            break

        resp = await test_client.get(
            "/v1/conversations/conv-legacy/citations",
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        assert resp.json()["citations"] == []
        assert resp.json()["total_sources"] == 0

    async def test_tenant_isolation(self, test_client):
        await _seed_conversation(test_client, conversation_id="conv-cite-iso")
        resp = await test_client.get(
            "/v1/conversations/conv-cite-iso/citations",
            headers=auth_headers(tenant_id="other-tenant"),
        )
        assert resp.status_code == 404
