"""Routing v2 executor — retry + fallback walk over an
:class:`~cyrenza.llm.routing.plan.ExecutionPlan`.

This is the single code path for "stream from the primary, retry on
transient failures, walk the fallback chain when things get durable."
It replaces the ~120-line monolith that lived inside
``stream_with_fallback`` in Phase 1 of the routing-v2 overhaul.

Contract:

  * Exactly one :class:`~cyrenza.llm.routing.decision.RoutingDecision`
    is emitted per ``execute`` call — as a structured log line, a
    Prometheus counter tick, and as attributes on the ``llm.stream``
    OpenTelemetry span.
  * Typed ``ProviderError`` subclasses (see
    :mod:`cyrenza.llm.routing.classifier`) drive the retry decision:
    ``TransientProviderError`` retries in-place; everything else
    skips retries and walks the fallback chain immediately.
  * The returned tuple matches the historical
    ``stream_with_fallback`` shape plus the decision record, so the
    shim in ``cyrenza.llm.providers`` can discard the last element
    and remain byte-compatible with callers.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import structlog

from cyrenza.config import get_settings
from cyrenza.exceptions import (
    AllProvidersFailedError,
    ProviderError,
    TransientProviderError,
)
from cyrenza.llm.registry import ModelInfo
from cyrenza.llm.routing import health_aggregator as ha
from cyrenza.llm.routing.classifier import wrap
from cyrenza.llm.routing.decision import RoutingDecision
from cyrenza.llm.routing.plan import ExecutionPlan
from cyrenza.observability.circuit_breaker import CircuitOpenError, get_breaker
from cyrenza.observability.metrics import (
    observe_llm_routing_latency_ms,
    record_llm_routing_decision,
    record_provider_error,
    record_provider_fallback,
)
from cyrenza.observability.tracing import set_attrs, start_span

logger = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# Mutable walk state — not part of the public API
# ---------------------------------------------------------------------------


@dataclass
class _WalkState:
    """Accumulates per-attempt outcomes during the retry + fallback walk.
    At terminal point (success or total failure) ``build_decision``
    freezes the state into a :class:`RoutingDecision`.
    """

    plan: ExecutionPlan
    start_monotonic: float
    attempt_count: int = 0
    active_model: ModelInfo | None = None
    outcome: str = "primary_hit"
    error_class: str = "none"
    notes: list[str] = field(default_factory=list)
    selection_reason: str = "legacy_tier_default"

    def record_attempt(self, provider: str, note: str) -> None:
        """Append a per-attempt trace entry like ``"anthropic: quota"``."""
        self.attempt_count += 1
        self.notes.append(f"{provider}: {note}")

    def mark_success(self, model: ModelInfo, as_fallback: bool) -> None:
        self.active_model = model
        self.outcome = "fallback" if as_fallback else "primary_hit"
        # Success clears the error_class — any prior errors were just
        # per-attempt notes, not the terminal state.
        if not as_fallback:
            self.error_class = "none"

    def mark_all_failed(self) -> None:
        self.outcome = "all_failed"
        self.active_model = None

    def latency_ms(self) -> float:
        return (time.monotonic() - self.start_monotonic) * 1000.0

    def build_decision(self) -> RoutingDecision:
        active = self.active_model
        return RoutingDecision(
            primary_provider=self.plan.primary.provider,
            primary_model_id=self.plan.primary.model_id,
            active_provider=active.provider if active else "",
            active_model_id=active.model_id if active else "",
            outcome=self.outcome,  # type: ignore[arg-type]
            error_class=self.error_class,
            selection_reason=self.selection_reason,  # type: ignore[arg-type]
            attempt_count=self.attempt_count,
            latency_ms=self.latency_ms(),
            tenant_id=self.plan.tenant_id,
            agent_id=self.plan.agent_id,
            notes=tuple(self.notes),
        )


# ---------------------------------------------------------------------------
# Health aggregator hooks (Phase 3)
# ---------------------------------------------------------------------------


def _try_get_redis() -> Any | None:
    """Return the Redis singleton or ``None`` when it isn't initialised.

    ``cyrenza.db.get_redis()`` raises ``AssertionError`` before
    ``init_redis`` has run (unit-test paths, early boot). A missing
    Redis must never fail the executor — the aggregator no-ops on
    ``None`` so we log nothing and carry on unchanged from Phase 2.
    """
    try:
        from cyrenza.db import get_redis

        return get_redis()
    # rationale: Redis may not be initialised in unit-test paths
    # or during early boot; fail open to Phase 2 behaviour.
    except Exception:
        return None


async def _record_health_error(model: ModelInfo, typed_exc: ProviderError) -> None:
    """Write a classified provider error to the health aggregator.

    ``typed_exc`` is already the :class:`ProviderError` subclass
    returned by :func:`cyrenza.llm.routing.classifier.wrap`, so the
    class-based dispatch in the aggregator gets the right bucket.
    ``RateLimitError`` carries the extracted ``retry_after`` on its
    instance; every other subclass uses the configured TTL knobs.
    """
    redis = _try_get_redis()
    if redis is None:
        return
    retry_after = getattr(typed_exc, "retry_after", None)
    await ha.record(
        redis,
        provider=model.provider,
        model_id=model.model_id,
        error_class=type(typed_exc),
        retry_after=retry_after,
    )


async def _record_health_success(model: ModelInfo) -> None:
    """Clear transient degraded / rate-limited state after a call
    completes without raising. Durable states (billing_blocked /
    dead) require a real-world signal — TTL expiry, not a lucky
    retry — and the aggregator respects that internally."""
    redis = _try_get_redis()
    if redis is None:
        return
    await ha.record_success(
        redis,
        provider=model.provider,
        model_id=model.model_id,
    )


# ---------------------------------------------------------------------------
# Per-provider attempt
# ---------------------------------------------------------------------------


async def _attempt(plan: ExecutionPlan, model: ModelInfo) -> AsyncIterator[Any]:
    """Open a single validated provider stream. Raises ``CircuitOpenError``
    when the per-provider breaker is open; raises the raw SDK exception
    on provider failure so the caller can classify + decide."""
    from cyrenza.llm.providers import _validated_stream, get_provider

    provider = get_provider(model.provider)
    breaker = get_breaker(f"llm:{model.provider}")
    return await breaker.call(
        _validated_stream,
        provider,
        model,
        plan.system_prompt,
        list(plan.messages),
        list(plan.tools) if plan.tools is not None else None,
        plan.temperature,
        plan.max_tokens,
        thinking_budget=plan.thinking_budget if model.supports_thinking else None,
        thinking_effort=plan.thinking_effort if model.supports_thinking else None,
        tool_choice=plan.tool_choice,
    )


# ---------------------------------------------------------------------------
# Emission helpers
# ---------------------------------------------------------------------------


def _emit(decision: RoutingDecision, span: Any) -> None:
    """Write the decision to span attrs, structured log, and metrics.
    Best-effort — any emission failure is logged and swallowed so it
    never fails a healthy stream."""
    set_attrs(span, decision.to_span_attrs())
    try:
        logger.info("routing_decision", **decision.to_log_dict())
    # rationale: structured-log emission is observability-only; a failure here must not propagate into the hot path
    except Exception as log_err:
        logger.warning("routing_decision_log_failed", error=str(log_err))
    try:
        record_llm_routing_decision(
            primary_provider=decision.primary_provider,
            active_provider=decision.active_provider or "none",
            outcome=decision.outcome,
            error_class=decision.error_class,
        )
        if decision.latency_ms is not None:
            observe_llm_routing_latency_ms(
                outcome=decision.outcome,
                latency_ms=decision.latency_ms,
            )
    # rationale: Prometheus recorders are optional; missing prometheus_client must degrade, not error
    except Exception as metric_err:
        logger.warning("routing_decision_metric_failed", error=str(metric_err))


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


async def execute(
    plan: ExecutionPlan,
) -> tuple[AsyncIterator[Any], ModelInfo, str, RoutingDecision]:
    """Walk ``plan``: try primary + retries, then each fallback in order.

    Returns ``(events, active_model, active_provider, decision)``.
    Raises :class:`AllProvidersFailedError` when every provider fails;
    the caller sees the same exception the legacy
    ``stream_with_fallback`` raised.
    """
    settings = get_settings()
    state = _WalkState(plan=plan, start_monotonic=time.monotonic())

    # Span opens with whatever we know up-front — primary identity and
    # tenant/agent tags. Active-provider + outcome get written at the
    # terminal point via ``_emit``.
    span = start_span(
        "llm.stream",
        {
            "cyrenza.primary_model_id": plan.primary.model_id,
            "cyrenza.primary_provider": plan.primary.provider,
            "cyrenza.tenant_id": plan.tenant_id,
            "cyrenza.agent_id": plan.agent_id,
            "cyrenza.max_tokens": plan.max_tokens,
        },
    )

    try:
        # --- Primary attempt --------------------------------------------
        primary_typed: ProviderError | None = None
        try:
            events = await _attempt(plan, plan.primary)
            state.record_attempt(plan.primary.provider, "ok")
            state.mark_success(plan.primary, as_fallback=False)
            # Phase 3 — a success clears any lingering transient state
            # so the next router pass sees the provider as healthy.
            await _record_health_success(plan.primary)
            decision = state.build_decision()
            _emit(decision, span)
            return events, plan.primary, plan.primary.provider, decision
        except CircuitOpenError:
            state.record_attempt(plan.primary.provider, "circuit_open")
            logger.warning("circuit_open_skipping_retries", provider=plan.primary.provider)
        # rationale: any SDK exception surfaces to the classifier; this is the single catch that owns typed dispatch
        except Exception as exc:
            primary_typed = wrap(exc, plan.primary.provider)
            state.error_class = type(primary_typed).__name__
            state.record_attempt(plan.primary.provider, state.error_class)
            record_provider_error(plan.primary.provider)
            # Phase 3 — classified error into the Redis aggregator so
            # the next router pass across this replica (and every other
            # replica sharing Redis) excludes this model until the
            # state's TTL expires.
            await _record_health_error(plan.primary, primary_typed)
            logger.warning(
                "primary_provider_failed",
                provider=plan.primary.provider,
                error_class=state.error_class,
                error=str(exc),
            )

        # --- In-place retries (transient only) --------------------------
        # Durable errors (quota, auth, invalid request, context
        # exceeded, safety refusal) skip retries — they'll fail the
        # same way the next attempt.
        if isinstance(primary_typed, TransientProviderError):
            for attempt in range(settings.llm_retry_max_attempts):
                delay = settings.llm_retry_base_delay * (2**attempt)
                await asyncio.sleep(delay)
                try:
                    events = await _attempt(plan, plan.primary)
                    state.record_attempt(plan.primary.provider, f"retry_ok@{attempt + 1}")
                    state.mark_success(plan.primary, as_fallback=False)
                    # Phase 3 — retry success clears transient state.
                    await _record_health_success(plan.primary)
                    logger.info("retry_succeeded", attempt=attempt + 1, delay_s=delay)
                    decision = state.build_decision()
                    _emit(decision, span)
                    return events, plan.primary, plan.primary.provider, decision
                except CircuitOpenError:
                    state.record_attempt(plan.primary.provider, f"retry_circuit_open@{attempt + 1}")
                    break
                # rationale: retries classify but don't alter state.error_class past the first failure — the primary root cause wins in the decision
                except Exception as retry_exc:
                    retry_typed = wrap(retry_exc, plan.primary.provider)
                    state.record_attempt(
                        plan.primary.provider,
                        f"retry_{type(retry_typed).__name__}@{attempt + 1}",
                    )
                    # Phase 3 — each retry failure counts toward the
                    # DEGRADED threshold; a rate-limit on retry reshapes
                    # the RATE_LIMITED TTL to the fresh Retry-After.
                    await _record_health_error(plan.primary, retry_typed)
                    if attempt == settings.llm_retry_max_attempts - 1:
                        break

        # --- Fallback chain ---------------------------------------------
        for fb_model in plan.fallbacks:
            try:
                logger.warning(
                    "falling_back",
                    from_provider=plan.primary.provider,
                    to_provider=fb_model.provider,
                    to_model=fb_model.model_id,
                )
                record_provider_fallback(plan.primary.provider, fb_model.provider)
                events = await _attempt(plan, fb_model)
                state.record_attempt(fb_model.provider, "ok")
                state.mark_success(fb_model, as_fallback=True)
                # Phase 3 — fallback succeeded; clear its transient
                # state so the router can prefer it again next turn.
                await _record_health_success(fb_model)
                # error_class on fallback success keeps the primary's
                # root-cause tag — that's what operators want to see
                # in the metric ("fallback rescued us FROM what").
                decision = state.build_decision()
                _emit(decision, span)
                return events, fb_model, fb_model.provider, decision
            except CircuitOpenError:
                state.record_attempt(fb_model.provider, "circuit_open")
                logger.warning("fallback_circuit_open", provider=fb_model.provider)
                continue
            # rationale: per-fallback catch mirrors the primary; each raw SDK exception classifies independently
            except Exception as fb_exc:
                fb_typed = wrap(fb_exc, fb_model.provider)
                state.record_attempt(fb_model.provider, type(fb_typed).__name__)
                record_provider_error(fb_model.provider)
                # Phase 3 — record the fallback's failure so the next
                # router pass across the shared Redis state excludes
                # a fallback that's itself degraded/rate-limited.
                await _record_health_error(fb_model, fb_typed)
                logger.warning(
                    "fallback_failed",
                    provider=fb_model.provider,
                    error_class=type(fb_typed).__name__,
                    error=str(fb_exc),
                )
                continue

        # --- Chain exhausted --------------------------------------------
        state.mark_all_failed()
        decision = state.build_decision()
        _emit(decision, span)
        raise AllProvidersFailedError(
            f"All LLM providers failed for model {plan.primary.model_id}",
            provider=plan.primary.provider,
        )
    finally:
        if span is not None:
            span.end()
