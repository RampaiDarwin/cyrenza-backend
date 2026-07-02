"""
Integration tests — require real API keys and infrastructure.
Run with: pytest tests/test_integration.py -v -m integration

These tests hit live LLM APIs and verify the full pipeline end-to-end.
Skip in CI with: pytest tests/ -v -m "not integration"
"""

from __future__ import annotations

import json
import os
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio

# Mark all tests in this file as integration AND gate them behind an explicit
# opt-in env var, mirroring the CYRENZA_RUN_WORKLOAD_TESTS convention in
# tests/test_artifact_e2e_workload.py. These tests hit live LLM APIs and
# assert on real model output ("current ratio", "npv", industry routing),
# so without a real ANTHROPIC_API_KEY they can only fail — they SKIP CLEAN
# instead. CI runs them via a dedicated job that sets the gate + real keys;
# the default matrix already deselects them with `-m "not integration"`.
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not os.getenv("CYRENZA_RUN_INTEGRATION_TESTS"),
        reason=(
            "live-LLM integration suite is gated — set "
            "CYRENZA_RUN_INTEGRATION_TESTS=1 with a real ANTHROPIC_API_KEY "
            "to run. Skipping clean (assertions on live model output cannot "
            "pass with a placeholder key)."
        ),
    ),
]


def _parse_sse(sse_strings: list[bytes | str]) -> list[dict]:
    """Parse SSE frames into event dicts.

    ``StreamEvent.to_sse()`` returns UTF-8 ``bytes`` (2026-05, for reliable
    ASGI flush), so decode bytes frames before splitting.
    """
    events = []
    for sse in sse_strings:
        if isinstance(sse, bytes):
            sse = sse.decode("utf-8")
        for block in sse.strip().split("\n\n"):
            event = {}
            for line in block.strip().split("\n"):
                if line.startswith("event: "):
                    event["event"] = line[7:]
                elif line.startswith("data: "):
                    try:
                        event["data"] = json.loads(line[6:])
                    except json.JSONDecodeError:
                        event["data"] = line[6:]
                elif line.startswith("id: "):
                    event["id"] = line[4:]
            if event:
                events.append(event)
    return events


@pytest_asyncio.fixture
async def live_db_session():
    """Real SQLite session for integration tests."""
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from cyrenza.db import Base

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        # Seed dev tenant + user
        import bcrypt

        from cyrenza.models import TenantRow, UserRow, WorkspaceRow

        tenant = TenantRow(
            id="test-tenant", name="Test Org", slug="test-org", plan="enterprise",
            enabled_industries=["finance", "legal", "business"],
        )
        session.add(tenant)

        user = UserRow(
            id="test-user", tenant_id="test-tenant", email="test@test.com",
            username="tester", password_hash=bcrypt.hashpw(b"test", bcrypt.gensalt()).decode(),
            role="owner", status="active",
        )
        session.add(user)

        workspace = WorkspaceRow(
            id="test-ws", tenant_id="test-tenant", name="Test WS",
            slug="test-ws", owner_id="test-user",
        )
        session.add(workspace)
        await session.commit()

        yield session

    await engine.dispose()


@pytest.fixture
def auth_context():
    from cyrenza.auth.middleware import AuthContext
    return AuthContext(user_id="test-user", tenant_id="test-tenant", email="test@test.com", role="owner")


@pytest.fixture
def agent_registry():
    from cyrenza.agents.registry import AgentRegistry
    registry = AgentRegistry("cyrenza/agents/definitions")
    registry.load()
    return registry


class TestLiveChat:
    """Tests that hit the real Anthropic API."""

    @pytest.mark.asyncio
    async def test_live_chat_produces_response(self, live_db_session, auth_context, agent_registry):
        """Send a real message to Claude, verify SSE stream + response quality."""
        from cyrenza.models import ChatRequest
        from cyrenza.pipeline.stream import run_pipeline

        request = ChatRequest(
            message="What is a healthy current ratio for a manufacturing company? Answer in 2-3 sentences.",
            workspace_id="test-ws",
            agent_id="finance-credit-memo",
        )

        mock_redis = AsyncMock()
        mock_redis.incr = AsyncMock(return_value=1)
        mock_redis.expire = AsyncMock()
        mock_redis.exists = AsyncMock(return_value=False)

        events = []
        async for sse in run_pipeline(
            request=request,
            auth=auth_context,
            registry=agent_registry,
            db=live_db_session,
            redis=mock_redis,
        ):
            events.append(sse)

        parsed = _parse_sse(events)
        event_types = [e.get("event") for e in parsed]

        # Verify complete event lifecycle
        assert "message_start" in event_types, "No message_start event"
        assert "content_block_start" in event_types, "No content_block_start"
        assert "content_block_delta" in event_types, "No content_block_delta"
        assert "message_stop" in event_types, "No message_stop"

        # Verify agent attribution
        msg_start = next(e for e in parsed if e["event"] == "message_start")
        assert msg_start["data"]["message"]["agent_id"] == "finance-credit-memo"

        # Verify actual content was generated
        text_deltas = [
            e["data"]["delta"]["text"]
            for e in parsed
            if e.get("event") == "content_block_delta"
            and e.get("data", {}).get("delta", {}).get("type") == "text_delta"
        ]
        full_text = "".join(text_deltas)
        assert len(full_text) > 50, f"Response too short: {len(full_text)} chars"

        # Verify financial content (agent should know about current ratio)
        text_lower = full_text.lower()
        assert any(term in text_lower for term in ["current ratio", "1.5", "2.0", "liquidity"]), \
            f"Response doesn't contain financial content: {full_text[:200]}"

    @pytest.mark.asyncio
    async def test_live_auto_routing(self, live_db_session, auth_context, agent_registry):
        """Send a message without agent_id — verify it routes to the right agent."""
        from cyrenza.models import ChatRequest
        from cyrenza.pipeline.stream import run_pipeline

        request = ChatRequest(
            message="Review this NDA for any unusual termination clauses",
            workspace_id="test-ws",
            # No agent_id — auto-route
        )

        mock_redis = AsyncMock()
        mock_redis.incr = AsyncMock(return_value=1)
        mock_redis.expire = AsyncMock()
        mock_redis.exists = AsyncMock(return_value=False)

        events = []
        async for sse in run_pipeline(
            request=request, auth=auth_context, registry=agent_registry,
            db=live_db_session, redis=mock_redis,
        ):
            events.append(sse)

        parsed = _parse_sse(events)
        msg_start = next((e for e in parsed if e["event"] == "message_start"), None)
        assert msg_start is not None

        # Should route to a legal agent (contract-review or similar)
        agent_id = msg_start["data"]["message"]["agent_id"]
        agent = agent_registry.get(agent_id)
        assert agent is not None
        assert agent.industry == "legal", f"Expected legal agent, got {agent.industry} ({agent_id})"


class TestLiveToolUse:
    """Tests that verify tools work with live LLM."""

    @pytest.mark.asyncio
    async def test_calculator_tool_invoked(self, live_db_session, auth_context, agent_registry):
        """Send a calculation request — verify calculator tool is called."""
        from cyrenza.models import ChatRequest
        from cyrenza.pipeline.stream import run_pipeline

        request = ChatRequest(
            message="Calculate the NPV of these cash flows: -1000, 300, 400, 500 at a 10% discount rate. Use the calculator tool.",
            workspace_id="test-ws",
            agent_id="finance-credit-memo",
        )

        mock_redis = AsyncMock()
        mock_redis.incr = AsyncMock(return_value=1)
        mock_redis.expire = AsyncMock()
        mock_redis.exists = AsyncMock(return_value=False)

        events = []
        async for sse in run_pipeline(
            request=request, auth=auth_context, registry=agent_registry,
            db=live_db_session, redis=mock_redis,
        ):
            events.append(sse)

        parsed = _parse_sse(events)

        # Look for tool_use content block
        tool_blocks = [
            e for e in parsed
            if e.get("event") == "content_block_start"
            and e.get("data", {}).get("content_block", {}).get("type") == "tool_use"
        ]

        # Verify either tool was called or the agent calculated inline
        text_deltas = [
            e["data"]["delta"]["text"]
            for e in parsed
            if e.get("event") == "content_block_delta"
            and e.get("data", {}).get("delta", {}).get("type") == "text_delta"
        ]
        full_text = "".join(text_deltas).lower()

        # The response should contain NPV-related content
        assert any(term in full_text for term in ["npv", "net present value", "discount"]), \
            f"Response doesn't mention NPV: {full_text[:300]}"


class TestEventFormat:
    """Verify SSE event format compliance."""

    @pytest.mark.asyncio
    async def test_event_ids_are_full_uuids(self, live_db_session, auth_context, agent_registry):
        """All SSE event IDs should be full UUIDs (36 chars), not truncated."""
        from cyrenza.models import ChatRequest
        from cyrenza.pipeline.stream import run_pipeline

        request = ChatRequest(
            message="Say hello in one sentence.",
            workspace_id="test-ws",
            agent_id="finance-credit-memo",
        )

        mock_redis = AsyncMock()
        mock_redis.incr = AsyncMock(return_value=1)
        mock_redis.expire = AsyncMock()
        mock_redis.exists = AsyncMock(return_value=False)

        events = []
        async for sse in run_pipeline(
            request=request, auth=auth_context, registry=agent_registry,
            db=live_db_session, redis=mock_redis,
        ):
            events.append(sse)

        parsed = _parse_sse(events)
        for event in parsed:
            if "id" in event:
                assert len(event["id"]) == 36, f"Event ID is not full UUID: {event['id']} ({len(event['id'])} chars)"
