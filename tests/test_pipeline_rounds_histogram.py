"""R8 — ``cyrenza_pipeline_rounds`` histogram observation.

The Assistant turn loop caps at ``MAX_TOOL_ROUNDS=8`` but real traffic
rarely needs more than a handful. This histogram observes the
number of rounds used at the loop's *natural* exit (the model
stopped calling tools), feeding the p99 that will eventually
drive a cap reduction.

Contract asserted here:

* The histogram is observed with ``_round + 1`` when the model
  returns a no-tool round — i.e., 3 LLM calls (tool, tool,
  no-tool) → observed ``3``.
* Forced-completion and consecutive-error breakouts do **not**
  observe (those paths don't represent the model's own
  stop-signal).
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.auth.middleware import AuthContext  # noqa: F401 — fixture type
from cyrenza.llm.providers import BlockDelta, BlockStart, BlockStop, MessageEnd
from cyrenza.llm.registry import get_model
from cyrenza.models import ChatRequest
from cyrenza.pipeline.stream import run_pipeline

pytestmark = pytest.mark.usefixtures("pipeline_identity", "controlled_prose_review")


async def _events_for_round(text: str, tool_calls: list[dict] | None = None):
    yield BlockStart(block_type="text", block_id="block_0")
    for i in range(0, len(text), 32):
        yield BlockDelta(delta_type="text_delta", text=text[i : i + 32])
    yield BlockStop()

    for tc in tool_calls or []:
        yield BlockStart(
            block_type="tool_use",
            block_id=tc["id"],
            tool_name=tc["name"],
        )
        yield BlockDelta(
            delta_type="input_json_delta",
            partial_json=json.dumps(tc["input"]),
        )
        yield BlockStop()

    stop = "tool_use" if tool_calls else "end_turn"
    yield MessageEnd(stop_reason=stop, input_tokens=50, output_tokens=25)


@pytest.mark.asyncio
async def test_natural_exit_observes_rounds_used(
    agent_registry,
    db_session,
    mock_redis,
    auth_context,
):
    """Three LLM calls: tool → tool → no-tool. Natural exit on
    the third call should observe ``3`` on the histogram."""
    request = ChatRequest(
        message="Calculate two ratios then summarize.",
        workspace_id="test-ws",
    )

    model = get_model("claude-sonnet-4-6")
    call_count = 0

    async def multi_round_mock(**kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return (
                _events_for_round(
                    "First ratio coming up.",
                    tool_calls=[
                        {
                            "id": "tool_1",
                            "name": "deal_analysis",
                            "input": {
                                "operation": "ratio",
                                "values": {
                                    "numerator": 500,
                                    "denominator": 1200,
                                    "name": "Debt/Equity",
                                },
                            },
                        }
                    ],
                ),
                model,
                "anthropic",
            )
        if call_count == 2:
            return (
                _events_for_round(
                    "Second ratio coming up.",
                    tool_calls=[
                        {
                            "id": "tool_2",
                            "name": "deal_analysis",
                            "input": {
                                "operation": "ratio",
                                "values": {
                                    "numerator": 200,
                                    "denominator": 800,
                                    "name": "Current",
                                },
                            },
                        }
                    ],
                ),
                model,
                "anthropic",
            )
        return (
            _events_for_round(
                "Both ratios computed — summary follows.",
            ),
            model,
            "anthropic",
        )

    observed_calls: list[tuple[str, int]] = []

    def _spy(agent_id: str, rounds: int) -> None:
        observed_calls.append((agent_id, rounds))

    with (
        patch(
            "cyrenza.pipeline.stream.stream_with_fallback",
            side_effect=multi_round_mock,
        ),
        patch(
            "cyrenza.pipeline.stream.record_usage",
            new_callable=AsyncMock,
        ),
        patch(
            "cyrenza.observability.metrics.record_pipeline_rounds",
            side_effect=_spy,
        ),
    ):
        async for _sse in run_pipeline(
            request=request,
            auth=auth_context,
            registry=agent_registry,
            db=db_session,
            redis=mock_redis,
        ):
            pass

    assert call_count == 3, "expected three LLM calls (2 tool + 1 no-tool)"
    assert len(observed_calls) == 1, (
        f"expected exactly one histogram observation at natural exit; got {observed_calls!r}"
    )
    agent_id, rounds = observed_calls[0]
    assert agent_id in {agent.agent_id for agent in agent_registry.list_all()}
    assert rounds == 3, f"expected rounds=3 (tool, tool, no-tool); got {rounds}"


@pytest.mark.asyncio
async def test_single_round_no_tools_observes_one(
    agent_registry,
    db_session,
    mock_redis,
    auth_context,
):
    """One LLM call, no tools — natural exit on round 0 should
    observe ``1`` on the histogram."""
    request = ChatRequest(
        message="Plain answer, no tools.",
        workspace_id="test-ws",
    )

    model = get_model("claude-sonnet-4-6")

    async def mock_fn(**kwargs):
        return _events_for_round("Plain answer here."), model, "anthropic"

    observed_calls: list[tuple[str, int]] = []

    def _spy(agent_id: str, rounds: int) -> None:
        observed_calls.append((agent_id, rounds))

    with (
        patch(
            "cyrenza.pipeline.stream.stream_with_fallback",
            side_effect=mock_fn,
        ),
        patch(
            "cyrenza.pipeline.stream.record_usage",
            new_callable=AsyncMock,
        ),
        patch(
            "cyrenza.observability.metrics.record_pipeline_rounds",
            side_effect=_spy,
        ),
    ):
        async for _sse in run_pipeline(
            request=request,
            auth=auth_context,
            registry=agent_registry,
            db=db_session,
            redis=mock_redis,
        ):
            pass

    assert len(observed_calls) == 1
    agent_id, rounds = observed_calls[0]
    assert agent_id in {agent.agent_id for agent in agent_registry.list_all()}
    assert rounds == 1
