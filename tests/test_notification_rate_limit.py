"""PR3.D4 — per-(user, watcher) notification rate limit.

The first ``notification_max_per_hour`` deliveries pass; the rest are
dropped and ticked on
``cyrenza_notification_rate_limited_total{channel}``. Redis errors
fail-open (a Redis outage must not silence a legitimate alert).
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.watchers.notification import _consume_rate_token


@pytest.mark.asyncio
async def test_first_n_tokens_granted_then_blocked():
    """A fake Redis whose Lua eval returns 1 for the first 3 calls and
    0 thereafter simulates a sliding window that's just been filled."""
    fake_redis = AsyncMock()
    grants = [1, 1, 1, 0, 0, 0]
    eval_calls = {"i": 0}

    async def _fake_eval(*args, **kwargs):
        i = eval_calls["i"]
        eval_calls["i"] += 1
        return grants[i] if i < len(grants) else 0

    fake_redis.eval = _fake_eval

    metric_calls: list[str] = []

    def _spy_metric(*, channel):
        metric_calls.append(channel)

    with patch("cyrenza.db.get_redis", new=lambda: fake_redis), \
         patch(
            "cyrenza.observability.metrics.record_notification_rate_limited",
            new=_spy_metric,
         ):
        results = []
        for _ in range(6):
            granted = await _consume_rate_token("u1", "w1", "email")
            results.append(granted)

    assert results == [True, True, True, False, False, False]
    assert metric_calls == ["email", "email", "email"]


@pytest.mark.asyncio
async def test_redis_error_fails_open():
    """A Redis exception during eval must NOT block the notification —
    the cap is best-effort, not a hard gate. We'd rather over-notify
    than silently drop a high-severity alert under outage."""
    fake_redis = AsyncMock()

    async def _broken_eval(*args, **kwargs):
        raise RuntimeError("redis unreachable")

    fake_redis.eval = _broken_eval

    with patch("cyrenza.db.get_redis", new=lambda: fake_redis):
        granted = await _consume_rate_token("u1", "w1", "slack")

    assert granted is True


@pytest.mark.asyncio
async def test_zero_cap_disables_gate():
    """Setting ``notification_max_per_hour=0`` disables the gate
    (intentional escape hatch for ops who want unbounded fan-out)."""
    fake_redis = AsyncMock()
    fake_redis.eval = AsyncMock(return_value=0)

    class _SettingsZero:
        notification_max_per_hour = 0

    with patch("cyrenza.watchers.notification.get_settings",
               new=lambda: _SettingsZero), \
         patch("cyrenza.db.get_redis", new=lambda: fake_redis):
        granted = await _consume_rate_token("u1", "w1", "email")

    assert granted is True
    fake_redis.eval.assert_not_called()
