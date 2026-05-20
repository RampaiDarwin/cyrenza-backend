"""Capability 2 — head-to-head eval mode.

Verifies the comparison wiring without hitting any real LLM provider
or judge. Two prompts, stubbed Cyrenza + rival invocations, stubbed
judge → asserts the summary carries the right wins / means / deltas.
"""

from __future__ import annotations

from dataclasses import dataclass
from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.eval.head_to_head import run_head_to_head
from cyrenza.eval.judges import JUDGE_DIMENSIONS, JudgeEnsembleResult


@dataclass
class _FakeAgent:
    agent_id: str
    spec: dict


def _make_ensemble(composite: float, per_dim: dict[str, float]) -> JudgeEnsembleResult:
    from cyrenza.eval.judges import JudgeScores
    fake_judge = JudgeScores(
        judge_model="test-judge",
        scores=per_dim,
        composite=composite,
        parse_issue=False,
    )
    return JudgeEnsembleResult(
        per_judge=[fake_judge],
        composite=composite,
        n_valid=1,
    )


@pytest.mark.asyncio
async def test_head_to_head_aggregates_wins_and_deltas():
    agent = _FakeAgent(
        agent_id="credit-risk",
        spec={"agent_id": "credit-risk", "system_prompt": "x"},
    )
    prompts = [
        "Value Acme Corp for an LBO.",
        "Assess covenant risk on XYZ facility.",
    ]

    # Stub the two invocation helpers.
    async def _fake_cyrenza(agent_, prompt_obj):
        return (f"cyrenza answer for {prompt_obj.prompt}", "claude-sonnet-4-6")

    async def _fake_rival(prompt, *, rival_provider, rival_model):
        return (f"rival answer for {prompt}", rival_model)

    # Stub the judge — Cyrenza wins on prompt 1, rival wins on prompt 2.
    high_dims = {d: 8.0 for d in JUDGE_DIMENSIONS}
    low_dims = {d: 5.0 for d in JUDGE_DIMENSIONS}
    call_counter = {"n": 0}

    async def _fake_score(prompt, response, *args, **kwargs):
        # Every other call returns the "high" score — alternating so
        # prompt 1: cyrenza (high), rival (low) → cyrenza wins
        # prompt 2: cyrenza (low),  rival (high) → rival wins
        call_counter["n"] += 1
        if call_counter["n"] in (1, 4):  # cyrenza-1 + rival-2
            return _make_ensemble(8.0, high_dims)
        return _make_ensemble(5.0, low_dims)

    with patch(
        "cyrenza.eval.head_to_head._invoke_rival", new=_fake_rival,
    ), patch(
        "cyrenza.eval.runner._invoke_agent", new=_fake_cyrenza,
    ), patch(
        "cyrenza.eval.head_to_head.score_response", new=_fake_score,
    ):
        summary = await run_head_to_head(
            agent=agent,
            prompts=prompts,
            rival_provider="openai",
            rival_model="gpt-5",
        )

    assert summary.total_prompts == 2
    assert summary.cyrenza_wins == 1
    assert summary.rival_wins == 1
    assert summary.ties == 0
    assert summary.win_rate == 0.5
    # Means: one 8 + one 5 → 6.5 on each side
    assert summary.cyrenza_mean_composite == pytest.approx(6.5)
    assert summary.rival_mean_composite == pytest.approx(6.5)
    # Dimension deltas average to zero because wins are symmetric.
    for dim in JUDGE_DIMENSIONS:
        assert summary.mean_dimension_deltas[dim] == pytest.approx(0.0)


@pytest.mark.asyncio
async def test_head_to_head_handles_rival_failure_as_zero():
    """When the rival provider raises, the run records an empty response
    + 0 composite and keeps moving — one bad prompt doesn't kill the suite."""
    agent = _FakeAgent(
        agent_id="credit-risk",
        spec={"agent_id": "credit-risk", "system_prompt": "x"},
    )

    async def _fake_cyrenza(agent_, prompt_obj):
        return ("cyrenza works", "claude-sonnet-4-6")

    async def _fake_rival_fails(prompt, *, rival_provider, rival_model):
        raise RuntimeError("rival provider 500")

    async def _fake_score(prompt, response, *args, **kwargs):
        dims = {d: (8.0 if response else 0.0) for d in JUDGE_DIMENSIONS}
        return _make_ensemble(8.0 if response else 0.0, dims)

    with patch(
        "cyrenza.eval.head_to_head._invoke_rival", new=_fake_rival_fails,
    ), patch(
        "cyrenza.eval.runner._invoke_agent", new=_fake_cyrenza,
    ), patch(
        "cyrenza.eval.head_to_head.score_response", new=_fake_score,
    ):
        summary = await run_head_to_head(
            agent=agent,
            prompts=["Does X affect Y?"],
            rival_provider="openai",
            rival_model="gpt-5",
        )

    assert summary.total_prompts == 1
    assert summary.cyrenza_wins == 1
    assert summary.rival_wins == 0
    assert summary.outcomes[0].rival_response == ""
    assert summary.outcomes[0].rival_composite == 0.0
    assert summary.outcomes[0].cyrenza_wins
