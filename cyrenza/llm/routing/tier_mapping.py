"""Legacy ``capability_tier`` → :class:`TaskSpec` bridge.

Phase 2b wires the stream-level call site through
:func:`cyrenza.llm.routing.router.select`, but every agent YAML and
existing call site still speaks the older tier vocabulary
(``basic/standard/advanced/expert/frontier``). This module translates
the tier name into a TaskSpec with sensible defaults so the router
has a concrete scoring spec to work with.

Kept separate from ``router.py`` so the router stays a pure function
over a TaskSpec and the translation policy (how "standard" maps to
capability scores + budgets) lives somewhere a rubric-tweak can land
without touching the scorer. Phase 7 retires the tier vocabulary and
makes every caller build its own TaskSpec — at which point this
module shrinks to a compatibility shim.

The mapping is intentionally coarse: tiers are a five-point ladder,
TaskSpec is a richer description. We pick thresholds that keep the
router on the same model ``resolve_model(tier)`` would have picked
for *typical* inputs; divergences are the whole point of the Phase 2b
parity log and get tuned there.
"""

from __future__ import annotations

from cyrenza.llm.routing.task_spec import TaskSpec

# Tier → TaskSpec translation. The thresholds below are the starting
# point for the 72h parity window; expect them to drift as we see real
# traffic. Keep them in one place so a rubric tweak is a one-liner.
#
# Floor + capability choices roughly:
#
#   basic    → "low_cost" floor 0.9. Any cheap-tier model passes;
#              premium is explicitly excluded so a bug in the budget
#              math can't surface a premium pick here.
#   standard → "tool_use" floor 0.8. Background / batch-extraction
#              tasks that fan out tools but don't need Opus-class
#              reasoning — Haiku-class aggregates win.
#   advanced → "reasoning + tool_use" floor 0.85. The default chat
#              turn: Sonnet / GPT-5.4 band.
#   expert   → "reasoning + tool_use" floor 0.95. Opus-only.
#   frontier → same as expert today; diverges in Phase 6 when per-
#              tenant policy YAML can pin a frontier-only model.
_TIER_SPECS: dict[str, dict] = {
    "basic": {
        "capabilities": ("low_cost",),
        "quality_floor": 0.9,
        "cost_budget_usd": 0.15,
    },
    "standard": {
        "capabilities": ("tool_use",),
        "quality_floor": 0.8,
        "cost_budget_usd": 0.30,
    },
    "advanced": {
        "capabilities": ("reasoning", "tool_use"),
        "quality_floor": 0.85,
        "cost_budget_usd": 5.0,
    },
    "expert": {
        "capabilities": ("reasoning", "tool_use"),
        "quality_floor": 0.95,
        "cost_budget_usd": 10.0,
    },
    "frontier": {
        "capabilities": ("reasoning", "tool_use"),
        "quality_floor": 0.95,
        "cost_budget_usd": 10.0,
    },
}


def task_spec_from_tier(
    tier: str,
    *,
    tenant_id: str = "",
    agent_id: str = "",
) -> TaskSpec:
    """Return a TaskSpec approximating the legacy ``resolve_model(tier)``
    pick.

    Unknown tiers fall back to the "advanced" band — matches the legacy
    ``TIER_DEFAULTS.get(tier, TIER_DEFAULTS["advanced"])`` behaviour so
    the wrapper stays bug-compatible during the parity window.
    """
    config = _TIER_SPECS.get(tier, _TIER_SPECS["advanced"])
    return TaskSpec(
        capabilities=config["capabilities"],
        quality_floor=config["quality_floor"],
        cost_budget_usd=config["cost_budget_usd"],
        tenant_id=tenant_id,
        agent_id=agent_id,
    )
