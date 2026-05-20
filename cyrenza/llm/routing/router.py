"""Router — picks the best model for a :class:`TaskSpec`.

Pure function. No I/O, no tracing, no logging. The executor owns
emission; the router owns selection. Keeping the two separate means
the router is trivially unit-testable (build a TaskSpec, call
``select``, assert the model_id) and the executor is trivially
swap-testable (install a stub ``select`` to force a given pick).

Selection algorithm:

    1. Filter the registry by hard requirements — latency budget,
       cost budget, and the quality floor per requested capability.
       Also drop anything the ``health`` map marks non-HEALTHY
       (the Phase 3 Redis aggregator hands this dict in; Phase 2
       passes ``None`` which means "everything is healthy").
    2. If nothing survives, degrade to the registry's tier default
       and flag the reason as ``fallback_chain``. This keeps the
       router from hard-failing when a legal/compliance task spec
       over-constrains the candidate list.
    3. Score survivors via
       :func:`cyrenza.llm.routing.capabilities.aggregate_score`.
    4. Break ties deterministically — by raw input price (cheaper
       first), then by ``latency_p50_ms`` (faster first), then by
       ``model_id`` (lexicographic) so the pick is reproducible.

The ``health`` dict is the Phase 3 integration point. Phase 2 callers
pass ``None``; the Redis aggregator will start feeding a real map in
Phase 3 without any API change here.
"""

from __future__ import annotations

from dataclasses import dataclass

from cyrenza.llm.registry import MODELS, ModelInfo, resolve_model
from cyrenza.llm.routing.capabilities import aggregate_score, satisfies_floor
from cyrenza.llm.routing.decision import SelectionReason
from cyrenza.llm.routing.task_spec import TaskSpec

# ---------------------------------------------------------------------------
# Health state sentinel
# ---------------------------------------------------------------------------

# The Phase 3 aggregator will populate real states. Until it lands,
# the router treats ``None`` (or absence from the map) as HEALTHY and
# any explicit non-HEALTHY state as "exclude from candidate list".
HEALTHY = "healthy"


@dataclass(frozen=True)
class Candidate:
    """The router's output — the picked model plus the reason.

    Frozen because it's consumed by the executor without mutation;
    freezing means the executor can hash it into structured log lines
    and Prometheus labels without worrying about late changes.
    """

    model: ModelInfo
    selection_reason: SelectionReason
    score: float
    """Aggregate capability score for the pick. 0.0 when no
    capabilities were requested (the spec was pure cost/latency)."""


# ---------------------------------------------------------------------------
# Selection primitives
# ---------------------------------------------------------------------------


def _projected_cost_usd(model: ModelInfo, spec: TaskSpec) -> float:
    """Rough upper-bound cost for a turn using ``model``.

    We assume the caller might consume the full ``context_window`` on
    input and the full ``max_output_tokens`` on output — pessimistic
    but stable. A tighter estimate would need the caller to pass
    actual token projections; Phase 5's admission controller does
    exactly that.
    """
    input_fraction = model.context_window / 1_000_000
    output_fraction = model.max_output_tokens / 1_000_000
    return model.input_price_per_m * input_fraction + model.output_price_per_m * output_fraction


def _is_healthy(model_id: str, health: dict[str, str] | None) -> bool:
    """``None`` health map ⇒ everything healthy. Explicit entries
    gate; missing keys default to healthy so a partial aggregator
    view doesn't accidentally blacklist candidates it hasn't seen."""
    if health is None:
        return True
    state = health.get(model_id, HEALTHY)
    return state == HEALTHY


def _filter_candidates(
    spec: TaskSpec,
    registry: dict[str, ModelInfo],
    health: dict[str, str] | None,
) -> list[ModelInfo]:
    """Apply all hard filters and return the survivors."""
    survivors: list[ModelInfo] = []
    for model in registry.values():
        if not _is_healthy(model.model_id, health):
            continue
        if model.latency_p50_ms > spec.latency_budget_ms:
            continue
        if _projected_cost_usd(model, spec) > spec.cost_budget_usd:
            continue
        if not satisfies_floor(model, spec.capabilities, spec.quality_floor):
            continue
        survivors.append(model)
    return survivors


def _tiebreak_key(model: ModelInfo, spec: TaskSpec) -> tuple:
    """Deterministic ordering for survivors with equal aggregate score.

    Cheaper first (operators prefer the low-cost option when quality
    is tied), then lower latency, then alphabetical model_id. The
    lexicographic tail is what makes the pick reproducible across
    Python versions + dict-ordering quirks.
    """
    return (
        model.input_price_per_m,
        model.latency_p50_ms,
        model.model_id,
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def select(
    spec: TaskSpec,
    registry: dict[str, ModelInfo] | None = None,
    health: dict[str, str] | None = None,
) -> Candidate:
    """Pick the best model for ``spec``.

    Never raises — the router's contract is "always return a
    Candidate". When every candidate is filtered out, the router
    degrades to the registry's ``advanced`` tier default with
    ``selection_reason='fallback_chain'`` so the caller still gets
    a runnable model. The RoutingDecision will carry the degraded
    reason so operators can see how often the filter blew through
    its survivors.
    """
    reg = registry if registry is not None else MODELS

    survivors = _filter_candidates(spec, reg, health)
    if not survivors:
        # Over-constrained spec — fall back to the legacy tier default.
        # This keeps the router live under pathological inputs (e.g.
        # an agent asks for vision + long_context + $0.01 budget)
        # instead of raising and forcing every caller to handle it.
        default = resolve_model("advanced")
        return Candidate(
            model=default,
            selection_reason="fallback_chain",
            score=0.0,
        )

    # Score every survivor on the requested capabilities. If the
    # spec named no capabilities (pure cost/latency routing), every
    # score is 0 and the tiebreak key drives the pick — cheapest
    # survivor wins. That's the right behaviour for "anything cheap
    # that's up" tasks.
    scored: list[tuple[ModelInfo, float]] = [(m, aggregate_score(m, spec.capabilities)) for m in survivors]
    max_score = max(s for _, s in scored)
    top = [m for m, s in scored if s == max_score]
    top.sort(key=lambda m: _tiebreak_key(m, spec))
    best = top[0]

    # Reason attribution: if the spec carried capabilities we picked
    # by capability; if it was pure cost/latency we picked by cost.
    # quality_floor is the marker for "we clamped to the premium
    # tier" — today that surfaces when the floor is high (≥ 0.9)
    # and knocks out everyone but the premium pick.
    reason: SelectionReason
    if spec.capabilities and spec.quality_floor >= 0.9:
        reason = "quality_floor"
    elif spec.capabilities:
        reason = "capability_match"
    else:
        reason = "cost_ceiling"

    return Candidate(model=best, selection_reason=reason, score=max_score)
