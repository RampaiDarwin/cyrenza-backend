"""Test the Phase 8 competitive eval harness end-to-end.

Verifies:
  1. Competitor profiles load
  2. Competitive baseline datasets parse correctly
  3. The harness runs through Cyrenza + each competitor + scores
     blind via the existing 5-dimension judge
  4. Summary aggregation math is correct (per-competitor win rates,
     per-dimension means)

LLM calls are mocked — this is a contract / wiring test, not a real
benchmark. Real-LLM baselines run via
``scripts/run_competitive_baseline.py`` (see plan).
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza.eval.competitive_eval import (
    BASELINES_DIR,
    COMPETITOR_PROFILES,
    CompetitivePromptOutcome,
    CompetitorProfile,
    load_competitive_dataset,
)


# ---------------------------------------------------------------------------
# Static contracts
# ---------------------------------------------------------------------------

def test_competitor_profiles_have_required_competitors_for_legal_finance():
    """Phase 8 verification gate #3 names Harvey + Hebbia + Legora +
    Glean + frontier_baseline. Confirm all profiles are registered."""
    expected = {"harvey", "hebbia", "legora", "glean", "frontier_baseline"}
    actual = set(COMPETITOR_PROFILES.keys())
    missing = expected - actual
    assert not missing, f"missing competitor profiles: {missing}"


def test_legal_competitors_route_correctly():
    legal_competitors = [
        cid for cid, prof in COMPETITOR_PROFILES.items()
        if "legal" in prof.verticals
    ]
    assert "harvey" in legal_competitors
    assert "legora" in legal_competitors
    assert "frontier_baseline" in legal_competitors


def test_finance_competitors_route_correctly():
    finance_competitors = [
        cid for cid, prof in COMPETITOR_PROFILES.items()
        if "finance" in prof.verticals
    ]
    assert "hebbia" in finance_competitors
    assert "frontier_baseline" in finance_competitors


def test_competitor_profile_proxy_invariants():
    """Every profile in proxy mode must have a proxy_system_prompt
    + a registered rival_provider + rival_model."""
    for cid, prof in COMPETITOR_PROFILES.items():
        if prof.api_endpoint is None:
            assert prof.proxy_system_prompt, (
                f"{cid}: proxy mode but no proxy_system_prompt"
            )
            assert prof.rival_provider in {"anthropic", "openai", "google"}, (
                f"{cid}: invalid rival_provider {prof.rival_provider}"
            )
            assert prof.rival_model, f"{cid}: missing rival_model"


# ---------------------------------------------------------------------------
# Dataset loader
# ---------------------------------------------------------------------------

def test_legal_baseline_dataset_loads():
    dataset = load_competitive_dataset("competitive_legal_5prompt")
    assert dataset.vertical == "legal"
    assert dataset.cyrenza_agent_id == "legal-ma-due-diligence"
    assert len(dataset.prompts) == 5
    for p in dataset.prompts:
        assert "id" in p
        assert "prompt" in p
        assert p["prompt"].strip(), f"empty prompt: {p['id']}"


def test_finance_baseline_dataset_loads():
    dataset = load_competitive_dataset("competitive_finance_5prompt")
    assert dataset.vertical == "finance"
    assert dataset.cyrenza_agent_id == "finance-pitchbook-production"
    assert len(dataset.prompts) == 5
    for p in dataset.prompts:
        assert "id" in p
        assert "prompt" in p
        assert p["prompt"].strip(), f"empty prompt: {p['id']}"


def test_unknown_dataset_raises_clearly():
    with pytest.raises(FileNotFoundError, match="not found"):
        load_competitive_dataset("does_not_exist")


# ---------------------------------------------------------------------------
# README documents the format
# ---------------------------------------------------------------------------

def test_baselines_dir_has_readme():
    readme = BASELINES_DIR / "README.md"
    assert readme.exists(), "competitive_baselines/README.md missing"
    content = readme.read_text()
    assert "Format" in content
    assert "dataset_id" in content
    assert "vertical" in content
    assert "cyrenza_agent_id" in content
    assert "prompts" in content


# ---------------------------------------------------------------------------
# End-to-end harness with mocked LLM calls
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_run_competitive_baseline_aggregates_correctly():
    """Mock all LLM + judge calls; verify the aggregation math
    (per-competitor win rate, per-dimension means)."""
    from cyrenza.eval.competitive_eval import run_competitive_baseline
    from cyrenza.eval.judges import JUDGE_DIMENSIONS

    # Cyrenza always wins big
    cyrenza_score = MagicMock(
        composite=8.5,
        dimension_means={d: 8.5 for d in JUDGE_DIMENSIONS},
    )
    # Frontier baseline wins half
    frontier_scores = [
        MagicMock(composite=9.0, dimension_means={d: 9.0 for d in JUDGE_DIMENSIONS}),
        MagicMock(composite=7.0, dimension_means={d: 7.0 for d in JUDGE_DIMENSIONS}),
        MagicMock(composite=8.0, dimension_means={d: 8.0 for d in JUDGE_DIMENSIONS}),
        MagicMock(composite=7.5, dimension_means={d: 7.5 for d in JUDGE_DIMENSIONS}),
        MagicMock(composite=8.2, dimension_means={d: 8.2 for d in JUDGE_DIMENSIONS}),
    ]
    # Harvey scores lower — Cyrenza wins all 5
    harvey_scores = [
        MagicMock(composite=6.5, dimension_means={d: 6.5 for d in JUDGE_DIMENSIONS})
        for _ in range(5)
    ]

    score_calls = []
    async def mock_score(prompt, response, reference_answer=None, **kwargs):
        score_calls.append(response)
        # Round-robin: Cyrenza first, then competitors, repeating per-prompt
        cycle = len(score_calls) - 1
        per_prompt_idx = cycle // 3   # 5 prompts × (cyrenza + harvey + frontier) = 3 per prompt
        within_prompt = cycle % 3
        if within_prompt == 0:
            return cyrenza_score
        if within_prompt == 1:
            # Harvey
            return harvey_scores[per_prompt_idx]
        # Frontier
        return frontier_scores[per_prompt_idx]

    # Mock the agent registry to return a fake agent
    mock_agent = MagicMock(agent_id="legal-ma-due-diligence", spec=MagicMock)
    mock_registry = MagicMock()
    mock_registry.get.return_value = mock_agent

    # Mock _invoke_cyrenza + _invoke_competitor
    async def mock_invoke_cy(prompt, agent):
        return ("cyrenza response stub", "claude-opus-4-6")
    async def mock_invoke_comp(*, prompt, profile):
        return (f"{profile.competitor_id} response stub", profile.rival_model)

    with patch(
        "cyrenza.eval.competitive_eval.score_response", side_effect=mock_score,
    ), patch(
        "cyrenza.eval.competitive_eval._invoke_cyrenza", side_effect=mock_invoke_cy,
    ), patch(
        "cyrenza.eval.competitive_eval._invoke_competitor", side_effect=mock_invoke_comp,
    ), patch(
        "cyrenza.agents.registry.get_registry", return_value=mock_registry,
    ):
        summary = await run_competitive_baseline(
            vertical="legal",
            dataset_id="competitive_legal_5prompt",
            competitors=["harvey", "frontier_baseline"],
        )

    assert summary.n_prompts == 5
    assert summary.cyrenza_mean_composite == 8.5
    assert summary.competitor_mean_composites["harvey"] == 6.5
    # Cyrenza beats harvey on all 5 (8.5 > 6.5)
    assert summary.per_competitor_win_rate["harvey"] == 1.0
    # Cyrenza beats frontier on prompts 2 (8.5>7.0), 3 (8.5>8.0),
    # 4 (8.5>7.5), 5 (8.5>8.2). Loses prompt 1 (8.5<9.0). 4/5 = 0.8
    assert summary.per_competitor_win_rate["frontier_baseline"] == 0.8


def test_unknown_competitor_id_raises_clearly():
    """Validation should reject competitor_ids not in the profile registry."""
    import asyncio
    from cyrenza.eval.competitive_eval import run_competitive_baseline

    async def call():
        await run_competitive_baseline(
            vertical="legal",
            dataset_id="competitive_legal_5prompt",
            competitors=["not_a_competitor"],
        )

    with pytest.raises(ValueError, match="Unknown competitor"):
        asyncio.get_event_loop().run_until_complete(call())


def test_competitor_vertical_mismatch_raises_clearly():
    """A competitor that doesn't serve a vertical should fail validation."""
    import asyncio
    from cyrenza.eval.competitive_eval import run_competitive_baseline

    async def call():
        # hebbia serves finance; should reject for legal
        await run_competitive_baseline(
            vertical="legal",
            dataset_id="competitive_legal_5prompt",
            competitors=["hebbia"],
        )

    with pytest.raises(ValueError, match="does not serve vertical"):
        asyncio.get_event_loop().run_until_complete(call())
