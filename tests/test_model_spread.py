"""2026-06-11 — spread across Azure deployments. One S0 project rate-limits
per deployment; pre-spread the fallback chain re-collapsed every entry to
the SAME primary deployment, so one rate-limit killed the whole chain."""

import pytest

from cyrenza.config import get_settings
from cyrenza.llm.registry import (
    get_fallback_models,
    get_model,
    live_equivalent_model,
)


@pytest.fixture
def spread_settings():
    s = get_settings()
    saved = (s.local_model, s.local_model_fallbacks, s.local_model_background,
             s.chat_provider)
    s.local_model = "DeepSeek-V4-Pro"
    s.local_model_fallbacks = "grok-4.3, Kimi-K2.6"
    s.local_model_background = "grok-4.3"
    s.chat_provider = ""
    yield s
    (s.local_model, s.local_model_fallbacks, s.local_model_background,
     s.chat_provider) = saved


class TestDeploymentSpread:
    def test_heavy_lane_models_collapse_to_primary(self, spread_settings):
        m = live_equivalent_model(get_model("claude-opus-4-6"))
        assert m.model_id == "DeepSeek-V4-Pro"
        assert m.provider == "openai"

    def test_background_class_routes_to_background_deployment(self, spread_settings):
        for mid in ("gpt-5.4-nano", "gpt-5.4-mini", "claude-haiku-4-5-20251001"):
            m = live_equivalent_model(get_model(mid))
            assert m.model_id == "grok-4.3", mid

    def test_deployment_ids_pass_through_unchanged(self, spread_settings):
        # The providers layer re-collapses every fallback model — identity
        # for deployment ids is what makes the chain actually walk them.
        from cyrenza.llm.registry import ModelInfo
        for dep in ("grok-4.3", "Kimi-K2.6", "DeepSeek-V4-Pro"):
            probe = ModelInfo(
                model_id=dep, provider="openai", display_name=dep,
                context_window=1, max_output_tokens=1,
                input_price_per_m=0, output_price_per_m=0,
            )
            assert live_equivalent_model(probe).model_id == dep

    def test_fallback_chain_walks_other_deployments(self, spread_settings):
        chain = get_fallback_models("openai")
        assert [m.model_id for m in chain] == ["grok-4.3", "Kimi-K2.6"]
        # And the re-collapse is a no-op on each:
        assert [live_equivalent_model(m).model_id for m in chain] == [
            "grok-4.3", "Kimi-K2.6",
        ]

    def test_no_fallbacks_env_keeps_static_chain_semantics(self, spread_settings):
        spread_settings.local_model_fallbacks = ""
        spread_settings.local_model_background = ""
        chain = get_fallback_models("openai")
        # Static chain entries re-collapse to the primary (pre-spread
        # behaviour, preserved when no spread is configured).
        assert all(
            live_equivalent_model(m).model_id == "DeepSeek-V4-Pro"
            for m in chain
        )
