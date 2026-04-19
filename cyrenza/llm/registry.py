"""
Model registry — maps capability tiers to concrete models.
Adding a new model = adding a dict entry. No code change needed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ModelInfo:
    model_id: str
    provider: str           # "anthropic", "openai", "google"
    display_name: str
    context_window: int
    max_output_tokens: int
    input_price_per_m: float   # $ per 1M input tokens
    output_price_per_m: float  # $ per 1M output tokens
    supports_tools: bool = True
    supports_streaming: bool = True
    supports_thinking: bool = False
    supports_adaptive_thinking: bool = False  # Opus 4.6 / Sonnet 4.6 — uses effort instead of budget_tokens
    # Tier F1 — provider-level ephemeral prompt-prefix cache.
    # Anthropic ≥ 0.40 supports the cache_control block; OpenAI +
    # Google don't have an equivalent we rely on here (OpenAI's
    # implicit prompt cache + Google's context caching are separate
    # plans). Setting this True has no behaviour impact on its own —
    # it gates callers that decide whether to build a cacheable
    # block-list system_prompt.
    supports_prompt_cache: bool = False


# =============================================================================
# All supported models — update this when new models release
# =============================================================================

MODELS: dict[str, ModelInfo] = {
    # --- Anthropic (Claude 4.6 / 4.5 family) ---
    "claude-opus-4-6": ModelInfo(
        model_id="claude-opus-4-6",
        provider="anthropic",
        display_name="Claude Opus 4.6",
        context_window=1_000_000,
        max_output_tokens=128_000,
        input_price_per_m=5.0,
        output_price_per_m=25.0,
        supports_thinking=True,
        supports_adaptive_thinking=True,
        supports_prompt_cache=True,
    ),
    "claude-sonnet-4-6": ModelInfo(
        model_id="claude-sonnet-4-6",
        provider="anthropic",
        display_name="Claude Sonnet 4.6",
        context_window=1_000_000,
        max_output_tokens=64_000,
        input_price_per_m=3.0,
        output_price_per_m=15.0,
        supports_thinking=True,
        supports_adaptive_thinking=True,
        supports_prompt_cache=True,
    ),
    "claude-haiku-4-5-20251001": ModelInfo(
        model_id="claude-haiku-4-5-20251001",
        provider="anthropic",
        display_name="Claude Haiku 4.5",
        context_window=200_000,
        max_output_tokens=64_000,
        input_price_per_m=1.0,
        output_price_per_m=5.0,
        supports_thinking=True,
        supports_prompt_cache=True,
    ),
    # Legacy — still available, kept for backward compat
    "claude-sonnet-4-20250514": ModelInfo(
        model_id="claude-sonnet-4-20250514",
        provider="anthropic",
        display_name="Claude Sonnet 4",
        context_window=200_000,
        max_output_tokens=64_000,
        input_price_per_m=3.0,
        output_price_per_m=15.0,
        supports_thinking=True,
        supports_prompt_cache=True,
    ),
    "claude-opus-4-20250514": ModelInfo(
        model_id="claude-opus-4-20250514",
        provider="anthropic",
        display_name="Claude Opus 4",
        context_window=200_000,
        max_output_tokens=32_000,
        input_price_per_m=15.0,
        output_price_per_m=75.0,
        supports_thinking=True,
        supports_prompt_cache=True,
    ),

    # --- OpenAI (GPT-5.4 / 4.1 / o-series) ---
    "gpt-5.4": ModelInfo(
        model_id="gpt-5.4",
        provider="openai",
        display_name="GPT-5.4",
        context_window=1_000_000,
        max_output_tokens=16_384,
        input_price_per_m=2.50,
        output_price_per_m=15.0,
    ),
    "gpt-5.4-mini": ModelInfo(
        model_id="gpt-5.4-mini",
        provider="openai",
        display_name="GPT-5.4 Mini",
        context_window=1_000_000,
        max_output_tokens=4_096,
        input_price_per_m=0.75,
        output_price_per_m=4.50,
    ),
    "gpt-5.4-nano": ModelInfo(
        model_id="gpt-5.4-nano",
        provider="openai",
        display_name="GPT-5.4 Nano",
        context_window=1_000_000,
        max_output_tokens=2_048,
        input_price_per_m=0.20,
        output_price_per_m=1.25,
    ),
    "o3": ModelInfo(
        model_id="o3",
        provider="openai",
        display_name="OpenAI o3",
        context_window=200_000,
        max_output_tokens=100_000,
        input_price_per_m=2.0,
        output_price_per_m=8.0,
        supports_thinking=True,
    ),
    "o4-mini": ModelInfo(
        model_id="o4-mini",
        provider="openai",
        display_name="OpenAI o4 Mini",
        context_window=200_000,
        max_output_tokens=100_000,
        input_price_per_m=1.10,
        output_price_per_m=4.40,
        supports_thinking=True,
    ),
    # Legacy — kept for backward compat and fallback
    "gpt-4.1": ModelInfo(
        model_id="gpt-4.1",
        provider="openai",
        display_name="GPT-4.1",
        context_window=1_000_000,
        max_output_tokens=32_768,
        input_price_per_m=2.0,
        output_price_per_m=8.0,
    ),
    "gpt-4.1-mini": ModelInfo(
        model_id="gpt-4.1-mini",
        provider="openai",
        display_name="GPT-4.1 Mini",
        context_window=1_000_000,
        max_output_tokens=32_768,
        input_price_per_m=0.40,
        output_price_per_m=1.60,
    ),
    "gpt-4.1-nano": ModelInfo(
        model_id="gpt-4.1-nano",
        provider="openai",
        display_name="GPT-4.1 Nano",
        context_window=1_000_000,
        max_output_tokens=16_384,
        input_price_per_m=0.10,
        output_price_per_m=0.40,
    ),
    "gpt-4o": ModelInfo(
        model_id="gpt-4o",
        provider="openai",
        display_name="GPT-4o",
        context_window=128_000,
        max_output_tokens=16_384,
        input_price_per_m=2.50,
        output_price_per_m=10.0,
    ),

    # --- Google (Gemini 2.5 / 3.1) ---
    "gemini-2.5-pro": ModelInfo(
        model_id="gemini-2.5-pro",
        provider="google",
        display_name="Gemini 2.5 Pro",
        context_window=1_000_000,
        max_output_tokens=65_536,
        input_price_per_m=1.25,
        output_price_per_m=10.0,
    ),
    "gemini-2.5-flash": ModelInfo(
        model_id="gemini-2.5-flash",
        provider="google",
        display_name="Gemini 2.5 Flash",
        context_window=1_000_000,
        max_output_tokens=65_536,
        input_price_per_m=0.30,
        output_price_per_m=2.50,
    ),
    "gemini-2.5-flash-lite": ModelInfo(
        model_id="gemini-2.5-flash-lite",
        provider="google",
        display_name="Gemini 2.5 Flash Lite",
        context_window=1_000_000,
        max_output_tokens=65_536,
        input_price_per_m=0.10,
        output_price_per_m=0.40,
    ),
}


# =============================================================================
# Capability tiers — agents reference these, not model IDs
# =============================================================================

TIER_DEFAULTS: dict[str, str] = {
    "basic":    "gpt-5.4-nano",
    "standard": "claude-haiku-4-5-20251001",
    "advanced": "claude-sonnet-4-6",
    "expert":   "claude-opus-4-6",
    "frontier": "claude-opus-4-6",
}

# Fallback chain: if primary fails, try these in order
FALLBACK_CHAINS: dict[str, list[str]] = {
    "anthropic": ["gpt-5.4", "gemini-2.5-pro"],
    "openai":    ["claude-sonnet-4-6", "gemini-2.5-pro"],
    "google":    ["claude-sonnet-4-6", "gpt-5.4"],
}

# Routing model — fast + cheap classification
ROUTING_MODEL = "gemini-2.5-flash"

# Background tasks — cheap, fast
BACKGROUND_MODEL = "claude-haiku-4-5-20251001"

# Long-context model — for 50+ page documents
LONG_CONTEXT_MODEL = "gemini-2.5-pro"
LONG_CONTEXT_THRESHOLD_TOKENS = 100_000


def resolve_model(capability_tier: str) -> ModelInfo:
    """Resolve a capability tier to a concrete model."""
    model_id = TIER_DEFAULTS.get(capability_tier, TIER_DEFAULTS["advanced"])
    return get_model(model_id)


def get_model(model_id: str) -> ModelInfo:
    """Get model info by ID. Falls back to default if unknown."""
    if model_id in MODELS:
        return MODELS[model_id]
    # Check if it's an alias (model_id might be the full versioned ID)
    for info in MODELS.values():
        if info.model_id == model_id:
            return info
    # Unknown model — return Sonnet as safe default
    return MODELS["claude-sonnet-4-6"]


def get_fallback_models(provider: str) -> list[ModelInfo]:
    """Get the fallback chain for a provider."""
    chain = FALLBACK_CHAINS.get(provider, [])
    return [get_model(mid) for mid in chain]


# Ordered tier ladder used by :func:`escalate_tier` — low to high
# capability. Kept in one place so synthesis + routing intelligence
# share the same escalation semantics.
_TIER_LADDER: tuple[str, ...] = (
    "basic", "standard", "advanced", "expert", "frontier",
)


def escalate_tier(current: str) -> str:
    """Return the next-higher tier above ``current``. At the top of
    the ladder, returns the same tier (no further escalation possible).

    Used by synthesis retry (Tranche 7) and model-routing intelligence
    (Tranche 11) so a quality-gate failure or confidence drop escalates
    to a more capable model without hard-coding the mapping at call
    sites.
    """
    try:
        idx = _TIER_LADDER.index(current)
    except ValueError:
        # Unknown tier — default to frontier on escalate; this is the
        # conservative outcome (higher cost, higher quality).
        return "frontier"
    if idx + 1 < len(_TIER_LADDER):
        return _TIER_LADDER[idx + 1]
    return current


def model_to_tier(model_id: str) -> str | None:
    """Inverse lookup — which capability tier does this model_id serve
    as the default for? Returns None for models that aren't a tier
    default (e.g. routing/background models)."""
    for tier, mid in TIER_DEFAULTS.items():
        if mid == model_id:
            return tier
    return None


def get_pricing(model_id: str) -> dict[str, float]:
    """Get pricing for a model. Used by billing."""
    model = get_model(model_id)
    return {
        "input": model.input_price_per_m / 1_000_000,
        "output": model.output_price_per_m / 1_000_000,
    }
