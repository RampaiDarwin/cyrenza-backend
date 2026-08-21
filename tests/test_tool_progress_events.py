"""Long-running domain action progress SSE plumbing."""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from cyrenza.pipeline.events import EventType, tool_progress_event
from cyrenza.tools.base import BaseTool, ToolContext, ToolResult
from cyrenza.tools.registry import ToolRegistry


class _ProgressEmittingTool(BaseTool):
    def __init__(self, events: list[dict[str, Any]]) -> None:
        self._events = events

    @property
    def name(self) -> str:
        return "progress_test"

    @property
    def description(self) -> str:
        return "Test domain action that emits progress events"

    @property
    def parameters(self) -> dict[str, Any]:
        return {"type": "object", "properties": {}, "required": []}

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        for event in self._events:
            await ctx.emit_progress(
                phase=event["phase"],
                percent=event.get("percent"),
                message=event.get("message"),
            )
        return ToolResult.success({"emitted": len(self._events)})


def _make_ctx(queue: asyncio.Queue | None = None) -> ToolContext:
    return ToolContext(
        tenant_id="t1",
        user_id="u1",
        workspace_id="w1",
        db=MagicMock(),
        redis=AsyncMock(),
        progress_queue=queue,
        _tool_use_id="tool-use-1",
        _tool_name_hint="deal_review",
    )


@pytest.mark.asyncio
async def test_emit_progress_buffers_and_drops_oldest() -> None:
    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=2)
    ctx = _make_ctx(queue)
    await ctx.emit_progress(phase="preparing", percent=0, message="Starting")
    await ctx.emit_progress(phase="reviewing", percent=50)
    await ctx.emit_progress(phase="ready", percent=100)
    events = [queue.get_nowait(), queue.get_nowait()]
    assert [event["phase"] for event in events] == ["reviewing", "ready"]
    assert all(event["tool_use_id"] == "tool-use-1" for event in events)
    assert all(event["tool_name"] == "deal_review" for event in events)


@pytest.mark.asyncio
async def test_emit_progress_without_queue_is_noop() -> None:
    await _make_ctx().emit_progress(phase="preparing", percent=0)


@pytest.mark.asyncio
async def test_registry_threads_progress_context() -> None:
    registry = ToolRegistry()
    registry.register(_ProgressEmittingTool([
        {"phase": "preparing", "percent": 0},
        {"phase": "ready", "percent": 100},
    ]))
    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=16)
    result = await registry.execute(
        tool_id="progress_test",
        args={},
        tenant_id="t1",
        user_id="u1",
        workspace_id="w1",
        db=AsyncMock(),
        redis=AsyncMock(),
        progress_queue=queue,
        tool_use_id="tool-use-2",
        enforce_authorization=False,
    )
    assert result.is_error is False
    events = [queue.get_nowait(), queue.get_nowait()]
    assert [event["phase"] for event in events] == ["preparing", "ready"]
    assert all(event["tool_use_id"] == "tool-use-2" for event in events)


def test_tool_progress_event_is_bounded_and_typed() -> None:
    event = tool_progress_event(
        stream_id="stream-1",
        tool_use_id="tool-use-1",
        tool_name="deal_review",
        phase="extracting",
        percent=200,
        message="x" * 5000,
    )
    assert event.event_type == EventType.TOOL_PROGRESS
    assert event.data["tool_name"] == "deal_review"
    assert event.data["percent"] == 100
    assert len(event.data["message"]) == 200
