"""Tests for incremental streaming persistence + the /state endpoint.

Covers:
* Helper module (start / update / finalize / mark_interrupted /
  fetch_snapshot) against a real session.
* Throttling — repeated update calls within the throttle window only
  hit the DB once.
* The GET /v1/chat/completions/{stream_id}/state endpoint returns the
  expected JSON shape, surfaces tenant isolation as 404, and reflects
  status transitions.
"""
from __future__ import annotations

import pytest
from sqlalchemy import text

# Import models so Base.metadata is populated before db_session's
# create_all runs — pytest fixture ordering doesn't guarantee an
# earlier importer has loaded models for us.
import cyrenza.models  # noqa: F401
from cyrenza.pipeline import stream_persistence as sp
from tests.conftest import auth_headers

# ---------------------------------------------------------------------------
# Helper-module unit tests (use the test_client's in-memory SQLite session)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestSnapshotHelpers:
    """Each test uses a single session for setup + assertions because
    in-memory SQLite drops state across connections."""

    async def test_start_then_fetch_returns_streaming(
        self, db_session,
    ):
        session = db_session
        await sp.start_snapshot(
            session=session, stream_id="test-stream-1",
            tenant_id="test-tenant-456",
            conversation_id="conv-1", message_id="msg-1",
            user_id="test-user-123",
            agent_id="contract-review", model="claude-sonnet-4-6",
        )
        snap = await sp.fetch_snapshot(
            session=session, stream_id="test-stream-1",
            tenant_id="test-tenant-456",
            user_id="test-user-123",
        )
        assert snap is not None
        assert snap["status"] == "streaming"
        assert snap["content"] == ""
        assert snap["agent_id"] == "contract-review"

    async def test_update_writes_content(self, db_session):
        session = db_session
        await sp.start_snapshot(
            session=session, stream_id="test-stream-2",
            tenant_id="test-tenant-456",
            conversation_id="conv-1", message_id="msg-2",
            user_id="test-user-123", agent_id="x", model=None,
        )
        wrote = await sp.update_snapshot(
            session=session, stream_id="test-stream-2",
            content="Hello, partial output...", force=True,
        )
        assert wrote is True
        snap = await sp.fetch_snapshot(
            session=session, stream_id="test-stream-2",
            tenant_id="test-tenant-456",
            user_id="test-user-123",
        )
        assert snap["content"] == "Hello, partial output..."
        assert snap["status"] == "streaming"

    async def test_update_is_throttled(self, db_session):
        session = db_session
        await sp.start_snapshot(
            session=session, stream_id="test-stream-throttle",
            tenant_id="test-tenant-456",
            conversation_id="conv-1", message_id="msg-3",
            user_id="test-user-123", agent_id="x", model=None,
        )
        wrote_first = await sp.update_snapshot(
            session=session, stream_id="test-stream-throttle",
            content="first batch", force=True,
        )
        wrote_second = await sp.update_snapshot(
            session=session, stream_id="test-stream-throttle",
            content="first batch and a tiny bit more", force=False,
        )
        assert wrote_first is True
        assert wrote_second is False

    async def test_finalize_flips_status(self, db_session):
        session = db_session
        await sp.start_snapshot(
            session=session, stream_id="test-stream-final",
            tenant_id="test-tenant-456",
            conversation_id="conv-1", message_id="msg-final",
            user_id="test-user-123", agent_id="x", model=None,
        )
        await sp.finalize_snapshot(
            session=session, stream_id="test-stream-final",
            final_content="Final assembled output",
            final_tool_calls=[{"name": "vault_search", "input": {}}],
            final_thinking="brief plan",
        )
        snap = await sp.fetch_snapshot(
            session=session, stream_id="test-stream-final",
            tenant_id="test-tenant-456",
            user_id="test-user-123",
        )
        assert snap["status"] == "completed"
        assert snap["content"] == "Final assembled output"
        assert snap["final_committed_at"] is not None
        assert snap["tool_calls"] == [{"name": "vault_search", "input": {}}]

    async def test_mark_interrupted_flips_status(self, db_session):
        session = db_session
        await sp.start_snapshot(
            session=session, stream_id="test-stream-irq",
            tenant_id="test-tenant-456",
            conversation_id="conv-1", message_id="msg-irq",
            user_id="test-user-123", agent_id="x", model=None,
        )
        await sp.update_snapshot(
            session=session, stream_id="test-stream-irq",
            content="halfway there...", force=True,
        )
        await sp.mark_snapshot_interrupted(
            session=session, stream_id="test-stream-irq",
            final_content="halfway there...",
            reason="client_disconnected",
        )
        snap = await sp.fetch_snapshot(
            session=session, stream_id="test-stream-irq",
            tenant_id="test-tenant-456",
            user_id="test-user-123",
        )
        assert snap["status"] == "interrupted"
        assert snap["content"] == "halfway there..."

    async def test_fetch_returns_none_for_other_tenant(self, db_session):
        session = db_session
        await sp.start_snapshot(
            session=session, stream_id="test-stream-iso",
            tenant_id="test-tenant-456",
            conversation_id="conv-1", message_id="msg-iso",
            user_id="test-user-123", agent_id="x", model=None,
        )
        snap = await sp.fetch_snapshot(
            session=session, stream_id="test-stream-iso",
            tenant_id="some-other-tenant",
            user_id="test-user-123",
        )
        assert snap is None

    async def test_fetch_returns_none_for_other_user(self, db_session):
        session = db_session
        await sp.start_snapshot(
            session=session, stream_id="test-stream-user-iso",
            tenant_id="test-tenant-456",
            conversation_id="conv-1", message_id="msg-user-iso",
            user_id="test-user-123", agent_id="x", model=None,
        )
        snap = await sp.fetch_snapshot(
            session=session, stream_id="test-stream-user-iso",
            tenant_id="test-tenant-456",
            user_id="another-user",
        )
        assert snap is None

    async def test_recovery_marks_abandoned_stream_interrupted(self, db_session):
        session = db_session
        await sp.start_snapshot(
            session=session, stream_id="test-stream-stale",
            tenant_id="test-tenant-456",
            conversation_id="conv-1", message_id="msg-stale",
            user_id="test-user-123", agent_id="x", model=None,
        )
        await session.execute(
            text(
                "UPDATE streaming_message_snapshots "
                "SET updated_at = '2020-01-01 00:00:00' "
                "WHERE stream_id = 'test-stream-stale'"
            )
        )
        recovered = await sp.recover_stale_stream_snapshots(
            session=session,
            stale_after_seconds=30,
        )
        assert recovered == 1
        snap = await sp.fetch_snapshot(
            session=session,
            stream_id="test-stream-stale",
            tenant_id="test-tenant-456",
            user_id="test-user-123",
        )
        assert snap is not None
        assert snap["status"] == "interrupted"


# ---------------------------------------------------------------------------
# Endpoint tests: GET /v1/chat/completions/{stream_id}/state
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestStateEndpoint:
    async def _seed(
        self,
        stream_id: str,
        content: str = "",
        status: str | None = None,
        tool_calls: list[dict] | None = None,
    ):
        from cyrenza import db as _db_module
        async for s in _db_module.get_session():
            from cyrenza.models import ArtifactRow, ConversationRow
            s.add(ConversationRow(id="conv-1", tenant_id="test-tenant-456", workspace_id="test-ws-001", user_id="test-user-123", title="Controlled stream"))
            for call in tool_calls or []:
                artifact = call.get("artifact")
                if artifact:
                    s.add(ArtifactRow(id=artifact["artifact_id"], tenant_id="test-tenant-456", workspace_id="test-ws-001", conversation_id="conv-1", title=artifact["title"], format=artifact["format"], storage_path="controlled.docx"))
            await s.flush()
            await sp.start_snapshot(
                session=s, stream_id=stream_id,
                tenant_id="test-tenant-456",
                conversation_id="conv-1",
                message_id=f"msg-{stream_id}",
                user_id="test-user-123",
                agent_id="contract-review",
                model="claude-sonnet-4-6",
            )
            if content:
                await sp.update_snapshot(
                    session=s, stream_id=stream_id,
                    content=content, tool_calls=tool_calls, force=True,
                )
            if status == "completed":
                await sp.finalize_snapshot(
                    session=s, stream_id=stream_id,
                    final_content=content,
                    final_tool_calls=tool_calls,
                )
            elif status == "interrupted":
                await sp.mark_snapshot_interrupted(
                    session=s, stream_id=stream_id,
                    final_content=content,
                )
            await s.commit()
            break

    async def test_state_endpoint_returns_streaming(self, test_client):
        await self._seed("ep-stream-1", content="partial...", status=None)
        r = await test_client.get(
            "/v1/chat/completions/ep-stream-1/state",
            headers=auth_headers(),
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["status"] == "streaming"
        assert body["content"] == "partial..."
        assert body["results"] == []
        assert "agent_id" not in body
        assert "model" not in body
        assert "tool_calls" not in body
        assert "thinking_content" not in body

    async def test_state_endpoint_projects_private_tool_state(self, test_client):
        await self._seed(
            "ep-stream-safe-tool",
            content="Working...",
            tool_calls=[{
                "id": "tool-1",
                "name": "vault_evidence",
                "input": {"query": "private model input"},
                "result_content": '{"private": true}',
                "display_label": "Searching Vault",
                "presentation": {
                    "kind": "collection",
                    "title": "Evidence",
                    "columns": [{"key": "document", "label": "Document"}],
                    "rows": [{
                        "href": "https://unsafe.example/file",
                        "values": {"document": "Lease.pdf", "raw": {"x": 1}},
                    }],
                },
            }],
        )
        response = await test_client.get(
            "/v1/chat/completions/ep-stream-safe-tool/state",
            headers=auth_headers(),
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["results"] == [{
            "result_id": body["results"][0]["result_id"],
            "kind": "presentation",
            "presentation": {
                "kind": "collection",
                "title": "Evidence",
                "columns": [{"key": "document", "label": "Document"}],
                "rows": [{"values": {"document": "Lease.pdf"}}],
            },
        }]
        assert body["results"][0]["result_id"].startswith("result-")
        serialized = str(body)
        assert "vault_evidence" not in serialized
        assert "private model input" not in serialized
        assert "contract-review" not in serialized

    async def test_state_endpoint_restores_document_result(self, test_client):
        document = {
            "artifact_id": "artifact-1",
            "title": "Credit memorandum",
            "format": "docx",
            "filename": "Credit memorandum.docx",
            "download_url": "/v1/artifacts/artifact-1/download",
            "size_bytes": 1200,
            "artifact_type": "credit_memo",
        }
        await self._seed(
            "ep-stream-document",
            content="The memorandum is ready.",
            tool_calls=[{
                "id": "private-tool-id",
                "name": "professional_production",
                "input": {"private": True},
                "artifact": document,
            }],
        )
        response = await test_client.get(
            "/v1/chat/completions/ep-stream-document/state",
            headers=auth_headers(),
        )
        assert response.status_code == 200, response.text
        assert response.json()["results"] == [{
            "result_id": "artifact-1",
            "kind": "document",
            "document": {**document, "actions": []},
        }]

    async def test_recovery_and_conversation_serialize_the_same_result_and_metadata(self, test_client):
        from cyrenza.models import MessageRow
        from cyrenza.pipeline.presentation import project_assistant_results

        calls = [{"id": "produced", "name": "professional_production", "result_is_error": False,
            "artifact": {"artifact_id": "consistent-output", "title": "Comparison", "format": "docx",
                "filename": "comparison.docx", "size_bytes": 1200,
                "download_url": "/v1/artifacts/consistent-output/download",
                "material_state": "conversation_working_material"}}]
        await self._seed("ep-consistent-document", content="The file is saved.", status="completed", tool_calls=calls)
        factory = test_client._transport.app.state.session_factory_test
        async with factory() as db:
            db.add(MessageRow(id="msg-ep-consistent-document", tenant_id="test-tenant-456",
                conversation_id="conv-1", role="assistant", sequence=1, content="The file is saved.",
                tool_calls=calls, metadata_={"duration_ms": 1234}))
            await db.commit()
        state = await test_client.get("/v1/chat/completions/ep-consistent-document/state", headers=auth_headers())
        conversation = await test_client.get("/v1/conversations/conv-1", headers=auth_headers())
        assert state.status_code == conversation.status_code == 200
        message = conversation.json()["messages"][0]
        assert state.json()["results"] == message["results"] == project_assistant_results(calls)
        assert state.json()["metadata"] == message["metadata"] == {"duration_ms": 1234}

    async def test_state_endpoint_returns_completed(self, test_client):
        await self._seed("ep-stream-2", content="final form", status="completed")
        r = await test_client.get(
            "/v1/chat/completions/ep-stream-2/state",
            headers=auth_headers(),
        )
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "completed"
        assert body["final_committed_at"] is not None

    async def test_state_endpoint_returns_interrupted(self, test_client):
        await self._seed("ep-stream-3", content="half", status="interrupted")
        r = await test_client.get(
            "/v1/chat/completions/ep-stream-3/state",
            headers=auth_headers(),
        )
        assert r.status_code == 200
        assert r.json()["status"] == "interrupted"

    async def test_state_endpoint_404_on_unknown_stream(self, test_client):
        r = await test_client.get(
            "/v1/chat/completions/does-not-exist/state",
            headers=auth_headers(),
        )
        assert r.status_code == 404

    async def test_state_endpoint_requires_auth(self, test_client):
        # Test client config in conftest puts ENVIRONMENT=test (not
        # development), so the dev-mode auth bypass is OFF — no header
        # → 401.
        r = await test_client.get("/v1/chat/completions/x/state")
        assert r.status_code == 401

    async def test_state_endpoint_hides_other_users_stream(self, test_client):
        await self._seed("ep-stream-user-isolation", content="private")
        response = await test_client.get(
            "/v1/chat/completions/ep-stream-user-isolation/state",
            headers=auth_headers(user_id="another-user"),
        )
        assert response.status_code == 404
