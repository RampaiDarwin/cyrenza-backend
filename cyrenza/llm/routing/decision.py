"""RoutingDecision — the single structured record emitted per
executor.execute() call.

Every LLM stream attempt (primary + any fallbacks walked) produces
exactly one ``RoutingDecision``. It is the handoff point between the
executor, the structured-log emitter, the Prometheus counter, and the
OTel span. Downstream consumers (routing tuner, shadow diff, admin
dashboards) read it as their canonical input.

Phase 0 ships the dataclass + the two serializer helpers only. The
executor that builds one lands in Phase 1.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

Outcome = Literal["primary_hit", "fallback", "all_failed", "rejected"]
"""Four-state outcome enum.

``primary_hit`` — first-choice model succeeded.
``fallback`` — first choice failed, a fallback model served the turn.
``all_failed`` — every provider in the chain raised; surface
``AllProvidersFailedError`` to the caller.
``rejected`` — admission control or policy gate refused the request
before any provider was contacted.
"""


SelectionReason = Literal[
    "capability_match",
    "cost_ceiling",
    "quality_floor",
    "tenant_pin",
    "fallback_chain",
    "legacy_tier_default",
]
"""Why the router picked the active model.

``capability_match`` — matched TaskSpec capability scores (Phase 2).
``cost_ceiling`` — cheapest candidate above the quality floor.
``quality_floor`` — picked the premium tier to meet the floor.
``tenant_pin`` — tenant-level override forced this model.
``fallback_chain`` — primary failed; walked the fallback chain.
``legacy_tier_default`` — pre-Phase-2 path, resolved via TIER_DEFAULTS.
"""


@dataclass(frozen=True)
class RoutingDecision:
    """Canonical record of one LLM routing decision + its outcome.

    Immutable by construction. All time units are explicit in the field
    name (``_ms`` vs ``_seconds``) so downstream consumers can't confuse
    them. Optional fields default to ``None`` rather than ``0``/``""``
    to distinguish "not observed" from "observed and zero".
    """

    # --- Selection inputs -------------------------------------------------
    primary_provider: str
    """Provider the router first selected (anthropic | openai | google)."""

    primary_model_id: str
    """Model ID the router first selected."""

    selection_reason: SelectionReason = "legacy_tier_default"
    """Why the router made the primary pick. See ``SelectionReason``."""

    # --- Execution outcome ------------------------------------------------
    outcome: Outcome = "primary_hit"
    """Four-state result of the fallback walk."""

    active_provider: str = ""
    """Provider that actually served the stream. ``""`` when
    ``outcome='all_failed'`` or ``'rejected'``."""

    active_model_id: str = ""
    """Model ID that actually served the stream. ``""`` on total
    failure."""

    error_class: str = "none"
    """Typed exception class name from
    ``cyrenza.llm.routing.classifier`` (Phase 1). ``"none"`` when
    ``outcome='primary_hit'`` or ``'fallback'``."""

    attempt_count: int = 1
    """Number of provider attempts made (primary + walked fallbacks).
    Always ≥ 1 when a stream actually ran; ``0`` for ``rejected``."""

    # --- Observability ----------------------------------------------------
    latency_ms: float | None = None
    """Wall-clock ms between executor.execute() entry and first yielded
    event (or terminal raise). ``None`` until measurement lands."""

    cost_usd: float | None = None
    """Projected cost in USD for the active turn. ``None`` until usage
    event arrives from the provider."""

    # --- Tenancy ----------------------------------------------------------
    tenant_id: str = ""
    agent_id: str = ""

    # --- Free-form diagnostic ---------------------------------------------
    notes: tuple[str, ...] = field(default_factory=tuple)
    """Ordered trail of per-attempt notes ('anthropic: quota_exhausted',
    'openai: transient', 'google: ok') — useful for debugging without
    needing the full span tree. Tuple so the dataclass stays hashable."""

    # --- Serializers ------------------------------------------------------
    def to_span_attrs(self) -> dict[str, Any]:
        """Return the OTel span attribute dict for the ``llm.stream``
        span. Keys match
        :data:`cyrenza.observability.tracing.LLM_STREAM_SPAN_ATTR_KEYS`.
        ``None`` values are retained so the tracing ``set_attrs`` helper
        can skip them at emission time.
        """
        return {
            "cyrenza.primary_provider": self.primary_provider,
            "cyrenza.primary_model_id": self.primary_model_id,
            "cyrenza.active_provider": self.active_provider,
            "cyrenza.active_model_id": self.active_model_id,
            "cyrenza.outcome": self.outcome,
            "cyrenza.error_class": self.error_class,
            "cyrenza.selection_reason": self.selection_reason,
            "cyrenza.attempt_count": self.attempt_count,
            "cyrenza.cost_usd": self.cost_usd,
            "cyrenza.latency_ms": self.latency_ms,
            "cyrenza.tenant_id": self.tenant_id,
            "cyrenza.agent_id": self.agent_id,
            # Legacy alias preserved for Phase 0 back-compat — points at
            # whichever model actually served, with primary as fallback.
            "cyrenza.model_id": self.active_model_id or self.primary_model_id,
        }

    def to_log_dict(self) -> dict[str, Any]:
        """Return a structlog-friendly dict. Keys use snake_case (not
        dotted) so they survive structlog's processor chain cleanly.
        ``None`` values are dropped so log lines stay tight.
        """
        fields: dict[str, Any] = {
            "primary_provider": self.primary_provider,
            "primary_model_id": self.primary_model_id,
            "active_provider": self.active_provider,
            "active_model_id": self.active_model_id,
            "outcome": self.outcome,
            "error_class": self.error_class,
            "selection_reason": self.selection_reason,
            "attempt_count": self.attempt_count,
            "tenant_id": self.tenant_id,
            "agent_id": self.agent_id,
        }
        if self.latency_ms is not None:
            fields["latency_ms"] = self.latency_ms
        if self.cost_usd is not None:
            fields["cost_usd"] = self.cost_usd
        if self.notes:
            fields["notes"] = list(self.notes)
        return fields
