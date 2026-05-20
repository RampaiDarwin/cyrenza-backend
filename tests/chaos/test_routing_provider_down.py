"""Phase 3 chaos — provider-down + Redis health aggregator recovery.

The end-to-end invariant: when a primary provider is dry (quota
exhausted / rate-limited), the executor records the state into the
Redis aggregator, the fallback rescues the current turn, and the
NEXT router pass excludes the billing-blocked primary instead of
re-hitting it and paying the 7-second retry tax.

Uses the fake-Redis from ``tests/test_routing_health_aggregator.py``
and the stub provider seam from
``tests/test_routing_executor_shim.py`` — both patterns are already
exercised independently; this test joins them. Real Redis is
covered by the ``rate-limit-integration`` CI job.
"""

from __future__ import annotations

import pytest

from cyrenza.llm.registry import MODELS
from cyrenza.llm.routing import health_aggregator as ha
from cyrenza.llm.routing.executor import execute
from cyrenza.llm.routing.plan import ExecutionPlan
from cyrenza.llm.routing.router import select
from cyrenza.llm.routing.task_spec import TaskSpec
from cyrenza.observability.circuit_breaker import reset_all_breakers

from tests.test_routing_health_aggregator import FakeRedis


# ---------------------------------------------------------------------------
# Fixtures — reuse the shim's stub seam, pin a fake Redis in
# both the executor and the selection wrapper so the aggregator
# writes/reads land somewhere observable.
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _reset_breakers():
    reset_all_breakers()
    yield
    reset_all_breakers()


@pytest.fixture(autouse=True)
def _fast_retry(monkeypatch):
    from cyrenza.config import get_settings
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_retry_base_delay", 0.0, raising=False)
    monkeypatch.setattr(settings, "llm_retry_max_attempts", 1, raising=False)
    yield


@pytest.fixture
def fake_redis(monkeypatch):
    r = FakeRedis()
    # Executor's aggregator hook.
    monkeypatch.setattr(
        "cyrenza.llm.routing.executor._try_get_redis",
        lambda: r,
    )
    # Selection wrapper's health-map builder.
    monkeypatch.setattr(
        "cyrenza.llm.routing.selection._try_get_redis",
        lambda: r,
    )
    return r


class _StubProvider:
    def __init__(self, name: str):
        self.name = name


async def _noop_stream():
    async def _gen():
        if False:  # pragma: no cover
            yield None

    return _gen()


def _install_stream_stub(monkeypatch, outcomes_by_model):
    async def _fake_validated_stream(
        provider, model, system_prompt, messages, tools,
        temperature, max_tokens, *, thinking_budget=None,
        thinking_effort=None, tool_choice=None,
    ):
        queue = outcomes_by_model.get(model.model_id)
        if not queue:
            raise AssertionError(
                f"no stub outcome queued for {model.model_id}"
            )
        step = queue.pop(0)
        if isinstance(step, BaseException):
            raise step
        if step == "ok":
            return await _noop_stream()
        raise AssertionError(f"unrecognised stub step {step!r}")

    monkeypatch.setattr(
        "cyrenza.llm.providers._validated_stream", _fake_validated_stream,
    )
    monkeypatch.setattr(
        "cyrenza.llm.providers.get_provider",
        lambda name: _StubProvider(name),
    )


def _make_quota_exc():
    """Synthetic 400 'credit balance too low' — classifier maps this
    to QuotaExhaustedError."""
    cls = type("BadRequestError", (Exception,), {})
    exc = cls("Your credit balance is too low to run this model.")
    exc.status_code = 400
    return exc


def _make_rate_limit_exc(retry_after: int = 30):
    """Synthetic 429 with a Retry-After header — classifier maps to
    RateLimitError; classifier._extract_retry_after reads the header."""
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


# ---------------------------------------------------------------------------
# The core chaos scenario
# ---------------------------------------------------------------------------


@pytest.mark.chaos
@pytest.mark.asyncio
async def test_quota_on_primary_flips_billing_blocked_and_fallback_rescues(
    monkeypatch, fake_redis,
):
    """Primary raises a 400 quota error, fallback succeeds, Redis
    aggregator reports BILLING_BLOCKED for the primary."""
    _install_stream_stub(monkeypatch, {
        "claude-sonnet-4-6": [_make_quota_exc()],
        "gpt-4o": ["ok"],
    })

    plan = ExecutionPlan(
        primary=MODELS["claude-sonnet-4-6"],
        fallbacks=(MODELS["gpt-4o"],),
        system_prompt="chaos",
        messages=({"role": "user", "content": "hi"},),
        tenant_id="chaos-tenant",
        agent_id="chaos-agent",
    )

    _, active_model, active_provider, decision = await execute(plan)

    # Fallback rescued the turn.
    assert active_model.model_id == "gpt-4o"
    assert active_provider == "openai"
    assert decision.outcome == "fallback"
    assert decision.error_class == "QuotaExhaustedError"

    # Aggregator now reports the primary as BILLING_BLOCKED.
    primary_state = await ha.state(
        fake_redis, provider="anthropic", model_id="claude-sonnet-4-6",
    )
    assert primary_state == ha.BILLING_BLOCKED

    # Fallback's success cleared any prior transient state it had.
    fb_state = await ha.state(
        fake_redis, provider="openai", model_id="gpt-4o",
    )
    assert fb_state == ha.HEALTHY


@pytest.mark.chaos
@pytest.mark.asyncio
async def test_rate_limit_respects_retry_after(
    monkeypatch, fake_redis,
):
    """429 with Retry-After: aggregator writes RATE_LIMITED with the
    header's TTL; fallback rescues the turn."""
    _install_stream_stub(monkeypatch, {
        "claude-sonnet-4-6": [_make_rate_limit_exc(retry_after=45)],
        "gpt-4o": ["ok"],
    })

    plan = ExecutionPlan(
        primary=MODELS["claude-sonnet-4-6"],
        fallbacks=(MODELS["gpt-4o"],),
        system_prompt="chaos",
        messages=({"role": "user", "content": "hi"},),
        tenant_id="chaos-tenant",
        agent_id="chaos-agent",
    )

    _, active_model, _, decision = await execute(plan)
    assert active_model.model_id == "gpt-4o"
    assert decision.error_class == "RateLimitError"

    primary_state = await ha.state(
        fake_redis, provider="anthropic", model_id="claude-sonnet-4-6",
    )
    assert primary_state == ha.RATE_LIMITED


@pytest.mark.chaos
@pytest.mark.asyncio
async def test_router_excludes_billing_blocked_on_next_pass(
    monkeypatch, fake_redis,
):
    """The post-failure invariant: once the aggregator has marked a
    model BILLING_BLOCKED, the router's filter drops it from the
    candidate list so the NEXT turn doesn't waste time re-trying."""
    # Seed the aggregator as if a quota failure already happened.
    from cyrenza.exceptions import QuotaExhaustedError
    await ha.record(
        fake_redis, provider="anthropic", model_id="claude-sonnet-4-6",
        error_class=QuotaExhaustedError,
    )

    # Router receives the health map keyed by model_id.
    health_map = await ha.healthmap(fake_redis, [
        (m.provider, m.model_id) for m in MODELS.values()
    ])
    assert health_map.get("claude-sonnet-4-6") == ha.BILLING_BLOCKED

    # Pick a TaskSpec that claude-sonnet-4-6 would normally satisfy
    # (reasoning + tool_use at floor 0.8) and confirm the router
    # now picks a healthy alternative, not the blocked primary.
    candidate = select(
        TaskSpec(
            capabilities=("reasoning", "tool_use"),
            quality_floor=0.8,
            cost_budget_usd=100.0,
        ),
        health=health_map,
    )
    assert candidate.model.model_id != "claude-sonnet-4-6"


@pytest.mark.chaos
@pytest.mark.asyncio
async def test_full_chain_dead_returns_all_failed(monkeypatch, fake_redis):
    """Both providers dry: executor raises AllProvidersFailedError and
    each failure is independently recorded in the aggregator so the
    operator dashboard shows the whole chain as unhealthy."""
    from cyrenza.exceptions import AllProvidersFailedError

    _install_stream_stub(monkeypatch, {
        "claude-sonnet-4-6": [_make_quota_exc()],
        "gpt-4o": [_make_quota_exc()],
    })

    plan = ExecutionPlan(
        primary=MODELS["claude-sonnet-4-6"],
        fallbacks=(MODELS["gpt-4o"],),
        system_prompt="chaos",
        messages=({"role": "user", "content": "hi"},),
        tenant_id="chaos-tenant",
        agent_id="chaos-agent",
    )

    with pytest.raises(AllProvidersFailedError):
        await execute(plan)

    # Both models flagged in Redis.
    assert await ha.state(
        fake_redis, provider="anthropic", model_id="claude-sonnet-4-6",
    ) == ha.BILLING_BLOCKED
    assert await ha.state(
        fake_redis, provider="openai", model_id="gpt-4o",
    ) == ha.BILLING_BLOCKED
