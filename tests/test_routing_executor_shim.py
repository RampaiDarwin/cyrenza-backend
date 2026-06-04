"""Phase 1 — contract for
:func:`cyrenza.llm.routing.executor.execute` and the
:func:`cyrenza.llm.providers.stream_with_fallback` shim.

The executor owns the retry + fallback walk. Tests patch
``_validated_stream`` (the SDK-facing seam) with a lightweight stub so
we can simulate per-provider success / transient fail / durable fail /
all-fail scenarios without hitting a real network.

The shim tests confirm the 3-tuple return is byte-compatible with the
legacy ``stream_with_fallback`` signature — callers in
``cyrenza.pipeline.stream`` and its test mocks must not change.
"""

from __future__ import annotations

import pytest

from cyrenza.exceptions import (
    AllProvidersFailedError,
    QuotaExhaustedError,
    RateLimitError,
)
from cyrenza.llm.registry import MODELS, ModelInfo
from cyrenza.llm.routing.decision import RoutingDecision
from cyrenza.llm.routing.executor import execute
from cyrenza.llm.routing.plan import ExecutionPlan
from cyrenza.observability.circuit_breaker import reset_all_breakers

# ---------------------------------------------------------------------------
# Fixtures + helpers
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _reset_breakers():
    """Each test starts with a fresh breaker registry — otherwise a
    test that trips the breaker leaks state into the next one."""
    reset_all_breakers()
    yield
    reset_all_breakers()


@pytest.fixture(autouse=True)
def _fast_retry(monkeypatch):
    """Collapse the exponential backoff to near-zero so the retry path
    tests don't spend real wall-clock seconds sleeping."""
    from cyrenza.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "llm_retry_base_delay", 0.0, raising=False)
    monkeypatch.setattr(settings, "llm_retry_max_attempts", 2, raising=False)
    yield


async def _noop_stream():
    """Minimal async iterator standing in for a successful provider
    stream. The executor treats it as an opaque ``AsyncIterator[Any]``
    — nothing here ever iterates it during the shim tests."""

    async def _gen():
        if False:  # pragma: no cover — keeps the function an async gen
            yield None

    return _gen()


class _StubProvider:
    """Placeholder object. ``_attempt`` passes this into
    ``_validated_stream``; the patched version ignores it."""

    def __init__(self, name: str):
        self.name = name


def _install_stream_stub(monkeypatch, outcomes_by_model: dict[str, list]):
    """Install a ``_validated_stream`` stub that consumes outcomes
    per-model on each call.

    ``outcomes_by_model`` maps ``model_id`` → a list of outcomes. Each
    outcome is either ``"ok"`` (returns a fresh no-op stream) or an
    ``Exception`` instance to raise. The list is popped left-to-right
    per call; exhaustion raises ``AssertionError`` to surface test bugs.
    """
    async def _fake_validated_stream(
        provider, model, system_prompt, messages, tools,
        temperature, max_tokens, *, thinking_budget=None,
        thinking_effort=None, tool_choice=None,
    ):
        queue = outcomes_by_model.get(model.model_id)
        if not queue:
            raise AssertionError(
                f"no stub outcome queued for {model.model_id} "
                f"(outcomes exhausted or never seeded)"
            )
        step = queue.pop(0)
        if isinstance(step, BaseException):
            raise step
        if step == "ok":
            return await _noop_stream()
        raise AssertionError(f"unrecognised stub step {step!r}")

    def _fake_get_provider(name: str):
        return _StubProvider(name)

    monkeypatch.setattr(
        "cyrenza.llm.providers._validated_stream",
        _fake_validated_stream,
    )
    monkeypatch.setattr(
        "cyrenza.llm.providers.get_provider",
        _fake_get_provider,
    )


def _plan(primary_id: str, fallback_ids: list[str]) -> ExecutionPlan:
    primary = MODELS[primary_id]
    fallbacks = tuple(MODELS[fid] for fid in fallback_ids)
    return ExecutionPlan(
        primary=primary,
        fallbacks=fallbacks,
        system_prompt="you are a test",
        messages=({"role": "user", "content": "hi"},),
        tools=None,
        temperature=0.7,
        max_tokens=256,
        tenant_id="test-tenant",
        agent_id="test-agent",
    )


def _make_quota_exc(status=400, message="Your credit balance is too low"):
    """Synthetic SDK-shape 400 quota error that the classifier maps to
    ``QuotaExhaustedError``."""
    cls = type("BadRequestError", (Exception,), {})
    exc = cls(message)
    exc.status_code = status
    return exc


def _make_transient_exc(status=500, message="Internal server error"):
    cls = type("APIStatusError", (Exception,), {})
    exc = cls(message)
    exc.status_code = status
    return exc


# ---------------------------------------------------------------------------
# Executor — happy path
# ---------------------------------------------------------------------------


class TestPrimarySuccess:
    @pytest.mark.asyncio
    async def test_primary_hit_no_fallbacks_walked(self, monkeypatch):
        _install_stream_stub(monkeypatch, {
            "claude-sonnet-4-6": ["ok"],
        })
        plan = _plan("claude-sonnet-4-6", ["gpt-4o", "gemini-2.5-flash"])

        events, active_model, active_provider, decision = await execute(plan)

        assert active_model.model_id == "claude-sonnet-4-6"
        assert active_provider == "anthropic"
        assert decision.outcome == "primary_hit"
        assert decision.active_provider == "anthropic"
        assert decision.error_class == "none"
        assert decision.attempt_count == 1
        assert decision.notes == ("anthropic: ok",)
        assert decision.primary_provider == "anthropic"
        assert decision.tenant_id == "test-tenant"
        assert decision.agent_id == "test-agent"
        # events must be the iterator handed back — caller iterates it.
        assert hasattr(events, "__anext__")

    @pytest.mark.asyncio
    async def test_latency_ms_populated(self, monkeypatch):
        _install_stream_stub(monkeypatch, {"claude-sonnet-4-6": ["ok"]})
        plan = _plan("claude-sonnet-4-6", [])

        _, _, _, decision = await execute(plan)
        assert decision.latency_ms is not None
        assert decision.latency_ms >= 0


# ---------------------------------------------------------------------------
# Executor — retry path
# ---------------------------------------------------------------------------


class TestTransientRetry:
    @pytest.mark.asyncio
    async def test_transient_fail_then_retry_succeeds(self, monkeypatch):
        _install_stream_stub(monkeypatch, {
            "claude-sonnet-4-6": [_make_transient_exc(), "ok"],
        })
        plan = _plan("claude-sonnet-4-6", ["gpt-4o"])

        _, active_model, _, decision = await execute(plan)

        assert active_model.model_id == "claude-sonnet-4-6"
        assert decision.outcome == "primary_hit"
        # Retry success wipes error_class — the turn was rescued in place.
        assert decision.error_class == "none"
        assert decision.attempt_count == 2
        # notes capture: first transient attempt, then retry_ok.
        assert decision.notes[0] == "anthropic: TransientProviderError"
        assert decision.notes[1].startswith("anthropic: retry_ok@")

    @pytest.mark.asyncio
    async def test_all_retries_fail_then_fallback_rescues(self, monkeypatch):
        _install_stream_stub(monkeypatch, {
            "claude-sonnet-4-6": [
                _make_transient_exc(),   # primary
                _make_transient_exc(),   # retry 1
                _make_transient_exc(),   # retry 2
            ],
            "gpt-4o": ["ok"],
        })
        plan = _plan("claude-sonnet-4-6", ["gpt-4o", "gemini-2.5-flash"])

        _, active_model, active_provider, decision = await execute(plan)

        assert active_model.model_id == "gpt-4o"
        assert active_provider == "openai"
        assert decision.outcome == "fallback"
        # error_class persists the primary's root cause through the
        # fallback — operators want to see what the fallback rescued
        # FROM, not "none".
        assert decision.error_class == "TransientProviderError"
        # Primary: 1 failure + 2 retries = 3 notes on primary; +1 on
        # the successful fallback attempt = 4 total.
        assert decision.attempt_count == 4


# ---------------------------------------------------------------------------
# Executor — durable errors skip retries
# ---------------------------------------------------------------------------


class TestDurableSkipsRetries:
    @pytest.mark.asyncio
    async def test_quota_skips_retries_straight_to_fallback(self, monkeypatch):
        _install_stream_stub(monkeypatch, {
            "claude-sonnet-4-6": [_make_quota_exc()],
            "gpt-4o": ["ok"],
        })
        plan = _plan("claude-sonnet-4-6", ["gpt-4o"])

        _, active_model, _, decision = await execute(plan)

        assert active_model.model_id == "gpt-4o"
        assert decision.outcome == "fallback"
        assert decision.error_class == "QuotaExhaustedError"
        # Quota hit → exactly 1 primary attempt + 1 fallback attempt.
        # Any retries would burn ~7s on a billing state that won't heal.
        assert decision.attempt_count == 2
        assert decision.notes[0] == "anthropic: QuotaExhaustedError"
        assert decision.notes[1] == "openai: ok"


# ---------------------------------------------------------------------------
# Executor — exhaustion
# ---------------------------------------------------------------------------


class TestAllProvidersFailed:
    @pytest.mark.asyncio
    async def test_raises_all_providers_failed(self, monkeypatch):
        _install_stream_stub(monkeypatch, {
            "claude-sonnet-4-6": [_make_quota_exc()],
            "gpt-4o": [_make_quota_exc()],
            "gemini-2.5-flash": [_make_quota_exc()],
        })
        plan = _plan(
            "claude-sonnet-4-6",
            ["gpt-4o", "gemini-2.5-flash"],
        )

        with pytest.raises(AllProvidersFailedError):
            await execute(plan)

    @pytest.mark.asyncio
    async def test_all_failed_outcome_empty_fallback_chain(self, monkeypatch):
        _install_stream_stub(monkeypatch, {
            "claude-sonnet-4-6": [_make_quota_exc()],
        })
        plan = _plan("claude-sonnet-4-6", [])

        with pytest.raises(AllProvidersFailedError):
            await execute(plan)


# ---------------------------------------------------------------------------
# Executor — classifier integration
# ---------------------------------------------------------------------------


class TestClassifierDispatch:
    @pytest.mark.asyncio
    async def test_rate_limit_classified_and_tagged(self, monkeypatch):
        # 429 with no quota-marker body → RateLimitError (transient).
        # Rate-limit is a TransientProviderError subclass in the
        # Phase 0 hierarchy, so retries kick in. We want to confirm
        # the error_class tag reaches the decision even when retries
        # ultimately fail over.
        rate_exc = type("RateLimitError", (Exception,), {})("Too many requests")
        rate_exc.status_code = 429

        _install_stream_stub(monkeypatch, {
            "claude-sonnet-4-6": [rate_exc, rate_exc, rate_exc],
            "gpt-4o": ["ok"],
        })
        plan = _plan("claude-sonnet-4-6", ["gpt-4o"])

        _, _, _, decision = await execute(plan)

        assert decision.outcome == "fallback"
        assert decision.error_class == "RateLimitError"


# ---------------------------------------------------------------------------
# Shim — stream_with_fallback delegates to executor
# ---------------------------------------------------------------------------


class TestShimDelegation:
    @pytest.mark.asyncio
    async def test_shim_returns_three_tuple(self, monkeypatch):
        """Callers in cyrenza.pipeline.stream (and 4+ test files)
        unpack a 3-tuple. The shim must preserve that shape — the
        RoutingDecision is dropped at the shim boundary."""
        _install_stream_stub(monkeypatch, {"claude-sonnet-4-6": ["ok"]})
        from cyrenza.llm.providers import stream_with_fallback

        result = await stream_with_fallback(
            model=MODELS["claude-sonnet-4-6"],
            system_prompt="test",
            messages=[{"role": "user", "content": "hi"}],
            tools=None,
            temperature=0.7,
            max_tokens=256,
        )

        assert isinstance(result, tuple)
        assert len(result) == 3
        events, active_model, active_provider = result
        assert active_model.model_id == "claude-sonnet-4-6"
        assert active_provider == "anthropic"
        assert hasattr(events, "__anext__")

    @pytest.mark.asyncio
    async def test_shim_flag_off_uses_legacy_path(self, monkeypatch):
        """With routing_v2_executor_enabled=False the shim must fall
        through to the preserved legacy path. This is the rollback
        escape hatch — kill-switch flip must be a live knob."""
        from cyrenza.config import get_settings
        from cyrenza.llm import providers as providers_mod

        monkeypatch.setattr(
            get_settings(), "routing_v2_executor_enabled", False, raising=False,
        )

        called = {"legacy": False}

        async def _fake_legacy(*args, **kwargs):
            called["legacy"] = True
            return (await _noop_stream()), MODELS["claude-sonnet-4-6"], "anthropic"

        monkeypatch.setattr(
            providers_mod, "_legacy_stream_with_fallback", _fake_legacy,
        )

        result = await providers_mod.stream_with_fallback(
            model=MODELS["claude-sonnet-4-6"],
            system_prompt="test",
            messages=[{"role": "user", "content": "hi"}],
            tools=None,
            temperature=0.7,
            max_tokens=256,
        )
        assert called["legacy"] is True
        assert result[1].model_id == "claude-sonnet-4-6"

    @pytest.mark.asyncio
    async def test_shim_fallback_chain_comes_from_registry(self, monkeypatch):
        """The shim must build its ExecutionPlan with fallbacks sourced
        from registry.get_fallback_models(primary.provider) — that
        keeps the Phase 1 shim byte-compatible with legacy behaviour.
        If a fallback succeeds, the active model must be one of the
        registry's fallback entries."""
        from cyrenza.llm.providers import stream_with_fallback
        from cyrenza.llm.registry import FALLBACK_CHAINS
        from cyrenza.llm.registry import MODELS as M

        expected_chain = FALLBACK_CHAINS["anthropic"]
        first_fallback_id = expected_chain[0]

        _install_stream_stub(monkeypatch, {
            "claude-sonnet-4-6": [_make_quota_exc()],
            first_fallback_id: ["ok"],
        })

        _, active_model, active_provider = await stream_with_fallback(
            model=M["claude-sonnet-4-6"],
            system_prompt="",
            messages=[{"role": "user", "content": "hi"}],
            tools=None,
            temperature=0.7,
            max_tokens=256,
        )
        assert active_model.model_id == first_fallback_id
        assert active_provider == M[first_fallback_id].provider


# ---------------------------------------------------------------------------
# Decision contract — emission side-effects don't break the stream
# ---------------------------------------------------------------------------


class TestDecisionContract:
    @pytest.mark.asyncio
    async def test_decision_returned_is_frozen_dataclass(self, monkeypatch):
        _install_stream_stub(monkeypatch, {"claude-sonnet-4-6": ["ok"]})
        plan = _plan("claude-sonnet-4-6", [])

        _, _, _, decision = await execute(plan)
        assert isinstance(decision, RoutingDecision)
        # Frozen — assigning to a field must raise.
        with pytest.raises(Exception):
            decision.outcome = "rejected"  # type: ignore[misc]

    @pytest.mark.asyncio
    async def test_selection_reason_defaults_to_legacy(self, monkeypatch):
        """Phase 1 has no router — every decision tags itself
        ``legacy_tier_default``. Phase 2 overrides this per pick."""
        _install_stream_stub(monkeypatch, {"claude-sonnet-4-6": ["ok"]})
        plan = _plan("claude-sonnet-4-6", [])

        _, _, _, decision = await execute(plan)
        assert decision.selection_reason == "legacy_tier_default"
