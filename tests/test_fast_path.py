"""Fast-path single-turn: when the intent classifier marks a turn as
``chat`` with high confidence + no artifact expected + no required
tools, the pipeline caps the agentic loop at 1 round and removes the
toolkit entirely.

Effect: a conversational question ("what is a 338(h)(10) election?")
streams as ONE model call, no thinking-dot-then-chip-then-thinking-
dot cadence. The fastest viable path for chat-shaped turns.

The classifier still has to be right; this gate confirms the
PIPELINE honors the classifier signal — not whether the classifier
itself is accurate (that lives in
``tests/test_intent_classifier.py``).
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.models import ChatRequest
from cyrenza.pipeline.stream import run_pipeline


def _make_stream_with_no_tools(text: str):
    """Mock provider that returns plain text only — no tool calls."""
    from cyrenza.llm.providers import BlockDelta, BlockStart, BlockStop, MessageEnd
    from cyrenza.llm.registry import get_model

    model = get_model("claude-sonnet-4-6")

    async def _events():
        yield BlockStart(block_type="text", block_id="block_0")
        for i in range(0, len(text), 30):
            yield BlockDelta(delta_type="text_delta", text=text[i:i + 30])
        yield BlockStop()
        yield MessageEnd(stop_reason="end_turn", input_tokens=20, output_tokens=10)

    async def mock_fn(**kwargs):
        # Capture how many tools were passed in so the test can assert
        # the fast-path suppression worked.
        mock_fn.last_tools = kwargs.get("tools")
        mock_fn.calls += 1
        return _events(), model, "anthropic"

    mock_fn.calls = 0
    mock_fn.last_tools = None
    return mock_fn


@pytest.mark.asyncio
async def test_fast_path_chat_intent_suppresses_tools(
    agent_registry, db_session, mock_redis, auth_context,
):
    """When intent='chat' + confidence ≥ 0.7 + no artifact: pipeline
    sends NO tools to the model and runs the loop ONCE.
    """
    request = ChatRequest(
        message="What is a 338(h)(10) election in M&A?",
        workspace_id="test-ws",
        agent_id="test-analyst",
    )

    from cyrenza.pipeline.intent_classifier import IntentClassification

    chat_intent = IntentClassification(
        intent="chat",
        required_tools=[],
        artifact_expected=False,
        confidence=0.9,
        source="classifier",
    )

    mock_fn = _make_stream_with_no_tools(
        "A 338(h)(10) election is a tax election where a stock sale is "
        "treated as an asset sale for federal income tax purposes."
    )

    with patch(
        "cyrenza.pipeline.stream.stream_with_fallback",
        side_effect=mock_fn,
    ):
        with patch(
            "cyrenza.pipeline.intent_classifier.classify_intent",
            new=AsyncMock(return_value=chat_intent),
        ):
            with patch(
                "cyrenza.pipeline.stream.record_usage",
                new_callable=AsyncMock,
            ):
                events = []
                async for sse in run_pipeline(
                    request=request,
                    auth=auth_context,
                    registry=agent_registry,
                    db=db_session,
                    redis=mock_redis,
                ):
                    events.append(sse)

    # Only ONE model call (loop exited after round 1)
    assert mock_fn.calls == 1, (
        f"Fast-path turn should be a single model call, got {mock_fn.calls}"
    )
    # No tools were exposed to the model
    assert not mock_fn.last_tools, (
        f"Fast-path turn must pass empty tools list, got {mock_fn.last_tools}"
    )


@pytest.mark.asyncio
async def test_low_confidence_chat_does_not_trigger_fast_path(
    agent_registry, db_session, mock_redis, auth_context,
):
    """Confidence below 0.7 should NOT trigger fast-path — the
    classifier wasn't sure, so let the model have its tools.
    """
    request = ChatRequest(
        message="Tell me about credit risk.",
        workspace_id="test-ws",
        agent_id="test-analyst",
    )

    from cyrenza.pipeline.intent_classifier import IntentClassification

    low_conf = IntentClassification(
        intent="chat",
        required_tools=[],
        artifact_expected=False,
        confidence=0.4,  # below the 0.7 fast-path floor
        source="classifier",
    )

    mock_fn = _make_stream_with_no_tools("Credit risk discussion.")

    with patch(
        "cyrenza.pipeline.stream.stream_with_fallback",
        side_effect=mock_fn,
    ):
        with patch(
            "cyrenza.pipeline.intent_classifier.classify_intent",
            new=AsyncMock(return_value=low_conf),
        ):
            with patch(
                "cyrenza.pipeline.stream.record_usage",
                new_callable=AsyncMock,
            ):
                events = []
                async for sse in run_pipeline(
                    request=request,
                    auth=auth_context,
                    registry=agent_registry,
                    db=db_session,
                    redis=mock_redis,
                ):
                    events.append(sse)

    # Tools should still be available to the model (not suppressed)
    assert mock_fn.last_tools, (
        "Low-confidence chat must not trigger fast-path — "
        "tools should still be passed."
    )


@pytest.mark.asyncio
async def test_artifact_expected_turns_do_not_use_fast_path(
    agent_registry, db_session, mock_redis, auth_context,
):
    """When the classifier predicts an artifact is expected, fast-path
    is OFF even if confidence is high — we need the full agentic
    loop to call create_artifact.
    """
    request = ChatRequest(
        message="Draft an investment memo on the Polaris acquisition.",
        workspace_id="test-ws",
        agent_id="test-analyst",
    )

    from cyrenza.pipeline.intent_classifier import IntentClassification

    deliverable = IntentClassification(
        intent="deliverable",
        required_tools=[],
        artifact_expected=True,
        confidence=0.95,
        source="classifier",
    )

    mock_fn = _make_stream_with_no_tools("Investment memo body.")

    with patch(
        "cyrenza.pipeline.stream.stream_with_fallback",
        side_effect=mock_fn,
    ):
        with patch(
            "cyrenza.pipeline.intent_classifier.classify_intent",
            new=AsyncMock(return_value=deliverable),
        ):
            with patch(
                "cyrenza.pipeline.stream.record_usage",
                new_callable=AsyncMock,
            ):
                events = []
                async for sse in run_pipeline(
                    request=request,
                    auth=auth_context,
                    registry=agent_registry,
                    db=db_session,
                    redis=mock_redis,
                ):
                    events.append(sse)

    # Tools were available to the model
    assert mock_fn.last_tools, (
        "artifact_expected=True must not trigger fast-path — "
        "model needs access to create_artifact."
    )
