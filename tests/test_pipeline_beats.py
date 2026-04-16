"""Pipeline beats — PR-tier "does Cyrenza basically work?" smoke tests.

Phase A6. These run on every PR without requiring an API key or real
model calls. They mock the LLM at the provider boundary so the
*pipeline* (SSE contract, agentic loop, tool execution, artifact
emission, stop-reason) is exercised end-to-end deterministically.

The sibling suite at ``tests/quality_beats/`` exercises real-model
quality and is opt-in via ``pytest -m quality_beats`` +
``CYRENZA_RUN_QUALITY_BEATS=1``. That suite runs nightly, not per-PR.

The bellwether of bellwethers is :func:`test_cma_produces_artifact` —
the residential-RE CMA flow. It's the reference test that CLAUDE.md
describes as "the benchmark for does Cyrenza work?". If this fails,
something fundamental to the agentic loop has regressed.
"""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.models import ChatRequest
from cyrenza.pipeline.stream import run_pipeline
from cyrenza.llm.providers import BlockStart, BlockDelta, BlockStop, MessageEnd
from cyrenza.llm.registry import get_model


# ---------------------------------------------------------------------------
# Mock provider helpers — mirror the pattern in test_pipeline.py so anyone
# reading either file sees the same shape.
# ---------------------------------------------------------------------------


async def _make_provider_events(text: str, tool_calls: list[dict] | None = None):
    """Yield provider events matching the real provider contract."""
    yield BlockStart(block_type="text", block_id="block_0")
    for i in range(0, len(text), 24):
        yield BlockDelta(delta_type="text_delta", text=text[i:i + 24])
    yield BlockStop()
    for tc in (tool_calls or []):
        yield BlockStart(
            block_type="tool_use", block_id=tc["id"], tool_name=tc["name"],
        )
        yield BlockDelta(
            delta_type="input_json_delta", partial_json=json.dumps(tc["input"]),
        )
        yield BlockStop()
    yield MessageEnd(
        stop_reason=("tool_use" if tool_calls else "end_turn"),
        input_tokens=180, output_tokens=70,
    )


def _parse_sse_events(sse_strings: list[str | bytes]) -> list[dict]:
    events: list[dict] = []
    for sse in sse_strings:
        text = sse.decode() if isinstance(sse, bytes) else sse
        for block in text.strip().split("\n\n"):
            event: dict = {}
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


# ---------------------------------------------------------------------------
# The bellwether — referenced by name in CLAUDE.md.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cma_produces_artifact(
    agent_registry, db_session, mock_redis, auth_context,
):
    """The Sea Point CMA test — reference for "does Cyrenza basically work?".

    Verifies the end-to-end pipeline flow for a typical deliverable
    request:

      1. User asks for a CMA on a specific property.
      2. Model streams a brief intro (visible text).
      3. Model calls ``create_artifact`` with table data (CMA shape).
      4. Pipeline executes the tool, persists the artifact, emits an
         artifact content-block (start + delta + stop) with
         ``artifact_id`` and ``download_url``.
      5. Model streams a final summary referencing the artifact.
      6. ``message_stop`` emitted with ``end_turn`` stop reason.

    Mocked at the provider boundary — zero LLM cost, fully
    deterministic. Runs on every PR. If this breaks, the fix is a
    blocker before any other work ships.
    """
    request = ChatRequest(
        message=(
            "Produce a comparative market analysis (CMA) for a "
            "3-bedroom, 95sqm apartment in Sea Point, Cape Town — "
            "8th floor, partial sea view, built 2012, two bathrooms, "
            "one parking bay, levies R4,200/month."
        ),
        workspace_id="test-ws",
        agent_id="test-analyst",
    )

    model = get_model("claude-sonnet-4-6")
    call_count = 0

    async def multi_round_mock(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _make_provider_events(
                "I'll produce a Sea Point CMA comparing 6 recent sales "
                "and recommending a listing price range.",
                tool_calls=[{
                    "id": "tool_cma_1",
                    "name": "create_artifact",
                    "input": {
                        "title": "Sea Point CMA — 95sqm 3BR",
                        "format": "csv",
                        "table_data": {
                            "headers": [
                                "Comp", "Size sqm", "Sale Price",
                                "R/sqm", "Adjusted",
                            ],
                            "rows": [
                                ["1", "92", "R3,450,000", "R37,500", "R3,520,000"],
                                ["2", "98", "R3,720,000", "R37,959", "R3,650,000"],
                                ["3", "88", "R3,300,000", "R37,500", "R3,570,000"],
                            ],
                        },
                    },
                }],
            ), model, "anthropic"
        return _make_provider_events(
            "Listing price recommendation: R3,520,000 – R3,680,000, "
            "anchored on the per-sqm adjusted mid-range of the 3 most "
            "recent comparable sales."
        ), model, "anthropic"

    with patch(
        "cyrenza.pipeline.stream.stream_with_fallback",
        side_effect=multi_round_mock,
    ):
        with patch(
            "cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock,
        ):
            with patch(
                "cyrenza.vault.storage.store_artifact",
                new_callable=AsyncMock,
            ) as mock_store:
                mock_store.return_value = (
                    "artifacts/test/sea_point_cma.csv",
                    "/v1/artifacts/art-cma-001/download",
                )
                events: list[bytes] = []
                async for sse in run_pipeline(
                    request=request,
                    auth=auth_context,
                    registry=agent_registry,
                    db=db_session,
                    redis=mock_redis,
                ):
                    events.append(sse)

    parsed = _parse_sse_events(events)
    event_types = [e["event"] for e in parsed]

    # --- SSE contract: the Anthropic content-block model -----------------
    assert "message_start" in event_types, "missing message_start"
    assert "content_block_start" in event_types, "missing content_block_start"
    assert "content_block_delta" in event_types, "missing content_block_delta"
    assert "content_block_stop" in event_types, "missing content_block_stop"
    assert "message_delta" in event_types, "missing message_delta"
    assert "message_stop" in event_types, "missing message_stop"

    # --- Visible text streamed (not swallowed by thinking) ---------------
    text_deltas = [
        e["data"]["delta"]["text"]
        for e in parsed
        if e["event"] == "content_block_delta"
        and e["data"].get("delta", {}).get("type") == "text_delta"
    ]
    full_text = "".join(text_deltas)
    assert full_text, "no visible text streamed to the client"
    assert "CMA" in full_text or "listing" in full_text.lower(), (
        "visible text must reference the deliverable vocabulary"
    )

    # --- create_artifact tool_use present in the stream ------------------
    tool_starts = [
        e for e in parsed
        if e["event"] == "content_block_start"
        and e["data"].get("content_block", {}).get("type") == "tool_use"
    ]
    assert any(
        t["data"]["content_block"]["name"] == "create_artifact"
        for t in tool_starts
    ), "create_artifact tool_use did not appear in the SSE stream"

    # --- Artifact content-block emitted with id + download_url -----------
    artifact_starts = [
        e for e in parsed
        if e["event"] == "content_block_start"
        and e["data"].get("content_block", {}).get("type") == "artifact"
    ]
    assert len(artifact_starts) == 1, (
        "Expected exactly one artifact content-block "
        "(create_artifact was called once)"
    )
    assert artifact_starts[0]["data"]["content_block"]["artifact_id"], (
        "artifact content-block missing artifact_id — FE has nothing to render"
    )

    artifact_stops = [
        e for e in parsed
        if e["event"] == "content_block_stop"
        and e["data"].get("metadata", {}).get("type") == "artifact"
    ]
    assert len(artifact_stops) == 1, "Expected exactly one artifact_block_stop"
    meta = artifact_stops[0]["data"]["metadata"]
    assert meta["artifact_id"], "artifact_block_stop missing artifact_id"
    assert meta["download_url"], "artifact_block_stop missing download_url"
    assert meta["artifact_id"] == artifact_starts[0]["data"]["content_block"]["artifact_id"]

    # --- Final stop reason is a clean end_turn, not error/max_tokens -----
    msg_delta = next(e for e in parsed if e["event"] == "message_delta")
    assert msg_delta["data"]["delta"]["stop_reason"] == "end_turn", (
        "CMA turn ended with non-end_turn stop reason"
    )

    # --- Model was called twice (turn 1 tool-use, turn 2 final text) -----
    assert call_count == 2, (
        f"expected agentic loop to run 2 rounds (tool + final), got {call_count}"
    )


# ---------------------------------------------------------------------------
# One broader beat — verifies the happy-path flow for a non-artifact request,
# to complement the CMA test. Answer-only flow (no tool, no artifact) is a
# different code path and also needs per-PR coverage.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_answer_only_flow_streams_cleanly(
    agent_registry, db_session, mock_redis, auth_context,
):
    """Single-round question → visible text → end_turn.

    Complements the CMA test: covers the non-tool-call code path
    where the model just answers in text. This is the most common
    real-world flow (~80% of requests) — it MUST never regress.
    """
    request = ChatRequest(
        message="What is a cap rate?",
        workspace_id="test-ws",
        agent_id="test-analyst",
    )

    model = get_model("claude-sonnet-4-6")

    async def mock_fn(**kwargs):
        return _make_provider_events(
            "Cap rate (capitalisation rate) is a property valuation "
            "metric: NOI divided by current market value. A 6% cap "
            "rate on $1M NOI implies a $16.67M value."
        ), model, "anthropic"

    with patch(
        "cyrenza.pipeline.stream.stream_with_fallback", side_effect=mock_fn,
    ):
        with patch(
            "cyrenza.pipeline.stream.record_usage", new_callable=AsyncMock,
        ):
            events: list[bytes] = []
            async for sse in run_pipeline(
                request=request,
                auth=auth_context,
                registry=agent_registry,
                db=db_session,
                redis=mock_redis,
            ):
                events.append(sse)

    parsed = _parse_sse_events(events)
    event_types = [e["event"] for e in parsed]

    assert "message_start" in event_types
    assert "message_stop" in event_types

    text = "".join(
        e["data"]["delta"]["text"]
        for e in parsed
        if e["event"] == "content_block_delta"
        and e["data"].get("delta", {}).get("type") == "text_delta"
    )
    assert "cap rate" in text.lower()

    # No artifacts in a pure Q&A turn.
    artifact_events = [
        e for e in parsed
        if e["event"] == "content_block_start"
        and e["data"].get("content_block", {}).get("type") == "artifact"
    ]
    assert artifact_events == [], "answer-only flow should not emit artifacts"

    # No error events.
    error_events = [e for e in parsed if e["event"] == "stream_error"]
    assert error_events == [], f"unexpected errors: {error_events}"
