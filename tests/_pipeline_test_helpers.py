"""Shared helpers for pipeline bellwether-style tests (T-AE — Phase 0 P0.1).

The CMA bellwether in ``test_pipeline_beats.py`` and the per-vertical
bellwethers in ``test_vertical_bellwethers.py`` share:

  * SSE event stream parsing (``_parse_sse_events``)
  * Mock provider event generation (``_make_provider_events``)
  * The end-to-end artifact-producing flow assertion
    (``run_artifact_bellwether``)

This module is private (leading underscore) so pytest doesn't collect
tests from it. All symbols are test-only — not importable from
application code.
"""
from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable, Iterable
from typing import Any
from unittest.mock import AsyncMock, patch

from cyrenza.llm.providers import (
    BlockDelta,
    BlockStart,
    BlockStop,
    MessageEnd,
)
from cyrenza.llm.registry import resolve_model
from cyrenza.models import ChatRequest
from cyrenza.pipeline.stream import run_pipeline

# ---------------------------------------------------------------------------
# Mock provider helpers — mirror the real provider event contract.
# ---------------------------------------------------------------------------


async def _make_provider_events(
    text: str, tool_calls: list[dict] | None = None,
) -> AsyncIterator[Any]:
    """Yield provider events matching the real provider contract.

    Used by every mocked ``stream_with_fallback`` side-effect in the
    pipeline beats. The chunk size (24 chars) mirrors what a real
    streaming provider would emit; tests must tolerate both chunked
    and non-chunked text.
    """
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


def _parse_sse_events(sse_strings: Iterable[str | bytes]) -> list[dict]:
    """Parse SSE frames into a list of ``{event, data, id}`` dicts.

    Tolerates both pre-decoded strings and raw bytes. Silently drops
    malformed JSON in ``data:`` lines (leaves them as the raw string)
    — tests should assert on ``data`` fields they actually care about.
    """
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
# Generic per-vertical bellwether driver — called by
# ``test_vertical_bellwethers.py`` for each of 6 non-residential verticals.
# ---------------------------------------------------------------------------


async def run_artifact_bellwether(
    *,
    vertical_slug: str,
    user_message: str,
    intro_text: str,
    tool_input: dict,
    final_text: str,
    visible_vocabulary: list[str],
    agent_registry: Any,
    db_session: Any,
    mock_redis: Any,
    auth_context: Any,
    expected_tool_name: str = "create_artifact",
    artifact_path: str | None = None,
    extra_assertions: Callable[[list[dict]], None] | None = None,
) -> None:
    """Run one per-vertical bellwether end-to-end.

    Verifies the exact contract ``test_cma_produces_artifact`` verifies,
    but parameterised by vertical. Intended usage: the call site provides
    vertical-specific text + a vertical-specific ``create_artifact`` tool
    input, and this helper asserts the pipeline emits the canonical SSE
    sequence, produces an artifact content-block with ``artifact_id`` +
    ``download_url``, and ends with ``stop_reason="end_turn"``.

    Parameters
    ----------
    vertical_slug
        Short identifier used for tool_call IDs and stored-artifact
        filenames (e.g. ``"legal_dd"`` or ``"finance_pitchbook"``).
    user_message
        The user prompt driving the turn.
    intro_text
        The visible intro the first-round mock emits before calling
        ``create_artifact``.
    tool_input
        Dict passed as the ``create_artifact`` input. Must include
        ``title`` + ``format`` + content.
    final_text
        The visible final narrative the second-round mock emits.
    visible_vocabulary
        List of substrings (case-insensitive). At least ONE must appear
        in the streamed visible text — the assertion verifies the
        streaming path isn't eating or reordering the response.
    expected_tool_name
        Tool that must be observed in the SSE stream. Defaults to
        ``"create_artifact"``.
    artifact_path
        Optional override for the stored-artifact path. Defaults to
        ``"artifacts/test/{vertical_slug}.{format}"``.
    extra_assertions
        Optional callable for vertical-specific deep assertions (e.g.
        the finance test may want to assert pptx-specific metadata).
        Receives the parsed SSE events list.
    """
    request = ChatRequest(
        message=user_message,
        workspace_id="test-ws",
        agent_id="test-analyst",
    )
    model = resolve_model("advanced")
    call_count = 0

    artifact_format = tool_input.get("format", "docx")
    stored_path = artifact_path or f"artifacts/test/{vertical_slug}.{artifact_format}"
    download_url = f"/v1/artifacts/art-{vertical_slug}-001/download"

    async def multi_round_mock(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return _make_provider_events(
                intro_text,
                tool_calls=[{
                    "id": f"tool_{vertical_slug}_1",
                    "name": expected_tool_name,
                    "input": tool_input,
                }],
            ), model, "anthropic"
        return _make_provider_events(final_text), model, "anthropic"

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
                mock_store.return_value = (stored_path, download_url)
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
    for required in (
        "message_start",
        "content_block_start",
        "content_block_delta",
        "content_block_stop",
        "message_delta",
        "message_stop",
    ):
        assert required in event_types, (
            f"[{vertical_slug}] missing {required} event"
        )

    # --- Visible text streamed (not swallowed by thinking) ---------------
    text_deltas = [
        e["data"]["delta"]["text"]
        for e in parsed
        if e["event"] == "content_block_delta"
        and e["data"].get("delta", {}).get("type") == "text_delta"
    ]
    full_text = "".join(text_deltas)
    assert full_text, (
        f"[{vertical_slug}] no visible text streamed to the client"
    )
    lower_text = full_text.lower()
    matched = [v for v in visible_vocabulary if v.lower() in lower_text]
    assert matched, (
        f"[{vertical_slug}] visible text missing vertical vocabulary "
        f"(expected ANY of {visible_vocabulary}, got: {full_text!r})"
    )

    # --- create_artifact tool_use present in the stream ------------------
    tool_starts = [
        e for e in parsed
        if e["event"] == "content_block_start"
        and e["data"].get("content_block", {}).get("type") == "tool_use"
    ]
    assert any(
        t["data"]["content_block"]["name"] == expected_tool_name
        for t in tool_starts
    ), (
        f"[{vertical_slug}] {expected_tool_name} tool_use did not appear "
        f"in the SSE stream"
    )

    # --- Artifact metadata travels on the create_artifact tool_result
    #     event (2026-05-10: the dedicated artifact_block_start/stop
    #     SSE channel was deleted as redundant with the tool_result
    #     payload for the same call). One channel, one source of
    #     truth. See `_DELETED_artifact_block_factories_2026_05_10`
    #     in `cyrenza/pipeline/events.py` for the rationale.
    create_artifact_starts = [
        t for t in tool_starts
        if t["data"]["content_block"].get("name") == expected_tool_name
    ]
    assert len(create_artifact_starts) == 1, (
        f"[{vertical_slug}] expected exactly one tool_use "
        f"content_block_start for {expected_tool_name}, got "
        f"{len(create_artifact_starts)}"
    )
    artifact_tool_use_id = (
        create_artifact_starts[0]["data"]["content_block"]["id"]
    )

    artifact_tool_results = [
        e for e in parsed
        if e["event"] == "tool_result"
        and e["data"].get("tool_name") == expected_tool_name
    ]
    assert len(artifact_tool_results) == 1, (
        f"[{vertical_slug}] expected exactly one tool_result for "
        f"{expected_tool_name}, got {len(artifact_tool_results)}"
    )
    assert artifact_tool_results[0]["data"]["tool_use_id"] == artifact_tool_use_id, (
        f"[{vertical_slug}] tool_result tool_use_id does not match the "
        f"corresponding content_block_start"
    )
    assert artifact_tool_results[0]["data"]["is_error"] is False, (
        f"[{vertical_slug}] {expected_tool_name} tool_result must "
        f"report success"
    )

    artifact_tool_stops = [
        e for e in parsed
        if e["event"] == "content_block_stop"
        and e["data"].get("metadata", {}).get("tool_name") == expected_tool_name
    ]
    assert len(artifact_tool_stops) == 1, (
        f"[{vertical_slug}] expected exactly one content_block_stop "
        f"closing the {expected_tool_name} tool block"
    )
    assert artifact_tool_stops[0]["data"]["metadata"]["success"] is True, (
        f"[{vertical_slug}] tool block did not close with success=True"
    )

    # --- Final stop reason is a clean end_turn ---------------------------
    msg_delta = next(e for e in parsed if e["event"] == "message_delta")
    assert msg_delta["data"]["delta"]["stop_reason"] == "end_turn", (
        f"[{vertical_slug}] turn ended with non-end_turn stop reason: "
        f"{msg_delta['data']['delta']['stop_reason']}"
    )

    # --- Model was called twice (turn 1 tool-use, turn 2 final text) -----
    assert call_count == 2, (
        f"[{vertical_slug}] expected agentic loop to run 2 rounds "
        f"(tool + final), got {call_count}"
    )

    # --- Vertical-specific extension point -------------------------------
    if extra_assertions is not None:
        extra_assertions(parsed)
