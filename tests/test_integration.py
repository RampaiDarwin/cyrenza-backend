"""Opt-in live-LLM smoke test for the public Cyrenza Assistant."""

from __future__ import annotations

import json
import os
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not os.getenv("CYRENZA_RUN_INTEGRATION_TESTS"),
        reason=(
            "live-LLM integration is opt-in; set "
            "CYRENZA_RUN_INTEGRATION_TESTS=1 with working provider credentials"
        ),
    ),
]


def _parse_sse(frames: list[bytes | str]) -> list[dict]:
    events: list[dict] = []
    for frame in frames:
        text = frame.decode("utf-8") if isinstance(frame, bytes) else frame
        for block in text.strip().split("\n\n"):
            event: dict = {}
            for line in block.splitlines():
                if line.startswith("event: "):
                    event["event"] = line[7:]
                elif line.startswith("data: "):
                    event["data"] = json.loads(line[6:])
            if event:
                events.append(event)
    return events


@pytest_asyncio.fixture
async def live_db_session():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from cyrenza.db import Base
    from cyrenza.models import TenantRow, UserRow, WorkspaceRow

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        session.add(TenantRow(
            id="test-tenant", name="Test CRE Firm", slug="test-cre-firm",
            plan="enterprise",
        ))
        session.add(UserRow(
            id="test-user", tenant_id="test-tenant", email="test@example.com",
            username="tester", password_hash="x", role="owner", status="active",
        ))
        session.add(WorkspaceRow(
            id="test-ws", tenant_id="test-tenant", name="Acquisitions",
            slug="acquisitions", owner_id="test-user",
        ))
        await session.commit()
        yield session
    await engine.dispose()


@pytest.mark.asyncio
async def test_live_public_assistant_produces_cre_response(live_db_session):
    from cyrenza.agents.registry import AgentRegistry
    from cyrenza.auth.middleware import AuthContext
    from cyrenza.models import ChatRequest
    from cyrenza.pipeline.stream import run_pipeline

    registry = AgentRegistry("cyrenza/agents/definitions")
    registry.load()
    auth = AuthContext(
        user_id="test-user", tenant_id="test-tenant",
        email="test@example.com", role="owner",
    )
    request = ChatRequest(
        message=(
            "In two concise paragraphs, explain why a going-in cap rate must be "
            "reconciled to current-effective lease terms and rebuilt NOI."
        ),
        workspace_id="test-ws",
    )
    redis = AsyncMock()
    redis.incr = AsyncMock(return_value=1)
    redis.expire = AsyncMock()
    redis.exists = AsyncMock(return_value=False)

    frames = []
    async for frame in run_pipeline(
        request=request, auth=auth, registry=registry,
        db=live_db_session, redis=redis,
    ):
        frames.append(frame)

    events = _parse_sse(frames)
    event_types = {event.get("event") for event in events}
    assert {"message_start", "content_block_delta", "message_stop"} <= event_types
    started = next(event for event in events if event["event"] == "message_start")
    assert started["data"]["message"]["agent_id"] == "assistant"
    text = "".join(
        event.get("data", {}).get("delta", {}).get("text", "")
        for event in events if event.get("event") == "content_block_delta"
    ).lower()
    assert "cap rate" in text
    assert "noi" in text
