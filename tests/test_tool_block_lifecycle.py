"""SSE wire ordering — every content block index must close exactly once,
and tool execution events must arrive WITHIN the block's open window.

Pre-2026-05 the agentic loop emitted ``content_block_stop`` twice for
each tool block: once when the LLM finished declaring the call (no
metadata) and again after the tool ran (with success/duration metadata).
Between those two stops, the FE saw ``tool_executing`` /
``tool_progress`` / ``tool_result`` events arriving for an
already-closed block — which scrambled the working-log render and
sometimes caused tool cards to appear interleaved with the next round's
text deltas.

The fix: tool_use blocks defer their close to ``_tool_execution.py``,
which emits a single ``content_block_stop`` with metadata after the
tool actually runs. Text and thinking blocks still close as soon as
the LLM declares them done.

This file locks the invariant.
"""
from __future__ import annotations

import json
from collections import Counter

import pytest

from cyrenza.pipeline._tool_execution import (
    ToolExecutionOutcome,
    execute_round_tool_calls,
)
from cyrenza.pipeline.events import StopReason
from cyrenza.pipeline.tool_circuit import ToolCircuitTracker
from cyrenza.tools.base import ToolResult


def _decode(blob: bytes) -> tuple[str, dict]:
    """Pull (event_type, data_payload) out of an SSE frame."""
    lines = blob.decode().splitlines()
    event_type = ""
    data = {}
    for line in lines:
        if line.startswith("event: "):
            event_type = line.removeprefix("event: ")
        elif line.startswith("data: "):
            data = json.loads(line.removeprefix("data: "))
    return event_type, data


class _SuccessRegistry:
    async def execute(self, *, tool_id: str, tool_use_id: str | None = None,
                       progress_queue=None, **_) -> ToolResult:
        return ToolResult.success(data={"ok": True}, execution_time_ms=12.3)


class _ErrorRegistry:
    async def execute(self, *, tool_id: str, tool_use_id: str | None = None,
                       progress_queue=None, **_) -> ToolResult:
        return ToolResult.error("boom", code="upstream", execution_time_ms=4.5)


class _ConversationIdRegistry:
    def __init__(self) -> None:
        self.conversation_id: str | None = None

    async def execute(self, *, conversation_id: str | None = None, **_) -> ToolResult:
        self.conversation_id = conversation_id
        return ToolResult.success(data={"ok": True})


class _VaultContextRegistry:
    def __init__(self) -> None:
        self.vault_file_ids: list[str] = []

    async def execute(self, *, vault_file_ids=None, **_) -> ToolResult:
        self.vault_file_ids = list(vault_file_ids or [])
        return ToolResult.success(data={"ok": True})


class _ExpiredConversation:
    @property
    def id(self):
        raise AssertionError("expired ConversationRow must not be accessed")


def _stub_args() -> dict:
    return {
        "round_thinking": "",
        "round_thinking_signature": None,
        "round_text": "",
        "messages": [],
        "all_tool_calls": [],
        "tool_timings": [],
        "turn_tool_results": {},
        "circuit_tracker": ToolCircuitTracker(),
        "block_index": 5,  # the LLM stream advanced through prior blocks; tool block index = 4
        "last_heartbeat": 0.0,
        "consecutive_tool_errors": 0,
        "stream_id": "stream-x",
        "agent": type("A", (), {"name": "a", "agent_id": "a", "industry": "finance"})(),
        "auth": type("U", (), {"tenant_id": "t1", "user_id": "u1"})(),
        "request": type("R", (), {"workspace_id": None})(),
        "db": None,
        "redis": None,
        "conv": type("C", (), {"id": "c1"})(),
        "message_id": "m1",
        "accumulated_text": "",
        "system_prompt": "",
        "settings": type("S", (), {"sse_heartbeat_interval": 5.0})(),
        "tracer": None,
        "truncate_max_chars": 4000,
        "compact_for_turn_log": lambda *_a, **_kw: None,
        "round_no": 1,
        "stop_reason": StopReason.TOOL_USE,
        "stop_reason_max_tokens": StopReason.MAX_TOKENS,
    }


@pytest.mark.asyncio
async def test_executor_emits_exactly_one_close_per_tool_block() -> None:
    """The executor must emit exactly one content_block_stop per tool
    call — no more (would duplicate) and no less (would leak open block)."""
    yielded: list[bytes] = []
    async for ev in execute_round_tool_calls(
        round_tool_calls=[{
            "id": "tu1", "name": "market_data", "input": {"action": "search", "query": "x"},
        }],
        tool_registry=_SuccessRegistry(),
        **_stub_args(),
    ):
        if isinstance(ev, ToolExecutionOutcome):
            break
        yielded.append(ev)

    types = Counter(_decode(b)[0] for b in yielded)
    assert types["content_block_stop"] == 1, (
        f"executor must emit exactly one content_block_stop per tool call; "
        f"saw {types['content_block_stop']} (full counts: {dict(types)})"
    )


@pytest.mark.asyncio
async def test_executor_uses_stable_conversation_id_after_domain_commit() -> None:
    """Tool rounds must not read an ORM Conversation row after a domain tool
    has committed and potentially expired it."""
    registry = _ConversationIdRegistry()
    args = _stub_args()
    args["conv"] = _ExpiredConversation()
    args["conversation_id"] = "stable-conversation-id"

    async for event in execute_round_tool_calls(
        round_tool_calls=[{
            "id": "tu-stable-conversation",
            "name": "professional_production",
            "input": {"action": "create"},
        }],
        tool_registry=registry,
        **args,
    ):
        if isinstance(event, ToolExecutionOutcome):
            break

    assert registry.conversation_id == "stable-conversation-id"


@pytest.mark.asyncio
async def test_executor_threads_resolved_instruction_files_to_domain_tools() -> None:
    """Folder expansion and direct attachments must survive the SSE boundary."""
    registry = _VaultContextRegistry()
    async for ev in execute_round_tool_calls(
        round_tool_calls=[{
            "id": "tu-files",
            "name": "tabular",
            "input": {"action": "create"},
        }],
        tool_registry=registry,
        attached_vault_file_ids=["file-a", "file-b"],
        **_stub_args(),
    ):
        if isinstance(ev, ToolExecutionOutcome):
            break

    assert registry.vault_file_ids == ["file-a", "file-b"]


@pytest.mark.asyncio
async def test_tool_close_carries_metadata() -> None:
    """The single content_block_stop must carry tool_name + success +
    execution_time_ms. The FE branches on these for the success/error
    badge and the duration label."""
    yielded: list[bytes] = []
    async for ev in execute_round_tool_calls(
        round_tool_calls=[{
            "id": "tu2", "name": "vault_evidence", "input": {"action": "search", "query": "x"},
        }],
        tool_registry=_SuccessRegistry(),
        **_stub_args(),
    ):
        if isinstance(ev, ToolExecutionOutcome):
            break
        yielded.append(ev)

    stops = [
        _decode(b)[1] for b in yielded
        if _decode(b)[0] == "content_block_stop"
    ]
    assert len(stops) == 1
    meta = stops[0].get("metadata", {})
    assert meta.get("tool_name") == "vault_evidence"
    assert meta.get("success") is True
    assert meta.get("execution_time_ms") == 12.3


@pytest.mark.asyncio
async def test_tool_failure_emits_close_with_success_false() -> None:
    """An error result must still produce exactly one close — with
    success=False — so the FE can flip the bullet to the failed state
    without waiting for any additional event."""
    yielded: list[bytes] = []
    async for ev in execute_round_tool_calls(
        round_tool_calls=[{
            "id": "tu3", "name": "vault_evidence", "input": {"action": "search", "query": "x"},
        }],
        tool_registry=_ErrorRegistry(),
        **_stub_args(),
    ):
        if isinstance(ev, ToolExecutionOutcome):
            break
        yielded.append(ev)

    stops = [
        _decode(b)[1] for b in yielded
        if _decode(b)[0] == "content_block_stop"
    ]
    assert len(stops) == 1
    assert stops[0]["metadata"]["success"] is False


@pytest.mark.asyncio
async def test_tool_events_precede_block_close() -> None:
    """tool_executing → tool_result → content_block_stop is the canonical
    order. If close came first, FE would have flushed the block before
    the result arrived (the bug we just fixed)."""
    yielded: list[bytes] = []
    async for ev in execute_round_tool_calls(
        round_tool_calls=[{
            "id": "tu4", "name": "vault_evidence", "input": {"action": "search", "query": "x"},
        }],
        tool_registry=_SuccessRegistry(),
        **_stub_args(),
    ):
        if isinstance(ev, ToolExecutionOutcome):
            break
        yielded.append(ev)

    sequence = [_decode(b)[0] for b in yielded]

    # Find positions of the relevant events.
    executing_idx = sequence.index("tool_executing")
    result_idx = sequence.index("tool_result")
    stop_idx = sequence.index("content_block_stop")

    assert executing_idx < result_idx < stop_idx, (
        f"expected tool_executing → tool_result → content_block_stop; "
        f"got order {sequence}"
    )


@pytest.mark.asyncio
async def test_two_tool_calls_each_get_one_close() -> None:
    """Two tool calls in one round must produce exactly two
    content_block_stop events — one per tool, in order."""
    yielded: list[bytes] = []
    async for ev in execute_round_tool_calls(
        round_tool_calls=[
            {"id": "tu5", "name": "market_data", "input": {"action": "search", "query": "a"}},
            {"id": "tu6", "name": "vault_evidence", "input": {"action": "search", "query": "b"}},
        ],
        tool_registry=_SuccessRegistry(),
        **_stub_args(),
    ):
        if isinstance(ev, ToolExecutionOutcome):
            break
        yielded.append(ev)

    stops = [
        _decode(b)[1] for b in yielded
        if _decode(b)[0] == "content_block_stop"
    ]
    assert len(stops) == 2, (
        f"two tool calls must produce two content_block_stops; got {len(stops)}"
    )
    assert stops[0]["metadata"]["tool_name"] == "market_data"
    assert stops[1]["metadata"]["tool_name"] == "vault_evidence"
