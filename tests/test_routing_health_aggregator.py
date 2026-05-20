"""Phase 3 — unit tests for :mod:`cyrenza.llm.routing.health_aggregator`.

Uses a minimal fake-Redis that implements only the surface the
aggregator touches (get / set / incr / expire / delete / mget). Real
Redis is exercised by the ``rate-limit-integration`` CI job; this
suite nails the state-transition contract and the fail-open
behaviour so every subsequent phase consumes a reliable aggregator.
"""

from __future__ import annotations

import json
import time
from typing import Any

import pytest

from cyrenza.exceptions import (
    AuthFailedError,
    ContextExceededError,
    InvalidRequestError,
    QuotaExhaustedError,
    RateLimitError,
    SafetyRefusalError,
    TransientProviderError,
)
from cyrenza.llm.routing import health_aggregator as ha


# ---------------------------------------------------------------------------
# Fake Redis — just enough to drive the aggregator
# ---------------------------------------------------------------------------


class FakeRedis:
    """In-memory stand-in for aioredis. Supports a TTL model precise
    enough for the aggregator's expectations — TTLs that have elapsed
    on the wall clock cause subsequent GETs to return None.
    """

    def __init__(self) -> None:
        self._kv: dict[str, str] = {}
        self._expiry: dict[str, float] = {}
        # When set True, every op raises — the fail-open path proof.
        self.fail_ops: bool = False
        # Capture mget call counts — asserted by the bulk-read test.
        self.mget_calls: int = 0

    def _check_expiry(self, key: str) -> None:
        exp = self._expiry.get(key)
        if exp is not None and exp <= time.time():
            self._kv.pop(key, None)
            self._expiry.pop(key, None)

    def _maybe_fail(self) -> None:
        if self.fail_ops:
            raise RuntimeError("fake-redis simulated outage")

    async def get(self, key: str) -> str | None:
        self._maybe_fail()
        self._check_expiry(key)
        return self._kv.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        self._maybe_fail()
        self._kv[key] = value
        if ex is not None:
            self._expiry[key] = time.time() + ex
        else:
            self._expiry.pop(key, None)
        return True

    async def incr(self, key: str) -> int:
        self._maybe_fail()
        self._check_expiry(key)
        cur = int(self._kv.get(key, "0"))
        cur += 1
        self._kv[key] = str(cur)
        return cur

    async def expire(self, key: str, seconds: int) -> bool:
        self._maybe_fail()
        if key in self._kv:
            self._expiry[key] = time.time() + seconds
            return True
        return False

    async def delete(self, *keys: str) -> int:
        self._maybe_fail()
        removed = 0
        for k in keys:
            if self._kv.pop(k, None) is not None:
                self._expiry.pop(k, None)
                removed += 1
        return removed

    async def mget(self, keys: list[str]) -> list[str | None]:
        self._maybe_fail()
        self.mget_calls += 1
        out: list[str | None] = []
        for k in keys:
            self._check_expiry(k)
            out.append(self._kv.get(k))
        return out


# ---------------------------------------------------------------------------
# QuotaExhaustedError → BILLING_BLOCKED
# ---------------------------------------------------------------------------


class TestBillingBlocked:
    @pytest.mark.asyncio
    async def test_quota_error_writes_billing_blocked_1h(self):
        r = FakeRedis()
        await ha.record(
            r, provider="anthropic", model_id="claude-sonnet-4-6",
            error_class=QuotaExhaustedError,
        )
        cur = await ha.state(r, provider="anthropic", model_id="claude-sonnet-4-6")
        assert cur == ha.BILLING_BLOCKED
        # TTL roughly 1h — we don't time-travel, just confirm
        # the key has an expiry in the right order of magnitude.
        exp = r._expiry["health:anthropic:claude-sonnet-4-6"]
        assert exp - time.time() > 3500

    @pytest.mark.asyncio
    async def test_quota_block_survives_success_clear(self):
        """Billing is durable — a one-off success does NOT top up
        the account. TTL expiry is the only way out."""
        r = FakeRedis()
        await ha.record(
            r, provider="anthropic", model_id="claude-sonnet-4-6",
            error_class=QuotaExhaustedError,
        )
        await ha.record_success(
            r, provider="anthropic", model_id="claude-sonnet-4-6",
        )
        assert await ha.state(
            r, provider="anthropic", model_id="claude-sonnet-4-6",
        ) == ha.BILLING_BLOCKED


# ---------------------------------------------------------------------------
# RateLimitError → RATE_LIMITED with Retry-After TTL
# ---------------------------------------------------------------------------


class TestRateLimited:
    @pytest.mark.asyncio
    async def test_rate_limit_respects_retry_after(self):
        r = FakeRedis()
        await ha.record(
            r, provider="openai", model_id="gpt-5.4",
            error_class=RateLimitError, retry_after=30,
        )
        cur = await ha.state(r, provider="openai", model_id="gpt-5.4")
        assert cur == ha.RATE_LIMITED
        exp = r._expiry["health:openai:gpt-5.4"]
        # Retry-After 30s → TTL in (29, 31).
        remaining = exp - time.time()
        assert 29 <= remaining <= 31

    @pytest.mark.asyncio
    async def test_rate_limit_success_clears_state(self):
        r = FakeRedis()
        await ha.record(
            r, provider="openai", model_id="gpt-5.4",
            error_class=RateLimitError, retry_after=30,
        )
        await ha.record_success(
            r, provider="openai", model_id="gpt-5.4",
        )
        assert await ha.state(
            r, provider="openai", model_id="gpt-5.4",
        ) == ha.HEALTHY

    @pytest.mark.asyncio
    async def test_rate_limit_missing_retry_after_uses_default(self):
        r = FakeRedis()
        await ha.record(
            r, provider="openai", model_id="gpt-5.4",
            error_class=RateLimitError, retry_after=None,
        )
        # 60s default lives inside the aggregator; we confirm by TTL
        # order-of-magnitude rather than exact equality.
        exp = r._expiry["health:openai:gpt-5.4"]
        assert 55 <= exp - time.time() <= 65


# ---------------------------------------------------------------------------
# TransientProviderError — burst detector → DEGRADED
# ---------------------------------------------------------------------------


class TestDegraded:
    @pytest.mark.asyncio
    async def test_below_threshold_stays_healthy(self):
        """One + two transient errors keep the state healthy — only
        the third flips DEGRADED."""
        r = FakeRedis()
        for _ in range(2):
            await ha.record(
                r, provider="google", model_id="gemini-2.5-pro",
                error_class=TransientProviderError,
            )
        assert await ha.state(
            r, provider="google", model_id="gemini-2.5-pro",
        ) == ha.HEALTHY

    @pytest.mark.asyncio
    async def test_threshold_crossing_flips_degraded(self):
        r = FakeRedis()
        for _ in range(3):
            await ha.record(
                r, provider="google", model_id="gemini-2.5-pro",
                error_class=TransientProviderError,
            )
        assert await ha.state(
            r, provider="google", model_id="gemini-2.5-pro",
        ) == ha.DEGRADED

    @pytest.mark.asyncio
    async def test_success_clears_degraded_and_counter(self):
        r = FakeRedis()
        for _ in range(3):
            await ha.record(
                r, provider="google", model_id="gemini-2.5-pro",
                error_class=TransientProviderError,
            )
        await ha.record_success(
            r, provider="google", model_id="gemini-2.5-pro",
        )
        # State cleared.
        assert await ha.state(
            r, provider="google", model_id="gemini-2.5-pro",
        ) == ha.HEALTHY
        # Counter cleared — a fresh window starts now.
        assert "health_counter:google:gemini-2.5-pro" not in r._kv


# ---------------------------------------------------------------------------
# AuthFailedError → DEAD
# ---------------------------------------------------------------------------


class TestDead:
    @pytest.mark.asyncio
    async def test_auth_failure_marks_dead(self):
        r = FakeRedis()
        await ha.record(
            r, provider="anthropic", model_id="claude-opus-4-6",
            error_class=AuthFailedError,
        )
        cur = await ha.state(
            r, provider="anthropic", model_id="claude-opus-4-6",
        )
        assert cur == ha.DEAD


# ---------------------------------------------------------------------------
# Untracked error classes — request-shape failures
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("err_cls", [
    InvalidRequestError,
    SafetyRefusalError,
    ContextExceededError,
])
@pytest.mark.asyncio
async def test_request_shape_errors_do_not_mark_provider(err_cls):
    """Invalid request / safety / context-exceeded describe the
    REQUEST, not the provider. A malformed payload from tenant A
    should not penalise tenant B's next call to the same model."""
    r = FakeRedis()
    await ha.record(
        r, provider="anthropic", model_id="claude-sonnet-4-6",
        error_class=err_cls,
    )
    cur = await ha.state(
        r, provider="anthropic", model_id="claude-sonnet-4-6",
    )
    assert cur == ha.HEALTHY


# ---------------------------------------------------------------------------
# healthmap — bulk read the router consumes
# ---------------------------------------------------------------------------


class TestHealthmap:
    @pytest.mark.asyncio
    async def test_empty_input_skips_redis(self):
        r = FakeRedis()
        out = await ha.healthmap(r, [])
        assert out == {}
        assert r.mget_calls == 0

    @pytest.mark.asyncio
    async def test_healthy_models_absent_from_map(self):
        """Router reads ``health.get(model_id, HEALTHY)`` — HEALTHY
        is encoded as absence, so we keep the map small (only
        non-healthy entries)."""
        r = FakeRedis()
        await ha.record(
            r, provider="anthropic", model_id="claude-sonnet-4-6",
            error_class=QuotaExhaustedError,
        )
        out = await ha.healthmap(r, [
            ("anthropic", "claude-sonnet-4-6"),
            ("openai", "gpt-5.4"),
            ("google", "gemini-2.5-pro"),
        ])
        assert out == {"claude-sonnet-4-6": ha.BILLING_BLOCKED}

    @pytest.mark.asyncio
    async def test_bulk_read_is_one_mget_not_n(self):
        r = FakeRedis()
        await ha.record(
            r, provider="openai", model_id="gpt-5.4",
            error_class=RateLimitError, retry_after=10,
        )
        _ = await ha.healthmap(r, [
            ("openai", "gpt-5.4"),
            ("openai", "gpt-5.4-mini"),
            ("anthropic", "claude-haiku-4-5"),
        ])
        assert r.mget_calls == 1


# ---------------------------------------------------------------------------
# Fail-open — Redis outage must never break the caller
# ---------------------------------------------------------------------------


class TestFailOpen:
    @pytest.mark.asyncio
    async def test_state_returns_healthy_on_outage(self):
        r = FakeRedis()
        r.fail_ops = True
        cur = await ha.state(
            r, provider="anthropic", model_id="claude-sonnet-4-6",
        )
        assert cur == ha.HEALTHY

    @pytest.mark.asyncio
    async def test_record_swallows_outage(self):
        r = FakeRedis()
        r.fail_ops = True
        # Must not raise.
        await ha.record(
            r, provider="openai", model_id="gpt-5.4",
            error_class=RateLimitError, retry_after=15,
        )

    @pytest.mark.asyncio
    async def test_healthmap_returns_empty_on_outage(self):
        r = FakeRedis()
        r.fail_ops = True
        out = await ha.healthmap(r, [("openai", "gpt-5.4")])
        assert out == {}

    @pytest.mark.asyncio
    async def test_nil_redis_is_noop(self):
        """Passing ``redis=None`` (e.g. Redis init hasn't run yet)
        must short-circuit without touching any connection."""
        await ha.record(
            None, provider="x", model_id="y",
            error_class=RateLimitError, retry_after=10,
        )
        assert await ha.state(None, provider="x", model_id="y") == ha.HEALTHY
        assert await ha.healthmap(None, [("x", "y")]) == {}


# ---------------------------------------------------------------------------
# Feature-flag kill switch
# ---------------------------------------------------------------------------


class TestFlagOff:
    @pytest.mark.asyncio
    async def test_disabled_flag_makes_record_a_noop(self, monkeypatch):
        """When ``routing_v2_redis_health_enabled=False`` the aggregator
        is a no-op end to end — no keys written, every state read
        returns HEALTHY."""
        r = FakeRedis()
        settings = __import__(
            "cyrenza.config", fromlist=["get_settings"],
        ).get_settings()
        monkeypatch.setattr(
            settings, "routing_v2_redis_health_enabled", False,
        )
        await ha.record(
            r, provider="anthropic", model_id="claude-sonnet-4-6",
            error_class=QuotaExhaustedError,
        )
        assert r._kv == {}
        cur = await ha.state(
            r, provider="anthropic", model_id="claude-sonnet-4-6",
        )
        assert cur == ha.HEALTHY


# ---------------------------------------------------------------------------
# Force state — break-glass
# ---------------------------------------------------------------------------


class TestForceState:
    @pytest.mark.asyncio
    async def test_force_billing_blocked_pins_state(self):
        r = FakeRedis()
        await ha.force_state(
            r, provider="anthropic", model_id="claude-sonnet-4-6",
            target_state=ha.BILLING_BLOCKED,
        )
        assert await ha.state(
            r, provider="anthropic", model_id="claude-sonnet-4-6",
        ) == ha.BILLING_BLOCKED

    @pytest.mark.asyncio
    async def test_force_healthy_clears_state_and_counter(self):
        r = FakeRedis()
        for _ in range(3):
            await ha.record(
                r, provider="google", model_id="gemini-2.5-pro",
                error_class=TransientProviderError,
            )
        await ha.force_state(
            r, provider="google", model_id="gemini-2.5-pro",
            target_state=ha.HEALTHY,
        )
        assert await ha.state(
            r, provider="google", model_id="gemini-2.5-pro",
        ) == ha.HEALTHY
        # Counter also cleared — so the next burst starts fresh.
        assert "health_counter:google:gemini-2.5-pro" not in r._kv

    @pytest.mark.asyncio
    async def test_force_state_honours_explicit_ttl(self):
        r = FakeRedis()
        await ha.force_state(
            r, provider="openai", model_id="gpt-5.4",
            target_state=ha.DEGRADED, ttl_s=15,
        )
        exp = r._expiry["health:openai:gpt-5.4"]
        assert 14 <= exp - time.time() <= 16


# ---------------------------------------------------------------------------
# Snapshot — admin endpoint shape
# ---------------------------------------------------------------------------


class TestSnapshot:
    @pytest.mark.asyncio
    async def test_snapshot_returns_healthy_row_for_missing_key(self):
        r = FakeRedis()
        rows = await ha.snapshot(r, [("openai", "gpt-5.4")])
        assert rows == [{
            "provider": "openai",
            "model_id": "gpt-5.4",
            "state": ha.HEALTHY,
        }]

    @pytest.mark.asyncio
    async def test_snapshot_returns_full_record_for_blocked(self):
        r = FakeRedis()
        await ha.record(
            r, provider="anthropic", model_id="claude-sonnet-4-6",
            error_class=QuotaExhaustedError,
        )
        rows = await ha.snapshot(
            r, [("anthropic", "claude-sonnet-4-6")],
        )
        assert rows[0]["state"] == ha.BILLING_BLOCKED
        assert rows[0]["error_class"] == "QuotaExhaustedError"
        assert rows[0]["last_transition"] is not None


# ---------------------------------------------------------------------------
# Malformed payload — parse failure degrades to healthy
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_corrupt_state_payload_degrades_to_healthy():
    """If a key somehow holds junk (e.g. key collision, manual set,
    partial write), every read path must degrade to HEALTHY rather
    than crash. Fail-open is the aggregator's invariant."""
    r = FakeRedis()
    r._kv["health:openai:gpt-5.4"] = "not json {"
    r._expiry["health:openai:gpt-5.4"] = time.time() + 30
    assert await ha.state(
        r, provider="openai", model_id="gpt-5.4",
    ) == ha.HEALTHY
    assert await ha.healthmap(r, [("openai", "gpt-5.4")]) == {}
