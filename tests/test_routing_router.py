"""Phase 2a — contract for :func:`cyrenza.llm.routing.router.select`.

Table-driven: each test builds a :class:`TaskSpec`, calls ``select``,
and asserts the picked ``model_id`` + ``selection_reason``. The table
covers the canonical scenarios the router is expected to make
opinionated picks on — cheap routing, reasoning-heavy, vision, long
context, over-constrained fallback — so a scoring-rubric tweak that
accidentally changes a pick surfaces immediately.

These tests are the regression floor for Phase 2b's call-site switch
in ``pipeline/stream.py``: if a TaskSpec the stream builds produces a
different pick from the table below, the parity-check log lands in
production and an operator knows to tune the rubric.
"""

from __future__ import annotations

import pytest

from cyrenza.llm.routing.router import Candidate, select
from cyrenza.llm.routing.task_spec import TaskSpec


# ---------------------------------------------------------------------------
# Cheap-routing scenarios (empty capabilities → cost/latency tiebreak)
# ---------------------------------------------------------------------------


class TestCheapRouting:
    def test_no_capabilities_picks_cheapest_fastest(self):
        """Empty capability tuple + loose budgets ⇒ cheapest price,
        then fastest latency, then lexicographic model_id. The two
        $0.10/M models tie on price; flash-lite's 300ms beats
        gpt-4.1-nano's 350ms."""
        pick = select(TaskSpec())
        assert pick.model.model_id == "gemini-2.5-flash-lite"
        assert pick.selection_reason == "cost_ceiling"
        assert pick.score == 0.0  # no capabilities scored

    def test_tight_cost_budget_excludes_premium(self):
        """A $0.25 cost ceiling knocks out every premium model.
        Cheapest + fastest survivor wins."""
        pick = select(TaskSpec(cost_budget_usd=0.25))
        # Still gemini-2.5-flash-lite — it's under $0.15 projected and
        # cheaper than gpt-4.1-nano (which is also $0.10 but 350ms).
        assert pick.model.cost_tier == "cheap"
        assert pick.model.input_price_per_m <= 0.10


# ---------------------------------------------------------------------------
# Reasoning-heavy scenarios
# ---------------------------------------------------------------------------


class TestReasoningHeavy:
    def test_reasoning_only_high_floor_picks_opus(self):
        """Reasoning at 0.9 floor ⇒ only frontier candidates qualify.
        Opus 4.6 has the highest reasoning score (98)."""
        pick = select(TaskSpec(
            capabilities=("reasoning",),
            quality_floor=0.9,
            cost_budget_usd=100.0,  # don't let cost knock out Opus
        ))
        assert pick.model.model_id == "claude-opus-4-6"
        assert pick.selection_reason == "quality_floor"

    def test_reasoning_plus_vision_excludes_o3(self):
        """o3 scores 95 on reasoning but has no vision. When vision
        is required, Opus 4.6 wins instead of o3."""
        pick = select(TaskSpec(
            capabilities=("reasoning", "vision"),
            quality_floor=0.85,
            cost_budget_usd=100.0,
        ))
        assert pick.model.model_id == "claude-opus-4-6"
        assert pick.model.vision is True

    def test_reasoning_moderate_floor_picks_best_aggregate(self):
        """At floor 0.8, several models qualify — Opus 4.6's aggregate
        still wins (reasoning=98 + tool_use=95 = 193)."""
        pick = select(TaskSpec(
            capabilities=("reasoning", "tool_use"),
            quality_floor=0.8,
            cost_budget_usd=100.0,
        ))
        assert pick.model.model_id == "claude-opus-4-6"
        assert pick.selection_reason == "capability_match"


# ---------------------------------------------------------------------------
# Tool-use scenarios
# ---------------------------------------------------------------------------


class TestToolUse:
    def test_tool_use_tight_cost_picks_gpt_4o(self):
        """tool_use >= 70 at $0.50 cost ceiling:

        Projected costs (input_price * context/1M + output_price * max_output/1M):
            gpt-4o           → 2.50*0.128 + 10.0*0.016 = 0.48  (tool_use=85)
            gemini-2.5-flash → 0.30*1.0   + 2.50*0.066 = 0.46  (tool_use=78)
            gpt-4.1-mini     → 0.40*1.0   + 1.60*0.033 = 0.45  (tool_use=72)
            haiku-4-5        → 1.0*0.2    + 5.0*0.064  = 0.52 → out
            gpt-5.4-mini     → 0.75*1.0   + 4.50*0.004 = 0.77 → out

        Survivors tie nothing; gpt-4o wins on aggregate tool_use (85)."""
        pick = select(TaskSpec(
            capabilities=("tool_use",),
            quality_floor=0.7,
            cost_budget_usd=0.50,
        ))
        assert pick.model.model_id == "gpt-4o"
        assert pick.selection_reason == "capability_match"

    def test_tool_use_shallow_cost_drops_gpt_4o(self):
        """Squeezing the cost ceiling below gpt-4o's ~$0.48 projection
        pushes the router onto the next-best tool_use model."""
        pick = select(TaskSpec(
            capabilities=("tool_use",),
            quality_floor=0.7,
            cost_budget_usd=0.47,
        ))
        assert pick.model.model_id == "gemini-2.5-flash"
        assert pick.selection_reason == "capability_match"


# ---------------------------------------------------------------------------
# Vision scenarios
# ---------------------------------------------------------------------------


class TestVision:
    def test_vision_only_picks_cheapest_vision_model(self):
        """With just ``vision`` at floor 0.7, every vision-capable
        model scores 100. Tiebreak by cost → flash-lite wins."""
        pick = select(TaskSpec(
            capabilities=("vision",),
            quality_floor=0.7,
        ))
        assert pick.model.vision is True
        # Cheapest vision-capable survivor.
        assert pick.model.cost_tier == "cheap"


# ---------------------------------------------------------------------------
# Long-context scenarios
# ---------------------------------------------------------------------------


class TestLongContext:
    def test_long_context_excludes_gpt_4o(self):
        """gpt-4o has 128K context — long_context score = 12 — so
        it fails a 0.7 floor on long_context."""
        pick = select(TaskSpec(
            capabilities=("long_context",),
            quality_floor=0.7,
        ))
        # Many candidates tie at 100; tiebreak picks cheapest.
        assert pick.model.long_context_tokens >= 700_000
        assert pick.model.model_id != "gpt-4o"
        assert pick.model.model_id != "claude-haiku-4-5-20251001"

    def test_long_context_plus_vision(self):
        """Combining long_context + vision still leaves a big survivor
        pool — all tied on score, cheapest wins."""
        pick = select(TaskSpec(
            capabilities=("long_context", "vision"),
            quality_floor=0.7,
        ))
        assert pick.model.vision is True
        assert pick.model.long_context_tokens >= 700_000
        assert pick.model.cost_tier == "cheap"


# ---------------------------------------------------------------------------
# Latency scenarios
# ---------------------------------------------------------------------------


class TestLatency:
    def test_tight_latency_budget_excludes_opus(self):
        """A 1000ms latency budget excludes Opus 4.6 (2500ms) and
        leaves only the sub-1s models."""
        pick = select(TaskSpec(
            capabilities=("reasoning",),
            quality_floor=0.7,
            latency_budget_ms=1000,
        ))
        assert pick.model.latency_p50_ms <= 1000
        assert pick.model.model_id != "claude-opus-4-6"

    def test_o3_excluded_under_3s_budget(self):
        """o3 sits at 4000ms p50 — any budget below 3s excludes it
        even though it's the reasoning champion."""
        pick = select(TaskSpec(
            capabilities=("reasoning",),
            quality_floor=0.85,
            latency_budget_ms=3000,
            cost_budget_usd=100.0,
        ))
        assert pick.model.model_id != "o3"


# ---------------------------------------------------------------------------
# Health-aware filtering (Phase 3 integration point)
# ---------------------------------------------------------------------------


class TestHealthFilter:
    def test_unhealthy_primary_excluded(self):
        """When the health map marks a model as non-HEALTHY, the
        router must exclude it and pick from the remaining pool."""
        health = {"claude-opus-4-6": "billing_blocked"}
        pick = select(
            TaskSpec(
                capabilities=("reasoning",),
                quality_floor=0.9,
                cost_budget_usd=100.0,
            ),
            health=health,
        )
        assert pick.model.model_id != "claude-opus-4-6"
        # Next best is either Opus 4 legacy (reasoning=95) or o3 (95)
        # — both clear the floor.
        assert pick.model.reasoning_score >= 90

    def test_none_health_map_treats_all_as_healthy(self):
        """Passing ``health=None`` is the Phase 2 path — no breaker
        integration yet, so every model is treated as available."""
        pick = select(
            TaskSpec(capabilities=("reasoning",), quality_floor=0.9,
                     cost_budget_usd=100.0),
            health=None,
        )
        assert pick.model.model_id == "claude-opus-4-6"


# ---------------------------------------------------------------------------
# Over-constrained fallback
# ---------------------------------------------------------------------------


class TestFallbackWhenOverConstrained:
    def test_impossible_cost_budget_degrades_to_advanced_tier(self):
        """A $0.001 cost ceiling filters out every model. The router
        must degrade to the registry's ``advanced`` tier default and
        flag the reason as ``fallback_chain`` so operators see how
        often the filter over-constrains."""
        from cyrenza.llm.registry import TIER_DEFAULTS
        pick = select(TaskSpec(cost_budget_usd=0.001))
        assert pick.selection_reason == "fallback_chain"
        # Pin against the live registry rather than a hard-coded string
        # so demo-eve hot-patches (2026-04-20 flipped this to gpt-4o
        # while Anthropic credits were dry) don't break the contract.
        assert pick.model.model_id == TIER_DEFAULTS["advanced"]
        assert pick.score == 0.0

    def test_typo_capability_filters_everything(self):
        """Unknown capability scores 0 for every model — the floor
        filter rejects everything. Router degrades gracefully
        instead of raising."""
        pick = select(TaskSpec(
            capabilities=("not-a-real-cap",),
            quality_floor=0.5,
        ))
        assert pick.selection_reason == "fallback_chain"


# ---------------------------------------------------------------------------
# Candidate contract
# ---------------------------------------------------------------------------


class TestCandidateContract:
    def test_select_always_returns_candidate(self):
        """No input combination raises — ``select`` is the router's
        "always return something runnable" contract."""
        for spec in [
            TaskSpec(),
            TaskSpec(cost_budget_usd=0.00001),
            TaskSpec(latency_budget_ms=1),
            TaskSpec(capabilities=("unknown",)),
            TaskSpec(quality_floor=1.5),  # impossible floor
        ]:
            pick = select(spec)
            assert isinstance(pick, Candidate)
            assert pick.model is not None
            assert pick.selection_reason in (
                "capability_match", "cost_ceiling", "quality_floor",
                "tenant_pin", "fallback_chain", "legacy_tier_default",
            )

    def test_candidate_is_frozen(self):
        pick = select(TaskSpec())
        with pytest.raises(Exception):
            pick.score = 999.0  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Determinism
# ---------------------------------------------------------------------------


class TestDeterminism:
    def test_same_spec_same_pick(self):
        """Selection must be reproducible — the tiebreak key is
        (price, latency, model_id) with no randomness. Run twice,
        get the same model."""
        spec = TaskSpec(
            capabilities=("reasoning", "tool_use"),
            quality_floor=0.85,
            cost_budget_usd=100.0,
        )
        picks = [select(spec).model.model_id for _ in range(5)]
        assert len(set(picks)) == 1, f"Non-deterministic picks: {picks}"
