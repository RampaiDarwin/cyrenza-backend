"""
Model registry — maps capability tiers to concrete models.
Adding a new model = adding a dict entry. No code change needed.
"""

from __future__ import annotations

from dataclasses import dataclass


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

# 2026-06-06 / 2026-06-26 — heavy tiers restored to Claude (live via Bedrock).
# The credit-dead window pointed every tier at OpenAI; that collapsed
# advanced/expert/frontier ALL onto gpt-5.4 and ERASED the tier distinction —
# expert could never reach Opus, so synthesis tier-escalation was a no-op. With
# Bedrock live, the heavy tiers point back at their real Claude ids and
# live_equivalent_model maps each to the matching Bedrock inference profile
# (Sonnet / Opus). basic + standard stay gpt-5.4 nano/mini stand-ins —
# live_equivalent_model maps BOTH to Haiku on Bedrock (the cheap classify /
# background lane). FULLY REVERSIBLE: on a non-Bedrock/non-Gemini config the
# _DEAD_PROVIDER_REDIRECT below carries the claude ids back to a live OpenAI model.
TIER_DEFAULTS: dict[str, str] = {
    "basic":    "gpt-5.4-nano",
    "standard": "gpt-5.4-mini",
    "advanced": "claude-sonnet-4-6",
    "expert":   "claude-opus-4-6",
    "frontier": "claude-opus-4-6",
}

# Fallback chain: if primary fails, try these in order. Cross-provider
# fallback is pointless while Anthropic + Google are down, so fall back
# WITHIN OpenAI. The anthropic/google keys still map to OpenAI so any
# legacy path that resolves a Claude/Gemini model still lands on a live
# provider instead of erroring.
FALLBACK_CHAINS: dict[str, list[str]] = {
    "openai":    ["gpt-5.4-mini", "gpt-4o"],
    "anthropic": ["gpt-5.4", "gpt-5.4-mini"],
    "google":    ["gpt-5.4", "gpt-5.4-mini"],
}

# Routing model — fast + cheap classification (LLM-tier fallback; routing
# is primarily embedding-based). Gemini is quota-dead → OpenAI nano.
ROUTING_MODEL = "gpt-5.4-nano"

# Background tasks — cheap, fast (intent classifier, correction detector,
# digests). Claude Haiku is credit-dead → OpenAI mini.
BACKGROUND_MODEL = "gpt-5.4-mini"

# Long-context model — for 50+ page documents. Gemini-pro is quota-dead;
# gpt-5.4 carries a 1M-token window, so it covers this slot too.
LONG_CONTEXT_MODEL = "gpt-5.4"
LONG_CONTEXT_THRESHOLD_TOKENS = 100_000


def resolve_model(capability_tier: str) -> ModelInfo:
    """Resolve a capability tier to a concrete model."""
    model_id = TIER_DEFAULTS.get(capability_tier, TIER_DEFAULTS["advanced"])
    return get_model(model_id)


# 2026-06-07 — Anthropic + Google are billing-dead (no credits / quota
# exhausted) and won't return soon. Many specs hardcode concrete model ids
# rather than capability tiers — notably ALL 35 reviewer YAMLs pin
# ``claude-opus-4-6`` — so every such call tried a dead provider as
# "primary", burned a failed request + retry-backoff, and occasionally
# exhausted the whole chain into a degraded "all providers unavailable".
# Until credits return, transparently route dead-provider model ids to
# their live OpenAI equivalent. Empty this map when Anthropic/Google
# billing is restored (one edit, fully reversible).
_DEAD_PROVIDER_REDIRECT: dict[str, str] = {
    "claude-opus-4-6": "gpt-5.4",
    "claude-opus-4-20250514": "gpt-5.4",
    "claude-sonnet-4-6": "gpt-5.4",
    "claude-sonnet-4-20250514": "gpt-5.4",
    "claude-haiku-4-5-20251001": "gpt-5.4-mini",
    # 2026-06-10: Gemini is ALIVE again (working free-tier key + CHAT_PROVIDER=gemini).
    # Do NOT redirect Gemini ids to OpenAI — that capped synthesis max_tokens at
    # gpt-5.4-mini's 4096 (truncating memos at ~6/10 sections) while the call ran on
    # real Gemini. Claude/OpenAI remain credit-dead; restore these lines only if the
    # Gemini quota lapses again.
    # "gemini-2.5-pro": "gpt-5.4",
    # "gemini-2.5-flash": "gpt-5.4-mini",
    # "gemini-2.5-flash-lite": "gpt-5.4-nano",
}


def get_model(model_id: str) -> ModelInfo:
    """Get model info by ID. Falls back to default if unknown.

    Pure lookup — does NOT redirect dead providers, so pricing, tokenizer,
    eval baselines, and display labels keep the real model's identity. The
    billing-dead → live redirect happens at CALL time via
    :func:`live_equivalent_model` (applied inside stream_with_fallback).
    """
    if model_id in MODELS:
        return MODELS[model_id]
    # Check if it's an alias (model_id might be the full versioned ID)
    for info in MODELS.values():
        if info.model_id == model_id:
            return info
    # Unknown model — return Sonnet as safe default
    return MODELS["claude-sonnet-4-6"]


def live_equivalent_model(model: ModelInfo) -> ModelInfo:
    """Map a requested model to the one a live provider will actually serve.

    Applied at CALL time (stream_with_fallback) so an actual LLM call never
    tries a dead provider as primary — while get_model stays a pure lookup
    that preserves real identities for pricing / tokenizer / eval.

    Order:
      1. If ``chat_provider == "gemini"``, EVERY call routes to Gemini via its
         OpenAI-compatible endpoint (keyed by GOOGLE_API_KEY) — the free-tier
         path. Prices are 0 (free tier).
      2. Else if ``local_model`` is configured (Ollama / local OpenAI-compatible
         endpoint), EVERY call routes to it via the OpenAI provider.
      3. Else apply ``_DEAD_PROVIDER_REDIRECT`` (empty when credits return).
      4. Else return the model unchanged.
    """
    try:
        from cyrenza.config import get_settings

        s = get_settings()
    # rationale: settings access is best-effort; fall through to the redirect map on any error
    except Exception:
        s = None

    if s is not None:
        if (getattr(s, "chat_provider", "") or "").strip().lower() == "gemini":
            mid = getattr(s, "chat_model_gemini", "") or "gemini-2.0-flash"
            return ModelInfo(
                model_id=mid,
                provider="openai",  # OpenAIProvider targets the Gemini compat endpoint
                display_name=f"Gemini ({mid})",
                context_window=1_000_000,
                # 2026-06-10: was 8_192 — it silently strangled synthesis output
                # (memos truncated ~6k tokens) regardless of the registry's real
                # per-model caps. Gemini 2.5 models support 65k output; the
                # synthesis out_cap (16k) governs the actual request.
                max_output_tokens=65_536,
                input_price_per_m=0.0,
                output_price_per_m=0.0,
                supports_tools=True,
                supports_streaming=True,
            )
        local = (getattr(s, "local_model", "") or "").strip()
        if local:
            # 2026-06-11 — SPREAD ACROSS DEPLOYMENTS. One Azure S0 project
            # rate-limits per deployment, so routing every call to one
            # deployment self-throttles. Three lanes:
            #   * deployment ids pass through UNCHANGED (this makes the
            #     providers-layer re-collapse of fallback models a no-op,
            #     so the chain genuinely walks alternate deployments);
            #   * background-class ids (intent classifier, titles, optional
            #     sections, correction detector) route to
            #     LOCAL_MODEL_BACKGROUND when set — classifier chatter
            #     stops competing with the heavy lane's TPM;
            #   * everything else routes to LOCAL_MODEL (the heavy lane).
            fallbacks = [
                d.strip() for d in
                (getattr(s, "local_model_fallbacks", "") or "").split(",")
                if d.strip()
            ]
            background = (
                getattr(s, "local_model_background", "") or ""
            ).strip()
            deployments = {local, background, *fallbacks} - {""}
            if model.model_id in deployments:
                return _local_deployment_info(model.model_id)
            if background and model.model_id in _BACKGROUND_CLASS_IDS:
                return _local_deployment_info(background)
            return _local_deployment_info(local)
        # 2026-06-26 — Bedrock branch, TIER-AWARE: map the REQUESTED model's
        # family/role (haiku / sonnet / opus) to the matching Claude-on-Bedrock
        # identity so tiers stay REAL on Bedrock instead of collapsing to one
        # model. Background/basic OpenAI tiers (gpt-5.4-nano routing, gpt-5.4-mini
        # background) → Haiku; advanced/long-context (gpt-5.4), sonnet, gemini,
        # and anything unknown → the Sonnet workhorse; opus/expert → Opus. The
        # per-family wire inference-profile id is applied at call time in
        # AnthropicProvider.stream. Reached only when neither chat_provider=gemini
        # NOR local_model is set, so the DeepSeek/Gemini paths above are
        # unaffected. The family ModelInfo preserves an honest identity for
        # pricing / tokenizer / telemetry. (Pre-2026-06-26 this collapsed EVERY
        # tier to bedrock_model_id, which made synthesis tier-escalation a no-op
        # and ran every background classifier on Sonnet.)
        if (getattr(s, "anthropic_transport", "") or "").strip().lower() == "bedrock":
            mid = (model.model_id or "").lower()
            if "haiku" in mid or "nano" in mid or "mini" in mid:
                fam = "claude-haiku-4-5-20251001"
            elif "opus" in mid:
                fam = "claude-opus-4-6"
            else:
                fam = "claude-sonnet-4-6"  # sonnet / gpt-5.4 / gemini / unknown
            return MODELS.get(fam, model)
    target = _DEAD_PROVIDER_REDIRECT.get(model.model_id)
    return MODELS.get(target, model) if target else model


def chat_provider_configured(settings) -> bool:
    """True when the chat provider the agentic loop will actually use is
    reachable by configuration — an API key is present, or a keyless local
    OpenAI-compatible endpoint is set.

    Single source of truth for the boot preflight (`app.py`) and the
    `/health` + `/readyz` probes, so "can we even talk to a model?" is
    answered the same way everywhere.
    """
    cp = (getattr(settings, "chat_provider", "") or "").strip().lower()
    if cp == "gemini":
        return bool(getattr(settings, "google_api_key", ""))
    if (getattr(settings, "local_model", "") or "").strip():
        return True  # local OpenAI-compatible endpoint needs no key
    return bool(
        getattr(settings, "anthropic_api_key", "")
        or getattr(settings, "openai_api_key", "")
        or getattr(settings, "google_api_key", "")
    )


def _local_deployment_info(deployment: str) -> ModelInfo:
    """ModelInfo for an OpenAI-compatible hosted deployment (Azure AI
    Foundry partner models — DeepSeek / Grok / Kimi — or a local Ollama
    model). 128k/16k caps probe-verified against the Azure deployments;
    16k matches the synthesis out_cap."""
    return ModelInfo(
        model_id=deployment,
        provider="openai",  # routed through OpenAIProvider -> openai_base_url
        display_name=f"Local ({deployment})",
        context_window=128_000,
        max_output_tokens=16_384,
        input_price_per_m=0.0,
        output_price_per_m=0.0,
        supports_tools=True,
        supports_streaming=True,
    )


# Model ids whose call sites are background chores (intent classifier,
# title generation, optional-section picker, correction detector, digests).
# When LOCAL_MODEL_BACKGROUND is set these route to the background
# deployment instead of the heavy lane.
_BACKGROUND_CLASS_IDS: frozenset[str] = frozenset({
    "gpt-5.4-nano",            # ROUTING_MODEL + tier "basic"
    "gpt-5.4-mini",            # BACKGROUND_MODEL + tier "standard"
    "claude-haiku-4-5-20251001",  # registry key for Haiku call sites
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
})


def get_fallback_models(provider: str) -> list[ModelInfo]:
    """Get the fallback chain for a provider.

    2026-06-11: when LOCAL_MODEL fronts an OpenAI-compatible endpoint, the
    static chain is useless (its entries re-collapse to the same primary
    deployment — one rate-limit killed the whole chain). With
    LOCAL_MODEL_FALLBACKS set, the chain walks the OTHER deployments on
    the same endpoint instead.
    """
    try:
        from cyrenza.config import get_settings
        s = get_settings()
    # rationale: settings access is best-effort; fall through to the static chain
    except Exception:
        s = None
    if s is not None and (getattr(s, "local_model", "") or "").strip():
        fallbacks = [
            d.strip() for d in
            (getattr(s, "local_model_fallbacks", "") or "").split(",")
            if d.strip()
        ]
        if fallbacks:
            return [_local_deployment_info(d) for d in fallbacks]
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
    # Ceiling — already at the top tier. Return the same tier (principle #8:
    # never downgrade) but make the ceiling hit observable (R4). Best-effort:
    # a metrics failure must never break the synthesis hot path.
    try:
        from cyrenza.observability.metrics import record_escalate_tier_ceiling_hit
        record_escalate_tier_ceiling_hit(tier=current)
    except Exception:  # rationale: observability is best-effort; never break escalate
        pass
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
