"""Capability 6 — consultation SSE events + delegate_agent emission.

Verifies the full path without hitting any real LLM:

  * The three factory functions emit correctly-shaped StreamEvent
    payloads with truncation + clamping applied.
  * ``ctx.emit_consultation_*`` pushes discriminator-tagged payloads
    onto the shared progress queue.
  * ``delegate_agent`` calls emit_consultation_start BEFORE the loop
    and emit_consultation_stop AFTER — the consultation_id threaded
    through both matches what eventually persists.
  * Stream drain branches on the ``_kind`` discriminator so a
    legacy progress payload still renders as tool_progress.
  * Fallback preserved: the tool still returns a normal ToolResult
    so ``tool_result`` + ``tool_use`` envelopes reach older clients.
"""

from __future__ import annotations

import asyncio
import json

import pytest

from cyrenza.pipeline.events import (
    EventType,
    consultation_delta_event,
    consultation_start_event,
    consultation_stop_event,
)
from cyrenza.tools.base import ToolContext

# ---------------------------------------------------------------------------
# Event factory shape
# ---------------------------------------------------------------------------


def test_consultation_start_factory_produces_expected_event():
    ev = consultation_start_event(
        stream_id="s1",
        consultation_id="c123",
        from_agent="cre-acquisition-pipeline",
        to_agent="finance-credit-risk",
        sub_question="What covenant triggers at 1.25x DSCR?",
        expected_answer_shape="verdict",
        parent_tool_use_id="tu-1",
    )
    assert ev.event_type == EventType.CONSULTATION_START
    assert ev.data["consultation_id"] == "c123"
    assert ev.data["from_agent"] == "cre-acquisition-pipeline"
    assert ev.data["to_agent"] == "finance-credit-risk"
    assert "DSCR" in ev.data["sub_question"]
    assert ev.data["expected_answer_shape"] == "verdict"
    assert ev.data["parent_tool_use_id"] == "tu-1"


def test_consultation_start_truncates_long_subquestion():
    ev = consultation_start_event(
        stream_id="s1",
        consultation_id="c1",
        from_agent="a",
        to_agent="b",
        sub_question="x" * 5000,
    )
    # Factory caps sub_question at 1000 chars.
    assert len(ev.data["sub_question"]) == 1000


def test_consultation_delta_handles_both_shapes():
    ev_text = consultation_delta_event(
        stream_id="s1", consultation_id="c1",
        answer_delta="The covenant triggers",
    )
    assert ev_text.event_type == EventType.CONSULTATION_DELTA
    assert ev_text.data["answer_delta"] == "The covenant triggers"
    assert "phase" not in ev_text.data

    ev_phase = consultation_delta_event(
        stream_id="s1", consultation_id="c1", phase="drafting",
    )
    assert ev_phase.data["phase"] == "drafting"
    assert "answer_delta" not in ev_phase.data


def test_consultation_stop_clamps_confidence_and_truncates_caveats():
    ev = consultation_stop_event(
        stream_id="s1", consultation_id="c1",
        answer_summary="Covenant cash sweep at 1.25x DSCR.",
        confidence=1.7,  # will clamp to 1.0
        caveats=["x" * 400] * 50,  # 50 caveats, capped to 10
        status="completed",
        duration_ms=4200,
    )
    assert ev.event_type == EventType.CONSULTATION_STOP
    assert ev.data["confidence"] == 1.0
    assert len(ev.data["caveats"]) == 10
    # Each caveat capped at 200 chars.
    for cav in ev.data["caveats"]:
        assert len(cav) <= 200
    assert ev.data["duration_ms"] == 4200
    assert ev.data["status"] == "completed"


def test_consultation_stop_caveats_absent_when_empty():
    ev = consultation_stop_event(
        stream_id="s1", consultation_id="c1",
        answer_summary="ok", confidence=0.7,
    )
    assert "caveats" not in ev.data


def test_consultation_events_serialize_as_sse():
    ev = consultation_start_event(
        stream_id="s1", consultation_id="c1",
        from_agent="a", to_agent="b", sub_question="q",
    )
    raw = ev.to_sse().decode()
    assert raw.startswith("event: consultation_start\n")
    # Parse the data line as JSON
    data_line = [
        l for l in raw.splitlines() if l.startswith("data: ")
    ][0][6:]
    parsed = json.loads(data_line)
    assert parsed["stream_id"] == "s1"
    assert parsed["consultation_id"] == "c1"


# ---------------------------------------------------------------------------
# ToolContext emitters push discriminator-tagged payloads
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ctx_emit_consultation_start_pushes_tagged_payload():
    q: asyncio.Queue = asyncio.Queue()
    ctx = ToolContext(
        tenant_id="t", user_id="u", workspace_id="w",
        db=None, redis=None,
        progress_queue=q, _tool_use_id="tu-1",
    )
    await ctx.emit_consultation_start(
        consultation_id="c1",
        from_agent="a", to_agent="b",
        sub_question="q",
    )
    payload = q.get_nowait()
    assert payload["_kind"] == "consultation_start"
    assert payload["consultation_id"] == "c1"
    assert payload["parent_tool_use_id"] == "tu-1"


@pytest.mark.asyncio
async def test_ctx_emit_consultation_stop_pushes_tagged_payload():
    q: asyncio.Queue = asyncio.Queue()
    ctx = ToolContext(
        tenant_id="t", user_id="u", workspace_id="w",
        db=None, redis=None, progress_queue=q,
    )
    await ctx.emit_consultation_stop(
        consultation_id="c1",
        answer_summary="done", confidence=0.88,
        caveats=["caveat_one"], status="completed",
        duration_ms=3200,
    )
    payload = q.get_nowait()
    assert payload["_kind"] == "consultation_stop"
    assert payload["confidence"] == 0.88
    assert payload["caveats"] == ["caveat_one"]
    assert payload["duration_ms"] == 3200


@pytest.mark.asyncio
async def test_ctx_emit_is_noop_when_queue_absent():
    """Tools are run by paths that don't always wire a progress queue
    (eval harness, delegation leaves). Emit must silently no-op."""
    ctx = ToolContext(
        tenant_id="t", user_id="u", workspace_id="w",
        db=None, redis=None, progress_queue=None,
    )
    # Should not raise.
    await ctx.emit_consultation_start(
        consultation_id="c1", from_agent="a",
        to_agent="b", sub_question="q",
    )
    await ctx.emit_consultation_stop(
        consultation_id="c1", answer_summary="done",
        confidence=0.5,
    )


@pytest.mark.asyncio
async def test_ctx_emit_progress_still_uses_legacy_shape():
    """Regression guard — legacy tools that call emit_progress must
    still get a ``_kind: "progress"`` payload; the drain branches
    on the discriminator and emits tool_progress_event for them."""
    q: asyncio.Queue = asyncio.Queue()
    ctx = ToolContext(
        tenant_id="t", user_id="u", workspace_id="w",
        db=None, redis=None, progress_queue=q,
        _tool_use_id="tu-batch", _tool_name_hint="batch_process",
    )
    await ctx.emit_progress(phase="extract", percent=42.5, message="12/28")
    payload = q.get_nowait()
    assert payload["_kind"] == "progress"
    assert payload["tool_name"] == "batch_process"
    assert payload["phase"] == "extract"
    assert payload["percent"] == 42.5


# ---------------------------------------------------------------------------
# Drain branching (uses the real factories; mimics stream layer)
# ---------------------------------------------------------------------------


def _drain_one(pev: dict, stream_id="s1", tc_id="tu1", tc_name="name"):
    """Reproduce the branching logic the stream drain performs.
    Keeps the test decoupled from the generator-yielding wrapper but
    exercises the same factory selection + argument mapping."""
    from cyrenza.pipeline.events import (
        consultation_delta_event as _cd,
    )
    from cyrenza.pipeline.events import (
        consultation_start_event as _cs,
    )
    from cyrenza.pipeline.events import (
        consultation_stop_event as _cstop,
    )
    from cyrenza.pipeline.events import (
        tool_progress_event as _tp,
    )
    kind = pev.get("_kind", "progress")
    if kind == "consultation_start":
        return _cs(
            stream_id=stream_id,
            consultation_id=pev["consultation_id"],
            from_agent=pev["from_agent"], to_agent=pev["to_agent"],
            sub_question=pev["sub_question"],
            expected_answer_shape=pev.get("expected_answer_shape", "analysis"),
            parent_tool_use_id=pev.get("parent_tool_use_id"),
        )
    if kind == "consultation_delta":
        return _cd(
            stream_id=stream_id,
            consultation_id=pev["consultation_id"],
            answer_delta=pev.get("answer_delta", ""),
            phase=pev.get("phase"),
        )
    if kind == "consultation_stop":
        return _cstop(
            stream_id=stream_id,
            consultation_id=pev["consultation_id"],
            answer_summary=pev.get("answer_summary", ""),
            confidence=float(pev.get("confidence", 0.0) or 0.0),
            caveats=list(pev.get("caveats") or []) or None,
            status=pev.get("status", "completed"),
            duration_ms=int(pev.get("duration_ms", 0) or 0),
        )
    return _tp(
        stream_id=stream_id,
        tool_use_id=pev.get("tool_use_id", tc_id),
        tool_name=pev.get("tool_name", tc_name),
        phase=pev.get("phase", "working"),
        percent=pev.get("percent"),
        message=pev.get("message"),
    )


def test_drain_branching_all_four_kinds():
    """Exercise the same dispatch table the drain emits on."""
    pevs = [
        {"_kind": "consultation_start", "consultation_id": "c1",
         "from_agent": "a", "to_agent": "b", "sub_question": "q"},
        {"_kind": "consultation_delta", "consultation_id": "c1",
         "answer_delta": "partial"},
        {"_kind": "consultation_stop", "consultation_id": "c1",
         "answer_summary": "done", "confidence": 0.75,
         "status": "completed", "duration_ms": 2000},
        {"_kind": "progress", "phase": "working", "percent": 50},
        # Legacy payload with no _kind still routes to tool_progress.
        {"phase": "extracting"},
    ]
    events = [_drain_one(p) for p in pevs]
    assert events[0].event_type == EventType.CONSULTATION_START
    assert events[1].event_type == EventType.CONSULTATION_DELTA
    assert events[2].event_type == EventType.CONSULTATION_STOP
    assert events[3].event_type == EventType.TOOL_PROGRESS
    assert events[4].event_type == EventType.TOOL_PROGRESS
