"""Phase 4 — synthetic LLM probe unit tests.

Verifies :func:`cyrenza.llm.routing.probes.probe_once` against the
fake-Redis harness from ``tests.test_routing_health_aggregator``. The
probe contract is:

  * Never raises. Success or failure both return a RoutingDecision.
  * Success records via ``ha.record_success`` (clears transient state).
  * Failure dispatches through the classifier into ``ha.record`` — same
    transitions real traffic triggers.
  * Unknown (provider, model_id) returns outcome='rejected' without
    touching Redis.

Real provider probes are exercised by the rate-limit integration CI
job (outside the default suite); these tests use stubbed ``_send_ping``.
"""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest

from cyrenza.llm.routing import health_aggregator as ha
from cyrenza.llm.routing.probes import probe_all_models, probe_once
from cyrenza.observability.circuit_breaker import (
    CircuitOpenError,
    reset_all_breakers,
)

from tests.test_routing_health_aggregator import FakeRedis


# ---------------------------------------------------------------------------
# Fixtures — shared fake-Redis + stub _send_ping; each test owns its outcome.
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _reset_breakers():
    reset_all_breakers()
    yield
    reset_all_breakers()


@pytest.fixture
def fake_redis(monkeypatch):
    """Fake Redis wired into the probes module's lookup so
    ``probe_once`` writes + reads against the same in-memory store."""
    r = FakeRedis()
    monkeypatch.setattr(
        "cyrenza.llm.routing.probes._try_get_redis",
        lambda: r,
    )
    return r


def _stub_ping(monkeypatch, *, raises: BaseException | None = None):
    """Install a stub for :func:`probes._send_ping`.

    ``raises=None`` = probe succeeds. Passing an exception instance
    makes the stub raise it on every call. Exceptions that look like
    real SDK 429 / 400 / 5xx shapes are the same ones the classifier
    unit tests exercise — we reuse their constructors here.
    """
    if raises is None:
        stub = AsyncMock(return_value=None)
    else:
        async def _raise(*args, **kwargs):
            raise raises
        stub = _raise
    monkeypatch.setattr("cyrenza.llm.routing.probes._send_ping", stub)
    return stub


# Synthetic exception builders — mirror the ones in the classifier and
# chaos test suites so probe classification stays consistent with how
# real SDK errors get mapped.


def _make_quota_exc():
    cls = type("BadRequestError", (Exception,), {})
    exc = cls("Your credit balance is too low to run this model.")
    exc.status_code = 400
    return exc


def _make_rate_limit_exc(retry_after: int = 30):
    cls = type("RateLimitError", (Exception,), {})
    exc = cls("rate limit exceeded")
    exc.status_code = 429

    class _Headers(dict):
        def get(self, key, default=None):
            return super().get(key.lower(), default) or super().get(key, default)

    class _Resp:
        headers = _Headers({"retry-after": str(retry_after)})

    exc.response = _Resp()
    return exc


def _make_transient_exc():
    cls = type("APIConnectionError", (Exception,), {})
    exc = cls("connection reset")
    return exc


def _make_auth_exc():
    cls = type("AuthenticationError", (Exception,), {})
    exc = cls("invalid api key")
    exc.status_code = 401
    return exc


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_probe_success_returns_primary_hit(monkeypatch, fake_redis):
    _stub_ping(monkeypatch)
    decision = await probe_once("anthropic", "claude-sonnet-4-6")

    assert decision.outcome == "primary_hit"
    assert decision.error_class == "none"
    assert decision.primary_provider == "anthropic"
    assert decision.primary_model_id == "claude-sonnet-4-6"
    assert decision.active_provider == "anthropic"
    assert decision.active_model_id == "claude-sonnet-4-6"
    assert decision.tenant_id == "_probe_"
    assert decision.agent_id == "_system_probe_"
    assert decision.latency_ms is not None and decision.latency_ms >= 0
    assert decision.attempt_count == 1


@pytest.mark.asyncio
async def test_probe_success_clears_transient_state(monkeypatch, fake_redis):
    """Seed DEGRADED on the model, then a successful probe must drop it."""
    from cyrenza.exceptions import TransientProviderError
    # Trip the burst detector directly to DEGRADED.
    for _ in range(3):
        await ha.record(
            fake_redis, provider="anthropic", model_id="claude-sonnet-4-6",
            error_class=TransientProviderError,
        )
    assert await ha.state(
        fake_redis, provider="anthropic", model_id="claude-sonnet-4-6",
    ) == ha.DEGRADED

    _stub_ping(monkeypatch)
    decision = await probe_once("anthropic", "claude-sonnet-4-6")
    assert decision.outcome == "primary_hit"

    # Transient state cleared on success.
    assert await ha.state(
        fake_redis, provider="anthropic", model_id="claude-sonnet-4-6",
    ) == ha.HEALTHY


# ---------------------------------------------------------------------------
# Failure paths — each classifier bucket writes the expected state.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_probe_quota_error_records_billing_blocked(
    monkeypatch, fake_redis,
):
    _stub_ping(monkeypatch, raises=_make_quota_exc())
    decision = await probe_once("anthropic", "claude-sonnet-4-6")

    assert decision.outcome == "all_failed"
    assert decision.error_class == "QuotaExhaustedError"
    assert decision.active_model_id == ""
    assert await ha.state(
        fake_redis, provider="anthropic", model_id="claude-sonnet-4-6",
    ) == ha.BILLING_BLOCKED


@pytest.mark.asyncio
async def test_probe_rate_limit_records_rate_limited(monkeypatch, fake_redis):
    _stub_ping(monkeypatch, raises=_make_rate_limit_exc(retry_after=45))
    decision = await probe_once("openai", "gpt-4o")

    assert decision.outcome == "all_failed"
    assert decision.error_class == "RateLimitError"
    assert await ha.state(
        fake_redis, provider="openai", model_id="gpt-4o",
    ) == ha.RATE_LIMITED


@pytest.mark.asyncio
async def test_probe_transient_burst_flips_degraded(monkeypatch, fake_redis):
    """Three consecutive transients trip the DEGRADED threshold — same
    burst detector the executor uses on real traffic."""
    _stub_ping(monkeypatch, raises=_make_transient_exc())

    for _ in range(3):
        decision = await probe_once("anthropic", "claude-sonnet-4-6")
        assert decision.outcome == "all_failed"
        assert decision.error_class == "TransientProviderError"

    assert await ha.state(
        fake_redis, provider="anthropic", model_id="claude-sonnet-4-6",
    ) == ha.DEGRADED


@pytest.mark.asyncio
async def test_probe_auth_error_records_dead(monkeypatch, fake_redis):
    _stub_ping(monkeypatch, raises=_make_auth_exc())
    decision = await probe_once("anthropic", "claude-sonnet-4-6")

    assert decision.outcome == "all_failed"
    assert decision.error_class == "AuthFailedError"
    assert await ha.state(
        fake_redis, provider="anthropic", model_id="claude-sonnet-4-6",
    ) == ha.DEAD


@pytest.mark.asyncio
async def test_probe_circuit_open_records_no_state_transition(
    monkeypatch, fake_redis,
):
    """Circuit-open isn't a classifier input — it predates the provider
    call entirely. Probe reports it in the decision but writes nothing
    to the aggregator."""
    async def _raise_circuit(*args, **kwargs):
        # CircuitOpenError's signature is (name, retry_after) — see
        # cyrenza/observability/circuit_breaker.py:31.
        raise CircuitOpenError("llm:anthropic", 60.0)
    monkeypatch.setattr("cyrenza.llm.routing.probes._send_ping", _raise_circuit)

    decision = await probe_once("anthropic", "claude-sonnet-4-6")
    assert decision.outcome == "all_failed"
    assert decision.error_class == "CircuitOpenError"
    # No aggregator record — circuit-open is an in-process breaker,
    # not a provider signal.
    assert await ha.state(
        fake_redis, provider="anthropic", model_id="claude-sonnet-4-6",
    ) == ha.HEALTHY


# ---------------------------------------------------------------------------
# Contract guarantees
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_probe_unknown_model_returns_rejected(fake_redis):
    """An unregistered model_id returns a synthetic rejected decision
    so the admin UI still lists the bad config row."""
    decision = await probe_once("anthropic", "not-a-real-model")
    assert decision.outcome == "rejected"
    assert decision.error_class == "UnknownModel"
    assert decision.attempt_count == 0


@pytest.mark.asyncio
async def test_probe_provider_mismatch_returns_rejected(fake_redis):
    """Registered model_id but wrong provider → rejected; prevents
    cross-provider confusion from reaching the wire."""
    decision = await probe_once("openai", "claude-sonnet-4-6")
    assert decision.outcome == "rejected"
    assert decision.error_class == "UnknownModel"


@pytest.mark.asyncio
async def test_probe_never_raises_even_when_aggregator_fails(monkeypatch):
    """Aggregator writes are best-effort — a Redis outage mid-probe
    must not propagate as an exception. The probe still returns a
    decision; only the state write is lost."""
    class _BadRedis:
        async def get(self, *a, **kw):
            raise RuntimeError("redis down")

        async def set(self, *a, **kw):
            raise RuntimeError("redis down")

        async def incr(self, *a, **kw):
            raise RuntimeError("redis down")

        async def expire(self, *a, **kw):
            raise RuntimeError("redis down")

        async def delete(self, *a, **kw):
            raise RuntimeError("redis down")

        async def mget(self, *a, **kw):
            raise RuntimeError("redis down")

    monkeypatch.setattr(
        "cyrenza.llm.routing.probes._try_get_redis", lambda: _BadRedis(),
    )
    _stub_ping(monkeypatch, raises=_make_transient_exc())

    decision = await probe_once("anthropic", "claude-sonnet-4-6")
    assert decision.outcome == "all_failed"
    assert decision.error_class == "TransientProviderError"


@pytest.mark.asyncio
async def test_probe_no_redis_still_returns_decision(monkeypatch):
    """``_try_get_redis`` returning None is the early-boot case. Probe
    still runs against the stubbed provider and returns a decision —
    the aggregator write just becomes a no-op."""
    monkeypatch.setattr(
        "cyrenza.llm.routing.probes._try_get_redis", lambda: None,
    )
    _stub_ping(monkeypatch)

    decision = await probe_once("anthropic", "claude-sonnet-4-6")
    assert decision.outcome == "primary_hit"
    assert decision.error_class == "none"


# ---------------------------------------------------------------------------
# Fan-out — scheduler tick smoke
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_probe_all_models_runs_one_per_model(monkeypatch, fake_redis):
    """Scheduler tick semantics: one decision per registered model.
    Stubbed so every probe succeeds; we only count the fan-out."""
    _stub_ping(monkeypatch)

    from cyrenza.llm.registry import MODELS
    decisions = await probe_all_models()

    assert len(decisions) == len(MODELS)
    # Every decision should carry the probe tenant/agent tag so
    # downstream log aggregation can partition probe from real traffic.
    assert all(d.tenant_id == "_probe_" for d in decisions)
    assert all(d.outcome == "primary_hit" for d in decisions)


@pytest.mark.asyncio
async def test_probe_all_models_mixed_outcomes_do_not_fail_fanout(
    monkeypatch, fake_redis,
):
    """If half the providers fail, ``probe_all_models`` still returns a
    full-sized list — the scheduler's tick metric counts are only
    trustworthy when one failing probe can't collapse the gather."""
    from cyrenza.llm.registry import MODELS
    call_count = 0

    async def _mixed(model):
        nonlocal call_count
        call_count += 1
        if call_count % 2 == 0:
            raise _make_transient_exc()
        return None

    monkeypatch.setattr("cyrenza.llm.routing.probes._send_ping", _mixed)

    decisions = await probe_all_models()
    assert len(decisions) == len(MODELS)
    # At least one hit and one fail — we don't pin the exact split
    # because MODELS ordering is an implementation detail.
    outcomes = {d.outcome for d in decisions}
    assert "primary_hit" in outcomes
    assert "all_failed" in outcomes


# ---------------------------------------------------------------------------
# Flag off — disabled aggregator returns HEALTHY from the state read.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_probe_records_ignored_when_flag_off(monkeypatch, fake_redis):
    """When ``routing_v2_redis_health_enabled=False``, the probe still
    runs + returns a decision but the aggregator writes no-op."""
    from cyrenza.config import get_settings
    settings = get_settings()
    monkeypatch.setattr(
        settings, "routing_v2_redis_health_enabled", False, raising=False,
    )

    _stub_ping(monkeypatch, raises=_make_quota_exc())
    decision = await probe_once("anthropic", "claude-sonnet-4-6")

    assert decision.outcome == "all_failed"
    assert decision.error_class == "QuotaExhaustedError"
    # Flag-off read returns HEALTHY — write was no-op.
    assert await ha.state(
        fake_redis, provider="anthropic", model_id="claude-sonnet-4-6",
    ) == ha.HEALTHY
