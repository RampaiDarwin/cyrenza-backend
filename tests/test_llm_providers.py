"""
LLM provider tests — model registry, tier resolution, provider events, fallback.
"""

from __future__ import annotations

import pytest

from cyrenza.llm.registry import (
    MODELS,
    TIER_DEFAULTS,
    FALLBACK_CHAINS,
    ROUTING_MODEL,
    BACKGROUND_MODEL,
    ModelInfo,
    resolve_model,
    get_model,
    get_fallback_models,
    get_pricing,
)


# =============================================================================
# Model Registry
# =============================================================================

class TestModelRegistry:
    def test_all_models_have_required_fields(self):
        for model_id, info in MODELS.items():
            assert info.model_id, f"{model_id} missing model_id"
            assert info.provider in ("anthropic", "openai", "google"), f"{model_id} invalid provider"
            assert info.display_name, f"{model_id} missing display_name"
            assert info.context_window > 0, f"{model_id} invalid context_window"
            assert info.max_output_tokens > 0, f"{model_id} invalid max_output_tokens"
            assert info.input_price_per_m >= 0, f"{model_id} invalid input price"
            assert info.output_price_per_m >= 0, f"{model_id} invalid output price"

    def test_all_three_providers_represented(self):
        providers = {info.provider for info in MODELS.values()}
        assert "anthropic" in providers
        assert "openai" in providers
        assert "google" in providers

    def test_model_count(self):
        assert len(MODELS) >= 10  # At least 10 models configured


# =============================================================================
# Tier Resolution
# =============================================================================

class TestTierResolution:
    def test_basic_tier(self):
        model = resolve_model("basic")
        assert model.provider == "openai"
        assert "nano" in model.model_id.lower() or "mini" in model.model_id.lower()

    def test_standard_tier(self):
        model = resolve_model("standard")
        assert model.provider == "anthropic"
        assert "haiku" in model.model_id.lower()

    def test_advanced_tier(self):
        model = resolve_model("advanced")
        assert model.provider == "anthropic"
        assert "sonnet" in model.model_id.lower()

    def test_expert_tier(self):
        model = resolve_model("expert")
        # Expert maps to same as advanced (Sonnet) — can be upgraded later
        assert model.provider == "anthropic"

    def test_frontier_tier(self):
        model = resolve_model("frontier")
        assert model.provider == "anthropic"
        assert "opus" in model.model_id.lower()

    def test_unknown_tier_defaults_to_advanced(self):
        model = resolve_model("nonexistent_tier")
        assert model.model_id == resolve_model("advanced").model_id

    def test_all_tiers_resolve(self):
        for tier in TIER_DEFAULTS:
            model = resolve_model(tier)
            assert model is not None
            assert model.model_id in MODELS or any(m.model_id == model.model_id for m in MODELS.values())


# =============================================================================
# Model Lookup
# =============================================================================

class TestModelLookup:
    def test_get_known_model(self):
        model = get_model("claude-sonnet-4-20250514")
        assert model.provider == "anthropic"
        assert model.display_name == "Claude Sonnet 4"

    def test_get_unknown_model_returns_default(self):
        model = get_model("totally-unknown-model-xyz")
        # Should return Sonnet as safe default
        assert model.provider == "anthropic"
        assert "sonnet" in model.model_id.lower()

    def test_get_model_by_full_api_id(self):
        """Some models have a short key and a longer model_id."""
        model = get_model("gemini-2.5-pro")
        assert model.provider == "google"


# =============================================================================
# Pricing
# =============================================================================

class TestPricing:
    def test_pricing_per_model(self):
        pricing = get_pricing("claude-opus-4-20250514")
        assert pricing["input"] > 0
        assert pricing["output"] > 0
        # Opus is expensive
        assert pricing["input"] > get_pricing("claude-sonnet-4-20250514")["input"]

    def test_pricing_unknown_model(self):
        pricing = get_pricing("unknown-model")
        assert pricing["input"] > 0  # Falls back to default (Sonnet)
        assert pricing["output"] > 0

    def test_haiku_cheaper_than_sonnet(self):
        haiku = get_pricing("claude-haiku-4-5-20251001")
        sonnet = get_pricing("claude-sonnet-4-20250514")
        assert haiku["input"] < sonnet["input"]
        assert haiku["output"] < sonnet["output"]

    def test_gemini_flash_cheapest(self):
        flash = get_pricing("gemini-2.5-flash")
        sonnet = get_pricing("claude-sonnet-4-20250514")
        assert flash["input"] < sonnet["input"]


# =============================================================================
# Fallback Chains
# =============================================================================

class TestFallbackChains:
    def test_anthropic_fallback_chain(self):
        fallbacks = get_fallback_models("anthropic")
        assert len(fallbacks) >= 2
        # Should include non-Anthropic models
        providers = {m.provider for m in fallbacks}
        assert "openai" in providers or "google" in providers

    def test_openai_fallback_chain(self):
        fallbacks = get_fallback_models("openai")
        assert len(fallbacks) >= 2
        providers = {m.provider for m in fallbacks}
        assert "anthropic" in providers

    def test_google_fallback_chain(self):
        fallbacks = get_fallback_models("google")
        assert len(fallbacks) >= 2

    def test_unknown_provider_empty_chain(self):
        fallbacks = get_fallback_models("nonexistent")
        assert fallbacks == []


# =============================================================================
# Special Models
# =============================================================================

class TestSpecialModels:
    def test_routing_model_is_fast_and_cheap(self):
        model = get_model(ROUTING_MODEL)
        assert model.provider == "google"
        assert model.input_price_per_m <= 0.5  # Very cheap

    def test_background_model_is_cheap(self):
        model = get_model(BACKGROUND_MODEL)
        assert model.input_price_per_m <= 1.0  # Cheap


# =============================================================================
# Provider Event Types
# =============================================================================

class TestProviderEvents:
    def test_block_start_creation(self):
        from cyrenza.llm.providers import BlockStart
        event = BlockStart("text")
        assert event.type == "content_block_start"
        assert event.block_type == "text"

    def test_block_delta_text(self):
        from cyrenza.llm.providers import BlockDelta
        event = BlockDelta("text_delta", text="Hello")
        assert event.type == "content_block_delta"
        assert event.delta_type == "text_delta"
        assert event.text == "Hello"

    def test_block_delta_tool(self):
        from cyrenza.llm.providers import BlockDelta
        event = BlockDelta("input_json_delta", partial_json='{"query":')
        assert event.partial_json == '{"query":'

    def test_block_stop(self):
        from cyrenza.llm.providers import BlockStop
        event = BlockStop()
        assert event.type == "content_block_stop"

    def test_message_end(self):
        from cyrenza.llm.providers import MessageEnd
        event = MessageEnd(stop_reason="end_turn", input_tokens=100, output_tokens=50)
        assert event.stop_reason == "end_turn"
        assert event.input_tokens == 100
        assert event.output_tokens == 50

    def test_message_end_tool_use(self):
        from cyrenza.llm.providers import MessageEnd
        event = MessageEnd(stop_reason="tool_use")
        assert event.stop_reason == "tool_use"
