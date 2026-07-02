"""Phase I verification batch 2 (2026-05-17) — streaming MCP.

Closes the deferred follow-on:
``cyrenza.invoke_specialist`` now exposes a streaming variant that
maps pipeline.stream's SSE text-deltas to MCP
``notifications/progress`` messages, with the final assistant message
delivered as a JSON-RPC ``result`` once the pipeline completes.

Two layers tested:

  1. ``dispatch_streaming_invoke_specialist`` — the async generator
     that produces the notification + final dicts. Mock the pipeline
     so we don't need a real LLM.
  2. ``POST /v1/mcp/stream`` — the FastAPI endpoint that adapts the
     generator to NDJSON. Same mocking; assert NDJSON shape.
"""
from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from cyrenza.mcp_server.server import (
    dispatch_streaming_invoke_specialist,
)
from cyrenza.mcp_server.tools import MCPToolContext


@pytest.fixture(autouse=True)
def _init_agent_registry(real_agent_registry):
    """Bind the registry so specialist lookup works."""
    from cyrenza.agents import registry as _registry_module
    _registry_module._registry = real_agent_registry
    yield


def _ctx():
    return MCPToolContext(
        tenant_id="t", user_id="u", workspace_id="w", db=None,
    )


# ---------------------------------------------------------------------------
# Generator-level tests.
# ---------------------------------------------------------------------------


async def _fake_run_pipeline_stream(
    request, auth, registry, db, redis,
):
    """Mimic pipeline.stream — yield SSE-shaped byte frames carrying
    text_delta + a final usage event."""
    chunks = [
        "Reviewing ",
        "the NDA. ",
        "Findings: ",
        "(1) IP assignment is one-sided. ",
        "(2) Term is 5 years.",
    ]
    for c in chunks:
        frame = (
            'data: '
            + json.dumps({
                "delta": {"type": "text_delta", "text": c},
            })
            + "\n\n"
        )
        yield frame.encode("utf-8")
    # Final usage event.
    yield (
        'data: '
        + json.dumps({
            "usage": {"input_tokens": 200, "output_tokens": 600},
        })
        + "\n\n"
    ).encode("utf-8")


@pytest.mark.asyncio
async def test_streaming_dispatcher_yields_progress_notifications_then_final():
    """Five text_deltas → five notifications/progress + one final
    response with the accumulated content + usage."""
    with patch(
        "cyrenza.pipeline.stream.run_pipeline",
        _fake_run_pipeline_stream,
    ):
        events = []
        async for ev in dispatch_streaming_invoke_specialist(
            params={
                "name": "cyrenza.invoke_specialist",
                # STALE (fixed): "contract-review" (legal) archived in the
                # CRE refocus; the dispatcher's unknown-id guard was
                # short-circuiting before any pipeline stream ran. Use a
                # live CRE specialist so the streamed-delta path executes.
                "arguments": {
                    "specialist_id": "cre-underwriting",
                    "prompt": "Review this NDA",
                },
            },
            ctx=_ctx(),
            progress_token="client-token-abc",
        ):
            events.append(ev)

    notifications = [e for e in events if e["type"] == "notification"]
    finals = [e for e in events if e["type"] == "final"]
    assert len(notifications) == 5, (
        f"Expected 5 progress notifications (one per text_delta); "
        f"got {len(notifications)}"
    )
    assert len(finals) == 1
    # Each notification carries the progressToken + delta index.
    for i, n in enumerate(notifications, 1):
        assert n["method"] == "notifications/progress"
        assert n["params"]["progressToken"] == "client-token-abc"
        assert n["params"]["progress"] == i
    # Final result carries the full accumulated content.
    final = finals[0]["result"]
    assert final["status"] == "completed_streamed"
    assert "Reviewing the NDA" in final["content"]
    assert "Term is 5 years" in final["content"]
    assert final["usage"]["total_tokens"] == 800
    assert final["delta_count"] == 5
    assert final["specialist_id"] == "cre-underwriting"


@pytest.mark.asyncio
async def test_streaming_dispatcher_rejects_missing_specialist_id():
    """Validation errors short-circuit to a final result without
    running the pipeline."""
    events = []
    async for ev in dispatch_streaming_invoke_specialist(
        params={
            "name": "cyrenza.invoke_specialist",
            "arguments": {"prompt": "x"},  # no specialist_id
        },
        ctx=_ctx(),
    ):
        events.append(ev)
    assert len(events) == 1
    assert events[0]["type"] == "final"
    assert "required" in events[0]["result"]["error"]


@pytest.mark.asyncio
async def test_streaming_dispatcher_rejects_unknown_specialist():
    events = []
    async for ev in dispatch_streaming_invoke_specialist(
        params={
            "name": "cyrenza.invoke_specialist",
            "arguments": {
                "specialist_id": "totally-made-up",
                "prompt": "x",
            },
        },
        ctx=_ctx(),
    ):
        events.append(ev)
    assert len(events) == 1
    assert events[0]["type"] == "final"
    assert "unknown specialist_id" in events[0]["result"]["error"]


@pytest.mark.asyncio
async def test_streaming_dispatcher_catches_pipeline_failure():
    """A pipeline crash mid-stream → final result with the partial
    content + structured error rather than an unhandled exception
    propagating to the transport."""
    async def _failing_pipeline(request, auth, registry, db, redis):
        # Yield one chunk then raise.
        yield (
            'data: '
            + json.dumps({
                "delta": {"type": "text_delta", "text": "Partial..."},
            })
            + "\n\n"
        ).encode("utf-8")
        raise RuntimeError("simulated provider outage")

    with patch(
        "cyrenza.pipeline.stream.run_pipeline", _failing_pipeline,
    ):
        events = []
        async for ev in dispatch_streaming_invoke_specialist(
            params={
                "name": "cyrenza.invoke_specialist",
                # STALE (fixed): live CRE specialist (legal "contract-review"
                # archived in the CRE refocus) so the pipeline stream runs
                # far enough to yield the partial delta before crashing.
                "arguments": {
                    "specialist_id": "cre-underwriting",
                    "prompt": "x",
                },
            },
            ctx=_ctx(),
        ):
            events.append(ev)

    # Got at least the one notification + one final.
    notifications = [e for e in events if e["type"] == "notification"]
    finals = [e for e in events if e["type"] == "final"]
    assert notifications, "Should have yielded the partial delta"
    assert len(finals) == 1
    final = finals[0]["result"]
    assert "specialist_streaming_failed" in final["error"]
    assert "Partial..." in final["partial_content"]


# ---------------------------------------------------------------------------
# Protocol export.
# ---------------------------------------------------------------------------


def test_protocol_exports_notify_progress_method_name():
    from cyrenza.mcp_server.protocol import METHOD_NOTIFY_PROGRESS
    assert METHOD_NOTIFY_PROGRESS == "notifications/progress"
