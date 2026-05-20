"""Redis-backed provider/model health state machine (Phase 3).

Replaces the in-memory :class:`AsyncCircuitBreaker` for LLM provider
calls with a Redis-keyed aggregator so two app replicas share breaker
state. The classifier in :mod:`cyrenza.llm.routing.classifier` drives
transitions; the router in :mod:`cyrenza.llm.routing.router` consumes
the state via a prebuilt ``healthmap`` so selection stays pure.

States (lower-case to match the literal the router already compares
against — see ``router.HEALTHY``):

    healthy          default; key absent or transition cleared.
    degraded         ≥ N transient failures inside a 60s window.
    rate_limited     429 Retry-After respected exactly.
    billing_blocked  quota/credits dry; 1h TTL until a human signal.
    dead             auth rotation / operator break-glass.

Key schema: ``health:{provider}:{model_id}`` holds a JSON blob of
``{state, last_transition, failure_count, retry_after_s, error_class}``
with a state-specific TTL. The DEGRADED transition uses a companion
key ``health_counter:{provider}:{model_id}`` with an INCR + EXPIRE
pattern so three bursty transient errors inside the window flip the
state without mutating JSON under a race.

Fail-open contract: every operation degrades gracefully on Redis
outage. An aggregator failure must never 500 a chat turn — the
router falls back to treating every model as healthy. Integration
against real Redis is covered by the ``rate-limit-integration`` CI
job; unit tests here use a fake-Redis harness.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterable
from typing import Any, Literal

import structlog

from cyrenza.config import get_settings

logger = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# State constants — lower-case literals so router._is_healthy's
# ``state == HEALTHY`` comparison continues to work without reaching
# into this module (keeps router pure, no circular import).
# ---------------------------------------------------------------------------

State = Literal[
    "healthy",
    "degraded",
    "rate_limited",
    "billing_blocked",
    "dead",
]
HEALTHY: State = "healthy"
DEGRADED: State = "degraded"
RATE_LIMITED: State = "rate_limited"
BILLING_BLOCKED: State = "billing_blocked"
DEAD: State = "dead"


def _state_key(provider: str, model_id: str) -> str:
    return f"health:{provider}:{model_id}"


def _counter_key(provider: str, model_id: str) -> str:
    return f"health_counter:{provider}:{model_id}"


def _disabled() -> bool:
    """``routing_v2_redis_health_enabled=False`` short-circuits every
    read + write to a no-op. Phase 2 behaviour (everything healthy)
    is restored by the flag flip alone — no rollback redeploy."""
    settings = get_settings()
    return not settings.routing_v2_redis_health_enabled


# ---------------------------------------------------------------------------
# Writes — transitions driven by classified provider errors
# ---------------------------------------------------------------------------


async def record(
    redis: Any,
    *,
    provider: str,
    model_id: str,
    error_class: type | str,
    retry_after: int | None = None,
) -> None:
    """Write a transition for a classified provider error.

    ``error_class`` is the :class:`ProviderError` subclass returned by
    :func:`cyrenza.llm.routing.classifier.classify` — passed as the
    class itself or its ``__name__`` string. ``retry_after`` is
    honoured only for :class:`RateLimitError`; every other class uses
    the configured TTL knobs from ``config.py``.

    ``InvalidRequestError`` / ``SafetyRefusalError`` / ``ContextExceededError``
    are *not* recorded — they describe request-shape failures, not
    provider health. A second request from the same tenant shouldn't
    be penalised by a first request's malformed payload.
    """
    if redis is None or _disabled():
        return

    settings = get_settings()
    name = error_class.__name__ if isinstance(error_class, type) else str(error_class)

    try:
        if name == "QuotaExhaustedError":
            await _set_state(
                redis,
                provider=provider,
                model_id=model_id,
                state=BILLING_BLOCKED,
                ttl_s=settings.health_billing_blocked_ttl_seconds,
                error_class=name,
            )
        elif name == "RateLimitError":
            # The classifier extracted Retry-After already; prefer it
            # over the 60s default so the router stops excluding the
            # model the moment the provider says we're welcome back.
            ttl = retry_after if (retry_after and retry_after > 0) else 60
            await _set_state(
                redis,
                provider=provider,
                model_id=model_id,
                state=RATE_LIMITED,
                ttl_s=ttl,
                error_class=name,
                retry_after_s=ttl,
            )
        elif name == "AuthFailedError":
            # Dead until a human rotates. Shorter TTL than billing
            # because ops rotates keys faster than finance tops up
            # credits — a dead key can probe every 5 minutes without
            # punishing the user if rotation already happened.
            await _set_state(
                redis,
                provider=provider,
                model_id=model_id,
                state=DEAD,
                ttl_s=settings.health_dead_ttl_seconds,
                error_class=name,
            )
        elif name == "TransientProviderError":
            # Burst detector: three transients inside 60s flip DEGRADED.
            # Counter has its own TTL so a single 5xx two hours ago
            # doesn't combine with one now to trip the threshold.
            counter = _counter_key(provider, model_id)
            count = await redis.incr(counter)
            if count == 1:
                await redis.expire(counter, settings.health_degraded_ttl_seconds)
            if count >= settings.health_degraded_threshold:
                await _set_state(
                    redis,
                    provider=provider,
                    model_id=model_id,
                    state=DEGRADED,
                    ttl_s=settings.health_degraded_ttl_seconds,
                    error_class=name,
                    failure_count=int(count),
                )
                await redis.delete(counter)
        # InvalidRequestError / SafetyRefusalError / ContextExceededError
        # intentionally not tracked — see module docstring.
    # rationale: aggregator writes are best-effort; a Redis hiccup
    # during record() must not fail the retry/fallback path.
    except Exception as exc:
        logger.warning(
            "health_aggregator_record_failed",
            provider=provider,
            model_id=model_id,
            error_class=name,
            error=str(exc),
        )


async def record_success(
    redis: Any,
    *,
    provider: str,
    model_id: str,
) -> None:
    """Clear transient bad state after a successful call.

    Clears ``degraded`` and ``rate_limited`` because a success
    demonstrates the provider is back. Does *not* clear
    ``billing_blocked`` or ``dead`` — those require a real-world
    signal (finance top-up, credential rotation) and we detect
    recovery by letting the TTL expire and re-probing.
    """
    if redis is None or _disabled():
        return

    try:
        raw = await redis.get(_state_key(provider, model_id))
        cur: State = HEALTHY
        if raw:
            try:
                data = json.loads(raw)
                cur = data.get("state", HEALTHY)
            # rationale: malformed payload in the state key degrades to
            # HEALTHY rather than crashing success clearing.
            except (ValueError, TypeError):
                cur = HEALTHY
        if cur in (DEGRADED, RATE_LIMITED):
            await redis.delete(_state_key(provider, model_id))
        # Always drop the burst counter — a success resets the window.
        await redis.delete(_counter_key(provider, model_id))
    # rationale: success-path clearing is best-effort; a failure
    # leaves us slightly slower to re-admit a recovered provider
    # but never fails the turn.
    except Exception as exc:
        logger.warning(
            "health_aggregator_record_success_failed",
            provider=provider,
            model_id=model_id,
            error=str(exc),
        )


# ---------------------------------------------------------------------------
# Reads — consumed by the router before scoring
# ---------------------------------------------------------------------------


async def state(
    redis: Any,
    *,
    provider: str,
    model_id: str,
) -> State:
    """Return the current state for one (provider, model_id).

    Returns ``"healthy"`` on missing key, malformed payload, disabled
    flag, or any Redis failure — fail-open is the only safe default.
    """
    if redis is None or _disabled():
        return HEALTHY

    try:
        raw = await redis.get(_state_key(provider, model_id))
        if not raw:
            return HEALTHY
        try:
            data = json.loads(raw)
        # rationale: malformed state payload must degrade to HEALTHY
        # rather than hard-fail the filter chain.
        except (ValueError, TypeError):
            return HEALTHY
        return data.get("state", HEALTHY)
    # rationale: Redis outage fails open — treating everything
    # healthy is the correct degradation when we can't read state.
    except Exception as exc:
        logger.warning(
            "health_aggregator_state_failed",
            provider=provider,
            model_id=model_id,
            error=str(exc),
        )
        return HEALTHY


async def healthmap(
    redis: Any,
    pairs: Iterable[tuple[str, str]],
) -> dict[str, State]:
    """Bulk-read states for a list of ``(provider, model_id)`` pairs.

    Returns a ``model_id → state`` map — keyed by ``model_id`` alone
    because that's what :func:`router.select` consumes. Missing
    entries (healthy by default) are omitted from the map so the
    router's ``health.get(model_id, HEALTHY)`` pattern keeps working.

    On any Redis failure returns an empty dict — same effect as
    every model being healthy, which is the correct fail-open.
    """
    if redis is None or _disabled():
        return {}

    pair_list = list(pairs)
    if not pair_list:
        return {}

    keys = [_state_key(p, m) for p, m in pair_list]
    try:
        raws = await redis.mget(keys)
    # rationale: bulk-read failure means empty map — router treats
    # missing keys as HEALTHY, so traffic keeps flowing.
    except Exception as exc:
        logger.warning("health_aggregator_healthmap_failed", error=str(exc))
        return {}

    out: dict[str, State] = {}
    for (_provider, model_id), raw in zip(pair_list, raws):
        if not raw:
            continue
        try:
            data = json.loads(raw)
            cur = data.get("state", HEALTHY)
        # rationale: per-key parse failure skips the entry; the router
        # falls back to HEALTHY, which is the fail-open default.
        except (ValueError, TypeError):
            continue
        if cur != HEALTHY:
            out[model_id] = cur
    return out


# ---------------------------------------------------------------------------
# Break-glass
# ---------------------------------------------------------------------------


async def force_state(
    redis: Any,
    *,
    provider: str,
    model_id: str,
    target_state: State,
    ttl_s: int | None = None,
) -> None:
    """Operator break-glass: pin ``(provider, model_id)`` to a state.

    Used by the admin endpoint when automated detection isn't enough
    — e.g. drain traffic off a known-bad model before the DEGRADED
    threshold trips, or snap a model back to HEALTHY after fixing
    an upstream issue that erroneously kept the state sticky.
    """
    if redis is None or _disabled():
        return

    if target_state == HEALTHY:
        try:
            await redis.delete(_state_key(provider, model_id))
            await redis.delete(_counter_key(provider, model_id))
            logger.warning(
                "health_aggregator_force_healthy",
                provider=provider,
                model_id=model_id,
            )
        # rationale: break-glass clear is best-effort; the operator
        # will retry or read snapshot() to confirm regardless.
        except Exception as exc:
            logger.warning(
                "health_aggregator_force_healthy_failed",
                provider=provider,
                model_id=model_id,
                error=str(exc),
            )
        return

    effective_ttl = ttl_s if ttl_s is not None else _default_ttl(target_state)
    await _set_state(
        redis,
        provider=provider,
        model_id=model_id,
        state=target_state,
        ttl_s=effective_ttl,
        error_class="force_state",
    )


def _default_ttl(target_state: State) -> int:
    """Reasonable defaults for break-glass state pins. Mirrors the
    classifier-driven TTLs so operator-forced states don't outlive
    their automated equivalents."""
    settings = get_settings()
    return {
        DEGRADED: settings.health_degraded_ttl_seconds,
        RATE_LIMITED: 60,
        BILLING_BLOCKED: settings.health_billing_blocked_ttl_seconds,
        DEAD: settings.health_dead_ttl_seconds,
    }.get(target_state, 60)


# ---------------------------------------------------------------------------
# Internal: atomic state write
# ---------------------------------------------------------------------------


async def _set_state(
    redis: Any,
    *,
    provider: str,
    model_id: str,
    state: State,  # noqa: F811 — local shadow for the public ``state`` reader is intentional
    ttl_s: int,
    error_class: str,
    failure_count: int = 1,
    retry_after_s: int | None = None,
) -> None:
    """Atomic write: JSON payload + TTL in one ``SET EX`` call."""
    key = _state_key(provider, model_id)
    payload = {
        "state": state,
        "last_transition": time.time(),
        "failure_count": failure_count,
        "retry_after_s": retry_after_s,
        "error_class": error_class,
    }
    try:
        await redis.set(key, json.dumps(payload), ex=max(1, int(ttl_s)))
        logger.info(
            "health_aggregator_transition",
            provider=provider,
            model_id=model_id,
            state=state,
            ttl_s=ttl_s,
            error_class=error_class,
        )
    # rationale: state-write failure is logged + swallowed so a
    # classified exception in the executor never escalates to a 500.
    except Exception as exc:
        logger.warning(
            "health_aggregator_set_state_failed",
            provider=provider,
            model_id=model_id,
            error=str(exc),
        )


# ---------------------------------------------------------------------------
# Snapshot — admin/ops surface
# ---------------------------------------------------------------------------


async def snapshot(
    redis: Any,
    pairs: Iterable[tuple[str, str]],
) -> list[dict[str, Any]]:
    """Return the raw state records for a list of pairs. Used by the
    admin endpoint at ``/v1/admin/routing/llm-health`` (Phase 4)."""
    if redis is None or _disabled():
        return []

    pair_list = list(pairs)
    if not pair_list:
        return []
    keys = [_state_key(p, m) for p, m in pair_list]
    try:
        raws = await redis.mget(keys)
    # rationale: snapshot is an ops-only read; failure returns an
    # empty list so the admin UI degrades to "no data" rather than 500.
    except Exception as exc:
        logger.warning("health_aggregator_snapshot_failed", error=str(exc))
        return []

    out: list[dict[str, Any]] = []
    for (provider, model_id), raw in zip(pair_list, raws):
        entry: dict[str, Any] = {
            "provider": provider,
            "model_id": model_id,
            "state": HEALTHY,
        }
        if raw:
            try:
                data = json.loads(raw)
                entry.update(
                    {
                        "state": data.get("state", HEALTHY),
                        "last_transition": data.get("last_transition"),
                        "failure_count": data.get("failure_count"),
                        "retry_after_s": data.get("retry_after_s"),
                        "error_class": data.get("error_class"),
                    }
                )
            # rationale: per-entry parse failure keeps the row but
            # leaves the defaulted ``state=healthy`` — the admin UI
            # still lists the model instead of silently dropping it.
            except (ValueError, TypeError):
                pass
        out.append(entry)
    return out
