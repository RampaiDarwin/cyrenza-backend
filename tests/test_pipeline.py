"""Authenticated Assistant streaming over authoritative CRE actions."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from cyrenza.llm.providers import BlockDelta, BlockStart, BlockStop, MessageEnd
from cyrenza.llm.registry import get_model
from cyrenza.models import (
    ChatRequest,
    TenantRow,
    UserRow,
    WorkspaceMemberRow,
    WorkspaceRow,
)
from cyrenza.pipeline.stream import run_pipeline


def _events(frames: list[bytes]) -> list[dict]:
    result = []
    for frame in frames:
        event = {}
        for line in frame.decode().splitlines():
            if line.startswith("event: "):
                event["event"] = line[7:]
            elif line.startswith("data: "):
                event["data"] = json.loads(line[6:])
        if event:
            result.append(event)
    return result


async def _provider(text: str, calls: list[dict] | None = None):
    if text:
        yield BlockStart(block_type="text", block_id="text")
        yield BlockDelta(delta_type="text_delta", text=text)
        yield BlockStop()
    for call in calls or []:
        yield BlockStart(block_type="tool_use", block_id=call["id"], tool_name=call["name"])
        yield BlockDelta(delta_type="input_json_delta", partial_json=json.dumps(call["input"]))
        yield BlockStop()
    yield MessageEnd(
        stop_reason="tool_use" if calls else "end_turn",
        input_tokens=20,
        output_tokens=10,
    )


def _stream(rounds: list[tuple[str, list[dict] | None]]):
    model = get_model("claude-sonnet-4-6")
    count = 0

    async def call(**_kwargs):
        nonlocal count
        text, tools = rounds[count]
        count += 1
        return _provider(text, tools), model, "anthropic"

    call.count = lambda: count
    return call


@pytest.mark.asyncio
async def test_basic_message_streams_as_one_cyrenza(
    agent_registry,
    db_session,
    mock_redis,
    auth_context,
) -> None:
    mocked = _stream([("A cap rate is NOI divided by value.", None)])
    request = ChatRequest(message="What is a cap rate?", workspace_id="test-ws")
    with (
        patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=mocked),
        patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock),
    ):
        frames = [
            frame
            async for frame in run_pipeline(
                request=request,
                auth=auth_context,
                registry=agent_registry,
                db=db_session,
                redis=mock_redis,
            )
        ]
    parsed = _events(frames)
    kinds = {item["event"] for item in parsed}
    assert {"message_start", "content_block_delta", "message_delta", "message_stop"} <= kinds
    start = next(item for item in parsed if item["event"] == "message_start")
    assert start["data"]["message"]["agent_id"] == "cyrenza"
    assert start["data"]["message"]["agent_name"] == "Cyrenza"
    assert "plan_mode" not in start["data"]["message"]


@pytest.mark.asyncio
async def test_domain_action_executes_and_streams_one_working_log_item(
    agent_registry,
    db_session,
    mock_redis,
    auth_context,
) -> None:
    db_session.add_all(
        [
            TenantRow(
                id=auth_context.tenant_id,
                name="Test Tenant",
                slug="test-tenant-pipeline",
            ),
            UserRow(
                id=auth_context.user_id,
                tenant_id=auth_context.tenant_id,
                email="pipeline-test@cyrenza.com",
                role="user",
            ),
            WorkspaceRow(
                id="test-ws-001",
                tenant_id=auth_context.tenant_id,
                name="Pipeline Workspace",
                slug="pipeline-workspace",
                owner_id=auth_context.user_id,
                is_personal=True,
            ),
            WorkspaceMemberRow(
                id="test-pipeline-member",
                tenant_id=auth_context.tenant_id,
                workspace_id="test-ws-001",
                user_id=auth_context.user_id,
                role="owner",
            ),
        ]
    )
    await db_session.commit()
    mocked = _stream(
        [
            ("", [{"id": "intake", "name": "deal_intake", "input": {"action": "list"}}]),
            ("There are no Deal intakes in this workspace.", None),
        ]
    )
    request = ChatRequest(message="List Deal intakes.", workspace_id="test-ws-001")
    with (
        patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=mocked),
        patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock),
    ):
        frames = [
            frame
            async for frame in run_pipeline(
                request=request,
                auth=auth_context,
                registry=agent_registry,
                db=db_session,
                redis=mock_redis,
            )
        ]
    parsed = _events(frames)
    starts = [item for item in parsed if item["event"] == "content_block_start"]
    assert any(item["data"].get("content_block", {}).get("name") == "deal_intake" for item in starts)
    results = [item for item in parsed if item["event"] == "tool_result"]
    assert len(results) == 1
    assert results[0]["data"]["tool_name"] == "deal_intake"
    assert results[0]["data"]["is_error"] is False
    assert mocked.count() == 2


@pytest.mark.asyncio
async def test_removed_low_level_tool_fails_closed_without_leaking_product_ui(
    agent_registry,
    db_session,
    mock_redis,
    auth_context,
) -> None:
    mocked = _stream(
        [
            ("", [{"id": "old", "name": "create_artifact", "input": {"title": "x"}}]),
            ("I cannot create an ungoverned file.", None),
        ]
    )
    request = ChatRequest(message="Create a file.", workspace_id="test-ws")
    with (
        patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=mocked),
        patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock),
    ):
        frames = [
            frame
            async for frame in run_pipeline(
                request=request,
                auth=auth_context,
                registry=agent_registry,
                db=db_session,
                redis=mock_redis,
            )
        ]
    parsed = _events(frames)
    assert not any(
        item["event"] == "tool_result" and item["data"].get("tool_name") == "create_artifact" for item in parsed
    )
    assert not any(
        item["event"] == "content_block_start"
        and item["data"].get("content_block", {}).get("name") == "create_artifact"
        for item in parsed
    )
    assert mocked.count() == 2


@pytest.mark.asyncio
async def test_model_cannot_confirm_authoritative_deal_intake(
    agent_registry,
    db_session,
    mock_redis,
    auth_context,
) -> None:
    """A model-invented confirmation fails closed without creating a Deal."""
    from cyrenza.models import DealIntakeRow, DealRow

    intake = DealIntakeRow(
        id="assistant-ready-intake",
        tenant_id=auth_context.tenant_id,
        workspace_id="test-ws",
        conversation_id="assistant-confirm-conversation",
        status="ready_for_confirmation",
        evidence_mode="none",
        proposal={
            "name": "Atlantic Quarter Acquisition",
            "deal_type": "acquisition",
            "currency": "ZAR",
            "target_price": "480000000",
            "property": {
                "name": "Atlantic Quarter",
                "asset_class": "retail",
                "city": "Cape Town",
                "gross_leasable_area": "84200",
                "area_unit": "sqm",
            },
        },
        document_summary={"file_count": 0},
        attention_items=[],
        idempotency_key="assistant-confirm-intake-001",
        created_by_user_id=auth_context.user_id,
    )
    db_session.add(intake)
    await db_session.commit()

    mocked = _stream(
        [
            (
                "",
                [
                    {
                        "id": "confirm-intake",
                        "name": "deal_intake",
                        "input": {"action": "confirm", "intake_id": intake.id},
                    }
                ],
            ),
            ("Atlantic Quarter has been created as an acquisition Deal.", None),
        ]
    )
    request = ChatRequest(
        message="Create the proposed Atlantic Quarter Deal.",
        workspace_id="test-ws",
    )
    with (
        patch("cyrenza.pipeline.stream.stream_with_fallback", side_effect=mocked),
        patch("cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock),
    ):
        frames = [
            frame
            async for frame in run_pipeline(
                request=request,
                auth=auth_context,
                registry=agent_registry,
                db=db_session,
                redis=mock_redis,
            )
        ]

    parsed = _events(frames)
    result = next(item for item in parsed if item["event"] == "tool_result")
    assert result["data"]["tool_name"] == "deal_intake"
    assert result["data"]["is_error"] is True

    stored_intake = await db_session.get(DealIntakeRow, intake.id)
    assert stored_intake.status == "ready_for_confirmation"
    assert stored_intake.confirmed_deal_id is None
    assert await db_session.scalar(select(DealRow).where(DealRow.tenant_id == auth_context.tenant_id)) is None
    assert mocked.count() == 2
