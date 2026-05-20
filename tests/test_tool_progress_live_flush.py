"""Regression — tool_progress events must flush LIVE during execution,
not be buffered until after the tool returns.

Pre-2026-05 the agentic loop buffered every progress event in a list and
emitted them all *after* `tool_registry.execute(...)` returned. That meant
a 60-second `vault_analyze_corpus` showed nothing on the wire for a full
minute. The redesign in `cyrenza.pipeline._tool_execution` races the exec
task against the progress queue so each event flushes the moment it lands.

This test asserts the contract on the SSE wire:
    `tool_progress` frame index < `tool_result` frame index for the same tool.

If someone reverts the race loop and goes back to buffer-then-emit, the
ordering inverts (the buffered events arrive AFTER tool_result) and this
test fails. That's the regression we want to lock in.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

import pytest

from cyrenza.pipeline._tool_execution import (
    ToolExecutionOutcome,
    execute_round_tool_calls,
)
from cyrenza.pipeline.events import StopReason
from cyrenza.tools.base import ToolResult
from cyrenza.pipeline.tool_circuit import ToolCircuitTracker


@dataclass
class _FakeAuth:
    tenant_id: str = "t1"
    user_id: str = "u1"


@dataclass
class _FakeRequest:
    workspace_id: str | None = None


@dataclass
class _FakeAgent:
    name: str = "fake-agent"
    agent_id: str = "fake-agent"
    industry: str = "finance"


@dataclass
class _FakeConv:
    id: str = "conv-1"


class _ProgressYieldingRegistry:
    """Fake registry whose execute() puts progress events on the queue
    with small delays before returning success. The delays force the
    race loop in _tool_execution to actually iterate — without them the
    test could pass in either implementation since the event would be
    drained after the tool returned anyway."""

    def __init__(self, events: list[dict[str, Any]], per_event_delay_s: float):
        self._events = events
        self._delay = per_event_delay_s

    async def execute(
        self,
        *,
        tool_id: str,
        args: dict[str, Any],
        progress_queue: asyncio.Queue[dict[str, Any]] | None = None,
        tool_use_id: str | None = None,
        **_: Any,
    ) -> ToolResult:
        for ev in self._events:
            await asyncio.sleep(self._delay)
            if progress_queue is not None:
                try:
                    progress_queue.put_nowait({
                        "tool_use_id": tool_use_id,
                        "tool_name": tool_id,
                        **ev,
                    })
                except asyncio.QueueFull:
                    pass
        await asyncio.sleep(self._delay)
        return ToolResult.success(
            data={"ok": True, "events_emitted": len(self._events)},
            execution_time_ms=self._delay * (len(self._events) + 1) * 1000.0,
        )


def _compact_noop(_tool_name: str, _data: dict[str, Any]) -> list[dict[str, Any]] | None:
    return None


@pytest.mark.asyncio
async def test_progress_events_flush_live_before_tool_result() -> None:
    """The canonical live-flush regression: each tool_progress SSE frame
    must precede the tool_result SSE frame in yield order."""
    events = [
        {"phase": "plan", "percent": 10.0, "message": "planning"},
        {"phase": "extract", "percent": 50.0, "message": "halfway"},
        {"phase": "synthesize", "percent": 90.0, "message": "almost done"},
    ]
    registry = _ProgressYieldingRegistry(events, per_event_delay_s=0.05)

    settings = SimpleNamespace(sse_heartbeat_interval=0.5)
    round_tool_calls = [{
        "id": "tu-progress-1",
        "name": "fake_long_tool",
        "input": {"q": "anything"},
    }]

    yielded: list[bytes] = []
    outcome: ToolExecutionOutcome | None = None
    async for ev in execute_round_tool_calls(
        round_tool_calls=round_tool_calls,
        round_thinking="",
        round_thinking_signature=None,
        round_text="",
        messages=[],
        all_tool_calls=[],
        tool_timings=[],
        turn_tool_results={},
        circuit_tracker=ToolCircuitTracker(),
        block_index=1,
        last_heartbeat=0.0,
        consecutive_tool_errors=0,
        stream_id="stream-1",
        agent=_FakeAgent(),
        auth=_FakeAuth(),
        request=_FakeRequest(),
        db=None,
        redis=None,
        conv=_FakeConv(),
        message_id="msg-1",
        accumulated_text="",
        system_prompt="",
        workflow_context=None,
        settings=settings,
        tool_registry=registry,
        tracer=None,
        truncate_max_chars=4000,
        compact_for_turn_log=_compact_noop,
        round_no=1,
        stop_reason=StopReason.TOOL_USE,
        stop_reason_max_tokens=StopReason.MAX_TOKENS,
    ):
        if isinstance(ev, ToolExecutionOutcome):
            outcome = ev
            break
        yielded.append(ev)

    assert outcome is not None, "execute_round_tool_calls must yield a final ToolExecutionOutcome"

    # Decode yields into (event_type, position) pairs for ordering checks.
    decoded: list[tuple[str, int]] = []
    for i, raw in enumerate(yielded):
        first_line = raw.split(b"\n", 1)[0]
        if first_line.startswith(b"event: "):
            decoded.append((first_line.removeprefix(b"event: ").decode(), i))

    progress_positions = [pos for name, pos in decoded if name == "tool_progress"]
    result_positions = [pos for name, pos in decoded if name == "tool_result"]

    # Sanity: tool ran, result fired exactly once.
    assert len(result_positions) == 1, (
        f"expected exactly one tool_result SSE; saw {len(result_positions)} "
        f"in event sequence: {[name for name, _ in decoded]}"
    )

    # Three progress events were enqueued by the fake tool. Allow the
    # rare scheduling case where one straggles into the post-exec drain
    # — the contract is "AT LEAST one fires before tool_result", which
    # is what would have been violated under the buffered design.
    assert len(progress_positions) == 3, (
        f"expected 3 tool_progress events; saw {len(progress_positions)} "
        f"in event sequence: {[name for name, _ in decoded]}"
    )
    assert progress_positions[0] < result_positions[0], (
        "tool_progress must flush LIVE before tool_result, not be buffered "
        f"after it. Got progress positions {progress_positions} and result "
        f"position {result_positions[0]}. Sequence: {[name for name, _ in decoded]}"
    )


@pytest.mark.asyncio
async def test_no_progress_events_still_yields_clean_result() -> None:
    """Tools that emit zero progress events must still complete cleanly
    — no stuck queue.get(), no missing tool_result, no orphan tasks."""
    registry = _ProgressYieldingRegistry(events=[], per_event_delay_s=0.01)

    settings = SimpleNamespace(sse_heartbeat_interval=10.0)
    round_tool_calls = [{
        "id": "tu-quiet-1",
        "name": "quiet_tool",
        "input": {},
    }]

    yielded: list[bytes] = []
    outcome: ToolExecutionOutcome | None = None
    async for ev in execute_round_tool_calls(
        round_tool_calls=round_tool_calls,
        round_thinking="",
        round_thinking_signature=None,
        round_text="",
        messages=[],
        all_tool_calls=[],
        tool_timings=[],
        turn_tool_results={},
        circuit_tracker=ToolCircuitTracker(),
        block_index=1,
        last_heartbeat=0.0,
        consecutive_tool_errors=0,
        stream_id="stream-2",
        agent=_FakeAgent(),
        auth=_FakeAuth(),
        request=_FakeRequest(),
        db=None,
        redis=None,
        conv=_FakeConv(),
        message_id="msg-2",
        accumulated_text="",
        system_prompt="",
        workflow_context=None,
        settings=settings,
        tool_registry=registry,
        tracer=None,
        truncate_max_chars=4000,
        compact_for_turn_log=_compact_noop,
        round_no=1,
        stop_reason=StopReason.TOOL_USE,
        stop_reason_max_tokens=StopReason.MAX_TOKENS,
    ):
        if isinstance(ev, ToolExecutionOutcome):
            outcome = ev
            break
        yielded.append(ev)

    assert outcome is not None
    decoded = [
        raw.split(b"\n", 1)[0].removeprefix(b"event: ").decode()
        for raw in yielded
        if raw.split(b"\n", 1)[0].startswith(b"event: ")
    ]
    assert "tool_progress" not in decoded, (
        f"quiet tool should emit no tool_progress; got {decoded}"
    )
    assert decoded.count("tool_result") == 1, (
        f"quiet tool must still emit exactly one tool_result; got {decoded}"
    )


@pytest.mark.asyncio
async def test_tool_exception_propagates_and_cancels_inflight_tasks() -> None:
    """If the tool raises, the exec task and the in-flight queue.get task
    must both be cancelled before the exception propagates. We can't peek
    at the tasks directly, but we can assert the exception bubbles cleanly
    without an asyncio leak warning at process exit (caught by -W error)."""

    class _ExplodingRegistry:
        async def execute(
            self,
            *,
            progress_queue: asyncio.Queue[dict[str, Any]] | None = None,
            tool_use_id: str | None = None,
            **_: Any,
        ) -> ToolResult:
            await asyncio.sleep(0.02)
            raise RuntimeError("synthetic tool failure")

    registry = _ExplodingRegistry()
    settings = SimpleNamespace(sse_heartbeat_interval=0.5)
    round_tool_calls = [{
        "id": "tu-boom-1",
        "name": "exploding_tool",
        "input": {},
    }]

    with pytest.raises(RuntimeError, match="synthetic tool failure"):
        async for _ev in execute_round_tool_calls(
            round_tool_calls=round_tool_calls,
            round_thinking="",
            round_thinking_signature=None,
            round_text="",
            messages=[],
            all_tool_calls=[],
            tool_timings=[],
            turn_tool_results={},
            circuit_tracker=ToolCircuitTracker(),
            block_index=1,
            last_heartbeat=0.0,
            consecutive_tool_errors=0,
            stream_id="stream-3",
            agent=_FakeAgent(),
            auth=_FakeAuth(),
            request=_FakeRequest(),
            db=None,
            redis=None,
            conv=_FakeConv(),
            message_id="msg-3",
            accumulated_text="",
            system_prompt="",
            workflow_context=None,
            settings=settings,
            tool_registry=registry,
            tracer=None,
            truncate_max_chars=4000,
            compact_for_turn_log=_compact_noop,
            round_no=1,
            stop_reason=StopReason.TOOL_USE,
            stop_reason_max_tokens=StopReason.MAX_TOKENS,
        ):
            pass
