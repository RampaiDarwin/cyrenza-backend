"""TaskSpec — the input to :func:`cyrenza.llm.routing.router.select`.

Encapsulates what the caller *needs* from a model — required
capabilities, the quality floor, and the latency + cost budgets. The
router walks the registry, filters on the hard requirements, and
scores the survivors to pick the best match.

Kept deliberately lean and frozen: a TaskSpec is a pure description
of a decision's inputs, not a mutable policy object. Phase 2b builds
one per chat turn at ``pipeline/stream.py``; Phase 7 migrates the
remaining call sites.
"""

from __future__ import annotations

from dataclasses import dataclass

# A capability is a named requirement the model must satisfy. We keep
# this as a string tuple (not an enum) so new capabilities can land
# without a migration — today's rubric covers reasoning, tool_use,
# vision, long_context; Phase 6's policy YAML can add agent-specific
# shorthand without a code change.
Capability = str


@dataclass(frozen=True)
class TaskSpec:
    """Declarative description of a routing decision's inputs.

    Frozen so the spec can't drift between ``select`` and the
    downstream ``RoutingDecision`` emission — the selection reason +
    the inputs that produced it stay in lockstep.
    """

    capabilities: tuple[Capability, ...] = ()
    """Hard capability requirements. Every survivor must score at
    least ``quality_floor * 100`` on each listed capability. An empty
    tuple skips the capability filter entirely — useful for trivial
    classification where "anything cheap that's up" is fine."""

    quality_floor: float = 0.7
    """Minimum per-capability score (0.0–1.0) a survivor must clear.
    Expressed as a fraction of the 0–100 rubric — 0.7 ⇒ a survivor
    needs ≥ 70 on every listed capability. Too low a floor means
    cheap/fast models win every time; too high means the router
    always picks Opus. 0.7 is the sensible default for production
    chat turns; background / classification tasks drop it to 0.5."""

    latency_budget_ms: int = 10_000
    """Upper bound on acceptable p50 TTFT latency. Models with
    ``latency_p50_ms`` above this budget are excluded before
    scoring. Default is 10s — wide enough that only the slowest
    reasoning-tuned models blow through it."""

    cost_budget_usd: float = 1.0
    """Upper bound on projected cost per turn (USD). The router
    estimates cost as ``input_price_per_m * (context/1M) +
    output_price_per_m * (max_output/1M)`` and filters out
    candidates above the budget. Default of $1 fits a heavy chat
    turn comfortably; background classifiers pass 0.05."""

    # ---- Tenancy ------------------------------------------------------
    tenant_id: str = ""
    agent_id: str = ""
    """Tenancy hooks. Phase 2 uses these only as RoutingDecision
    attribution; Phase 6's policy layer consults them for per-tenant
    pins. Today they're inert — pass whatever the caller has."""
