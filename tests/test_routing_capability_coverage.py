"""Phase 2a — every ``MODELS`` row must carry explicit capability
tags. The ``ModelInfo`` dataclass has defaults (``0`` for scores,
``False`` for vision, ``"mid"`` for cost_tier) so legacy test sites
that construct a ``ModelInfo`` by hand don't break — but the
production registry must *not* rely on those defaults.

These tests act as a tripwire: adding a new model to ``MODELS``
forces the contributor to pick capability scores instead of shipping
a silent zero. Phase 6's routing policy YAML can override scores
per-tenant, but the in-code default has to be deliberate.
"""

from __future__ import annotations

import pytest

from cyrenza.llm.registry import MODELS, CostTier
from cyrenza.llm.routing.capabilities import KNOWN_CAPABILITIES, score_capability


class TestCapabilityScoresPopulated:
    """Every MODELS row scores non-zero on every scalar rubric field."""

    @pytest.mark.parametrize("model_id", list(MODELS.keys()))
    def test_reasoning_score_non_zero(self, model_id):
        assert MODELS[model_id].reasoning_score > 0, (
            f"{model_id} has default reasoning_score=0 — pick a real value "
            "from cyrenza/llm/routing/capabilities.py"
        )

    @pytest.mark.parametrize("model_id", list(MODELS.keys()))
    def test_tool_use_score_non_zero(self, model_id):
        assert MODELS[model_id].tool_use_score > 0, (
            f"{model_id} has default tool_use_score=0"
        )

    @pytest.mark.parametrize("model_id", list(MODELS.keys()))
    def test_long_context_tokens_non_zero(self, model_id):
        assert MODELS[model_id].long_context_tokens > 0, (
            f"{model_id} has default long_context_tokens=0"
        )

    @pytest.mark.parametrize("model_id", list(MODELS.keys()))
    def test_latency_p50_ms_non_zero(self, model_id):
        assert MODELS[model_id].latency_p50_ms > 0, (
            f"{model_id} has default latency_p50_ms=0"
        )

    @pytest.mark.parametrize("model_id", list(MODELS.keys()))
    def test_cost_tier_is_valid(self, model_id):
        tier = MODELS[model_id].cost_tier
        assert tier in ("cheap", "mid", "premium"), (
            f"{model_id} has invalid cost_tier={tier!r}"
        )


class TestCapabilityScoresBounded:
    """Scores sit in the 0–100 rubric band. A score outside [0, 100]
    means someone ignored the scoring rubric — clamp in ``MODELS``,
    not in the scorer."""

    @pytest.mark.parametrize("model_id", list(MODELS.keys()))
    def test_reasoning_score_bounded(self, model_id):
        s = MODELS[model_id].reasoning_score
        assert 0 <= s <= 100, f"{model_id} reasoning_score out of range: {s}"

    @pytest.mark.parametrize("model_id", list(MODELS.keys()))
    def test_tool_use_score_bounded(self, model_id):
        s = MODELS[model_id].tool_use_score
        assert 0 <= s <= 100, f"{model_id} tool_use_score out of range: {s}"


class TestCostTierConsistency:
    """The cost_tier enum must roughly track input_price_per_m —
    otherwise the router's cost-ceiling heuristic lies. Not exact
    (the ladder is coarse on purpose) but a 'premium' model costing
    $0.01 is a data-entry bug."""

    @pytest.mark.parametrize("model_id", list(MODELS.keys()))
    def test_cheap_is_cheap(self, model_id):
        m = MODELS[model_id]
        if m.cost_tier == "cheap":
            assert m.input_price_per_m <= 1.5, (
                f"{model_id} tagged cheap but input_price_per_m={m.input_price_per_m}"
            )

    @pytest.mark.parametrize("model_id", list(MODELS.keys()))
    def test_premium_is_premium(self, model_id):
        m = MODELS[model_id]
        if m.cost_tier == "premium":
            assert m.input_price_per_m >= 3.0, (
                f"{model_id} tagged premium but input_price_per_m={m.input_price_per_m}"
            )


class TestVisionCoverage:
    """At least one non-reasoning model per provider supports vision
    — otherwise the router can't route a vision-capability spec
    without falling back to the legacy tier default."""

    def test_at_least_one_anthropic_vision_model(self):
        assert any(
            m.vision for m in MODELS.values() if m.provider == "anthropic"
        )

    def test_at_least_one_openai_vision_model(self):
        assert any(
            m.vision for m in MODELS.values() if m.provider == "openai"
        )

    def test_at_least_one_google_vision_model(self):
        assert any(
            m.vision for m in MODELS.values() if m.provider == "google"
        )


class TestScorerContract:
    """The capability scorer must return something in [0, 100] for
    every known capability × every registry row, and exactly 0 for
    an unknown capability name."""

    @pytest.mark.parametrize("cap", sorted(KNOWN_CAPABILITIES))
    def test_every_model_scored_for_every_known_capability(self, cap):
        for model in MODELS.values():
            score = score_capability(model, cap)
            assert 0 <= score <= 100, (
                f"score_capability({model.model_id}, {cap!r}) "
                f"returned {score}; must be in [0, 100]"
            )

    def test_unknown_capability_returns_zero(self):
        any_model = next(iter(MODELS.values()))
        assert score_capability(any_model, "not-a-real-capability") == 0
