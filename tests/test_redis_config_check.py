"""Startup check for Redis `maxmemory-policy`.

Lives as a helper rather than a gate — production ops may have an
explicit reason to run an unsafe policy, and a startup abort would be
a worse outage than the occasional spurious re-auth the warning is
meant to prevent.
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from cyrenza.observability.redis_config_check import (
    check_redis_eviction_policy,
    classify_policy,
)


class TestClassifyPolicy:
    @pytest.mark.parametrize("policy", [
        "noeviction",
        "volatile-lru",
        "volatile-lfu",
        "volatile-random",
        "volatile-ttl",
    ])
    def test_safe_policies(self, policy):
        assert classify_policy(policy) == "safe"

    @pytest.mark.parametrize("policy", [
        "allkeys-lru",
        "allkeys-lfu",
        "allkeys-random",
    ])
    def test_unsafe_policies(self, policy):
        assert classify_policy(policy) == "unsafe"

    def test_empty_policy_unknown(self):
        assert classify_policy("") == "unknown"

    def test_case_and_whitespace_normalised(self):
        assert classify_policy("  NOEVICTION  ") == "safe"
        assert classify_policy("AllKeys-LRU") == "unsafe"


class TestCheckEvictionPolicy:
    @pytest.mark.asyncio
    async def test_warns_on_unsafe_policy(self, caplog):
        import logging
        caplog.set_level(logging.WARNING)

        client = AsyncMock()
        client.config_get = AsyncMock(
            return_value={"maxmemory-policy": "allkeys-lru"},
        )
        result = await check_redis_eviction_policy(client)
        assert result == {
            "policy": "allkeys-lru",
            "classification": "unsafe",
        }

    @pytest.mark.asyncio
    async def test_passes_silently_on_safe_policy(self):
        client = AsyncMock()
        client.config_get = AsyncMock(
            return_value={"maxmemory-policy": "noeviction"},
        )
        result = await check_redis_eviction_policy(client)
        assert result["classification"] == "safe"

    @pytest.mark.asyncio
    async def test_unknown_policy_does_not_crash(self):
        client = AsyncMock()
        client.config_get = AsyncMock(
            return_value={"maxmemory-policy": "future-new-policy-v42"},
        )
        result = await check_redis_eviction_policy(client)
        assert result["classification"] == "unknown"

    @pytest.mark.asyncio
    async def test_config_get_exception_is_tolerated(self):
        """Managed Redis sometimes refuses CONFIG GET. The check must
        return a stub result, not raise — it's informational."""
        client = AsyncMock()
        client.config_get = AsyncMock(side_effect=RuntimeError("CONFIG disabled"))
        result = await check_redis_eviction_policy(client)
        assert result == {"policy": "unknown", "classification": "unknown"}

    @pytest.mark.asyncio
    async def test_missing_key_in_response_tolerated(self):
        client = AsyncMock()
        client.config_get = AsyncMock(return_value={})
        result = await check_redis_eviction_policy(client)
        assert result["policy"] == ""
        assert result["classification"] == "unknown"
