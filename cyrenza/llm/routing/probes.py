"""Phase 4 — synthetic LLM provider probes.

The scheduler tick calls :func:`probe_once` per ``(provider, model_id)``
every ``settings.probe_interval_seconds`` (default 300s / 5min). Each
probe sends a 1-token ``"ping"`` to validate the provider accepts
requests, records the outcome into the Redis health aggregator, and
returns a :class:`RoutingDecision` for the ``/health/llm`` admin
endpoint.

Why probes exist when the aggregator already learns from real traffic:

  * Idle-tenant floor. In a quiet environment with sparse traffic the
    aggregator has no signal — a probe keeps its state fresh.
  * Fast recovery detection. When a BILLING_BLOCKED TTL expires, a
    probe confirms the block actually lifted before routing real
    traffic through; the alternative is letting user traffic pay the
    first classifier tax.

Probe semantics differ from normal execution on two points:

  1. **No fallback walk.** A health check for ``claude-sonnet-4-6``
     only tests that one model. If the caller wants to know the
     fallback chain is healthy, run a probe per entry.
  2. **Never raises.** The scheduler tick loop must not die when one
     model is dry; probes return a decision with
     ``outcome='all_failed'`` on failure instead of raising.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

import structlog

from cyrenza.llm.registry import MODELS, ModelInfo
from cyrenza.llm.routing import health_aggregator as ha
from cyrenza.llm.routing.classifier import wrap
from cyrenza.llm.routing.decision import RoutingDecision
from cyrenza.observability.circuit_breaker import CircuitOpenError, get_breaker

logger = structlog.get_logger(__name__)


# Synthetic tenant/agent IDs so probe decisions are trivially separable
# from real traffic in structured logs and Prometheus counters.
_PROBE_TENANT = "_probe_"
_PROBE_AGENT = "_system_probe_"


def _try_get_redis() -> Any | None:
    """Return the Redis singleton or ``None`` when it isn't initialised.

    Probes fire from the scheduler — if the boot sequence hasn't
    initialised Redis yet, the probe still runs against the provider
    and logs its result; only the aggregator write becomes a no-op.
    """
    try:
        from cyrenza.db import get_redis

        return get_redis()
    # rationale: Redis may not be initialised during early boot or
    # unit-test paths; aggregator write is best-effort, probe continues.
    except Exception:
        return None


async def _send_ping(model: ModelInfo) -> None:
    """Open a 1-token validated stream and drain it.

    Raises the raw SDK exception (or :class:`CircuitOpenError`) on
    failure — the caller classifies + records. Draining is required
    because the provider HTTP connection isn't fully validated until
    at least one event flows; a bad API key can open the stream and
    then fail on first iteration.
    """
    from cyrenza.llm.providers import _validated_stream, get_provider

    provider = get_provider(model.provider)
    breaker = get_breaker(f"llm:{model.provider}")
    events = await breaker.call(
        _validated_stream,
        provider,
        model,
        "You are a health probe. Respond with a single token.",
        [{"role": "user", "content": "ping"}],
        None,  # tools
        0.0,  # temperature
        1,  # max_tokens — absolute floor keeps probe cost minimal
        thinking_budget=None,
        thinking_effort=None,
        tool_choice=None,
    )
    # Consume the stream; we don't care about the content, only that
    # it flows. An exception during iteration is an SDK failure on
    # the wire and classifies exactly like a pre-open failure.
    async for _event in events:
        pass


async def probe_once(provider: str, model_id: str) -> RoutingDecision:
    """Run one synthetic health check against ``(provider, model_id)``.

    Always returns a :class:`RoutingDecision`; never raises. Writes
    the outcome into the aggregator — success clears transient state,
    failure dispatches via the classifier exactly the same way real
    traffic does.

    When ``model_id`` is not in the registry (or the provider mismatch
    is wrong) a synthetic ``outcome='rejected'`` decision comes back
    with ``error_class='UnknownModel'`` — the admin surface can still
    list it so operators see the mistake quickly.
    """
    model = MODELS.get(model_id)
    if model is None or model.provider != provider:
        return RoutingDecision(
            primary_provider=provider,
            primary_model_id=model_id,
            active_provider="",
            active_model_id="",
            outcome="rejected",
            error_class="UnknownModel",
            selection_reason="legacy_tier_default",
            attempt_count=0,
            tenant_id=_PROBE_TENANT,
            agent_id=_PROBE_AGENT,
        )

    start = time.monotonic()
    redis = _try_get_redis()

    try:
        await _send_ping(model)
        latency_ms = (time.monotonic() - start) * 1000.0
        if redis is not None:
            try:
                await ha.record_success(
                    redis,
                    provider=provider,
                    model_id=model_id,
                )
            # rationale: aggregator write is best-effort — a Redis
            # hiccup must not bubble up into a probe failure signal.
            except Exception as exc:
                logger.warning(
                    "probe_record_success_failed",
                    provider=provider,
                    model_id=model_id,
                    error=str(exc),
                )
        logger.info(
            "probe_success",
            provider=provider,
            model_id=model_id,
            latency_ms=round(latency_ms, 1),
        )
        return RoutingDecision(
            primary_provider=provider,
            primary_model_id=model_id,
            active_provider=provider,
            active_model_id=model_id,
            outcome="primary_hit",
            error_class="none",
            selection_reason="legacy_tier_default",
            attempt_count=1,
            latency_ms=latency_ms,
            tenant_id=_PROBE_TENANT,
            agent_id=_PROBE_AGENT,
        )
    except CircuitOpenError:
        latency_ms = (time.monotonic() - start) * 1000.0
        logger.warning(
            "probe_circuit_open",
            provider=provider,
            model_id=model_id,
        )
        return RoutingDecision(
            primary_provider=provider,
            primary_model_id=model_id,
            active_provider="",
            active_model_id="",
            outcome="all_failed",
            error_class="CircuitOpenError",
            selection_reason="legacy_tier_default",
            attempt_count=1,
            latency_ms=latency_ms,
            tenant_id=_PROBE_TENANT,
            agent_id=_PROBE_AGENT,
        )
    # rationale: probes classify every SDK exception and record into
    # the aggregator the same way the executor does; the probe itself
    # must never raise so the scheduler tick loop keeps running.
    except Exception as exc:
        latency_ms = (time.monotonic() - start) * 1000.0
        typed = wrap(exc, provider)
        error_class = type(typed).__name__
        logger.warning(
            "probe_failed",
            provider=provider,
            model_id=model_id,
            error_class=error_class,
            error=str(exc)[:200],
        )
        if redis is not None:
            try:
                await ha.record(
                    redis,
                    provider=provider,
                    model_id=model_id,
                    error_class=type(typed),
                    retry_after=getattr(typed, "retry_after", None),
                )
            # rationale: aggregator write best-effort on the failure
            # path too — the decision still reports the observed error.
            except Exception as rec_exc:
                logger.warning(
                    "probe_record_failed",
                    provider=provider,
                    model_id=model_id,
                    error=str(rec_exc),
                )
        return RoutingDecision(
            primary_provider=provider,
            primary_model_id=model_id,
            active_provider="",
            active_model_id="",
            outcome="all_failed",
            error_class=error_class,
            selection_reason="legacy_tier_default",
            attempt_count=1,
            latency_ms=latency_ms,
            tenant_id=_PROBE_TENANT,
            agent_id=_PROBE_AGENT,
        )


async def probe_all_models() -> list[RoutingDecision]:
    """Fan out :func:`probe_once` across every registered model.

    Used by the scheduler tick. Runs in parallel via
    :func:`asyncio.gather` so the total wall-clock time equals the
    slowest provider, not the sum. ``return_exceptions=False`` is safe
    here because :func:`probe_once` never raises.
    """
    tasks = [probe_once(model.provider, model.model_id) for model in MODELS.values()]
    return await asyncio.gather(*tasks, return_exceptions=False)
