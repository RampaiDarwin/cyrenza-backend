"""Capability scoring rubric — the pure-function layer between
:class:`~cyrenza.llm.registry.ModelInfo`'s raw tags and the router's
scoring math.

Kept separate from ``registry.py`` so the registry stays about facts
(what a model is) and this module stays about policy (how much
"reasoning" we think it's worth). Bumping a score by ±5 is a YAML-ish
tweak; adding a new capability is a one-liner here.

Every public function is deterministic and side-effect-free. Testing
the rubric is a dict-comparison exercise; no monkeypatching needed.
"""

from __future__ import annotations

from cyrenza.llm.registry import ModelInfo

# ---------------------------------------------------------------------------
# Known capabilities + how to score each
# ---------------------------------------------------------------------------

# Canonical capability names. Kept as a frozenset so the router can
# ask "is this a real capability name?" cheaply — unknown names fall
# back to a zero score instead of silently matching.
KNOWN_CAPABILITIES: frozenset[str] = frozenset(
    {
        "reasoning",
        "tool_use",
        "vision",
        "long_context",
        "low_latency",
        "low_cost",
    }
)


def score_capability(model: ModelInfo, capability: str) -> int:
    """Return the model's 0–100 score for ``capability``.

    Unknown capability names return ``0`` so a typo in the TaskSpec
    can't silently match everything. The scoring heuristics are:

    - ``reasoning`` → raw ``reasoning_score``.
    - ``tool_use``  → raw ``tool_use_score``.
    - ``vision``    → 100 if the model accepts images, else 0.
    - ``long_context`` → saturates at 100 once a model advertises
      ≥ 1M token context; scales linearly below.
    - ``low_latency``  → inverse-linear on ``latency_p50_ms`` with
      anchor points at 300ms (100) and 5000ms (0).
    - ``low_cost``  → ``cheap``→100, ``mid``→60, ``premium``→20.
    """
    if capability == "reasoning":
        return int(model.reasoning_score)
    if capability == "tool_use":
        return int(model.tool_use_score)
    if capability == "vision":
        return 100 if model.vision else 0
    if capability == "long_context":
        # 1M context saturates — below that, linearly scaled.
        return min(100, int(model.long_context_tokens / 10_000))
    if capability == "low_latency":
        # 300ms → 100, 5000ms → 0; linear between.
        if model.latency_p50_ms <= 300:
            return 100
        if model.latency_p50_ms >= 5000:
            return 0
        span = 5000 - 300
        return int(round(100 * (5000 - model.latency_p50_ms) / span))
    if capability == "low_cost":
        return {"cheap": 100, "mid": 60, "premium": 20}.get(model.cost_tier, 0)
    # Unknown capability — zero, so a TaskSpec with a typo doesn't
    # silently pass every candidate. The router's filter will then
    # reject every model and fall back to the registry's legacy
    # tier default, which is the safe failure mode.
    return 0


def satisfies_floor(
    model: ModelInfo,
    capabilities: tuple[str, ...],
    quality_floor: float,
) -> bool:
    """Return True iff ``model`` scores ≥ ``quality_floor * 100``
    on *every* listed capability. Empty ``capabilities`` ⇒ True
    (no hard requirements)."""
    threshold = int(round(quality_floor * 100))
    return all(score_capability(model, cap) >= threshold for cap in capabilities)


def aggregate_score(
    model: ModelInfo,
    capabilities: tuple[str, ...],
) -> float:
    """Sum of per-capability scores. Used as the tiebreaker when
    multiple candidates all clear the quality floor — the one with
    the highest aggregate wins. Returns 0.0 when no capabilities are
    listed so the caller can fall back to a price/latency tiebreaker."""
    if not capabilities:
        return 0.0
    return float(sum(score_capability(model, cap) for cap in capabilities))
