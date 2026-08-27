"""Redis outage mid-stream — fallback transition is clean.

The rate-limit middleware treats Redis as the primary counter and the
in-memory dict as the safety net. The audit called out that we had
no end-to-end proof the transition works under real outage conditions
— only unit-level evidence that the fallback path exists.

This file spins up real Redis, drives real rate-limit traffic through
it, kills the client mid-stream, and verifies:

  * Pre-outage: Redis path increments the live counter.
  * Transition: the outage does not propagate a 5xx to callers.
  * Post-outage: in-memory fallback admits + rejects against the
    same configured cap as the Redis path.
  * Recovery: when Redis comes back, the helpers use it again (the
    in-memory path was never the permanent home).

Runs under ``real_redis``.
"""

from __future__ import annotations

import os

import pytest
import pytest_asyncio
import redis.asyncio as aioredis
from fastapi import HTTPException

pytestmark = pytest.mark.real_redis


def _redis_url() -> str:
    url = os.environ.get("CYRENZA_TEST_REDIS_URL", "").strip()
    if not url:
        pytest.skip(
            "real_redis tests require an explicit disposable CYRENZA_TEST_REDIS_URL"
        )
    return url


@pytest_asyncio.fixture
async def real_redis():
    """Real Redis client wired into ``cyrenza.db._redis``. Flushed both
    sides of each test so fallback state (a module-level dict) is clean."""
    url = _redis_url()
    client = aioredis.from_url(url, decode_responses=True)
    try:
        await client.ping()
    except Exception:
        pytest.skip(f"Redis unreachable at {url}")

    import cyrenza.db as _db
    previous = _db._redis
    _db._redis = client

    await client.flushdb()
    # Clear the in-memory fallback so prior tests' counters don't leak in.
    from cyrenza.auth.middleware import _inmem_buckets
    _inmem_buckets.clear()

    try:
        yield client
    finally:
        await client.flushdb()
        _inmem_buckets.clear()
        _db._redis = previous
        try:
            await client.aclose()
        except Exception:
            # Some tests close the client before teardown — tolerate it. Tenant
            # isolation is already flushed above.
            pass


@pytest.mark.asyncio
async def test_redis_path_increments_live_counter(real_redis):
    """Before any outage, rate-limit calls MUST increment the Redis key.
    This pins the pre-outage baseline so the fallback assertions are
    meaningful."""
    from cyrenza.auth.middleware import _check_tenant_rate_limit

    # Drive 10 requests; counter should land on Redis.
    for _ in range(10):
        await _check_tenant_rate_limit("ten-redis-live")

    # Find the bucket key (format: ratelimit:tenant:{id}:{window})
    keys = await real_redis.keys("ratelimit:tenant:ten-redis-live:*")
    assert len(keys) >= 1, "Expected at least one rate-limit bucket key in Redis"
    # Counter value should be 10.
    value = await real_redis.get(keys[0])
    assert int(value) == 10


@pytest.mark.asyncio
async def test_outage_mid_stream_does_not_5xx_the_caller(real_redis):
    """Kill the Redis client mid-stream. Subsequent rate-limit calls must
    succeed via in-memory fallback — never raise a non-429 exception to
    the caller (which would propagate to a 5xx in production)."""
    import cyrenza.db as _db
    from cyrenza.auth.middleware import _check_tenant_rate_limit

    # Pre-outage: 10 requests succeed via Redis.
    for _ in range(10):
        await _check_tenant_rate_limit("ten-outage-transition")

    # Simulate outage: point _redis at a freshly closed client.
    dead = aioredis.from_url("redis://127.0.0.1:1/0")
    await dead.aclose()
    _db._redis = dead

    # Post-outage: requests must still be admitted via in-memory fallback.
    # This must NOT raise an unexpected exception — only HTTPException(429)
    # is acceptable, and that only after the in-memory counter saturates.
    for _ in range(5):
        # Each of these goes through _inmem_rate_check.
        await _check_tenant_rate_limit("ten-outage-transition")


@pytest.mark.asyncio
async def test_inmem_fallback_enforces_the_same_cap(real_redis):
    """With Redis offline, the in-memory fallback must still enforce
    60/min for a tenant — the safety net cannot be a blank cheque."""
    import cyrenza.db as _db
    from cyrenza.auth.middleware import _check_tenant_rate_limit

    # Break Redis from the start.
    dead = aioredis.from_url("redis://127.0.0.1:1/0")
    await dead.aclose()
    _db._redis = dead

    tenant = "ten-inmem-cap"
    admitted = 0
    for _ in range(60):
        await _check_tenant_rate_limit(tenant)
        admitted += 1

    # 61st request under inmem fallback must 429.
    with pytest.raises(HTTPException) as exc:
        await _check_tenant_rate_limit(tenant)
    assert exc.value.status_code == 429
    # Retry-After header must still be emitted on the fallback path.
    assert "Retry-After" in exc.value.headers
    assert int(exc.value.headers["Retry-After"]) > 0

    assert admitted == 60


@pytest.mark.asyncio
async def test_recovery_resumes_redis_path(real_redis):
    """After Redis comes back, rate-limit calls should resume using Redis
    (not stay on the in-memory fallback)."""
    import cyrenza.db as _db
    from cyrenza.auth.middleware import _check_tenant_rate_limit

    tenant = "ten-recovery"

    # Step 1: outage.
    previous = _db._redis
    dead = aioredis.from_url("redis://127.0.0.1:1/0")
    await dead.aclose()
    _db._redis = dead
    for _ in range(3):
        await _check_tenant_rate_limit(tenant)

    # Step 2: recovery — restore the real client.
    _db._redis = previous
    # Flush any prior bucket for this tenant so the recovery counter starts at 0.
    pattern = f"ratelimit:tenant:{tenant}:*"
    for k in await previous.keys(pattern):
        await previous.delete(k)

    for _ in range(5):
        await _check_tenant_rate_limit(tenant)

    # Redis must now hold the post-recovery counter (value = 5, not 8).
    keys = await previous.keys(pattern)
    assert len(keys) >= 1, "Expected Redis bucket to repopulate after recovery"
    value = await previous.get(keys[0])
    assert int(value) == 5, (
        f"Recovery path should write to Redis, not cumulative in-mem. Got {value}."
    )


@pytest.mark.asyncio
async def test_fallback_isolates_tenants(real_redis):
    """The in-memory fallback must still namespace by tenant — one
    tenant exhausting its cap mustn't evict another tenant's bucket."""
    import cyrenza.db as _db
    from cyrenza.auth.middleware import _check_tenant_rate_limit

    dead = aioredis.from_url("redis://127.0.0.1:1/0")
    await dead.aclose()
    _db._redis = dead

    # Tenant A hits its cap under fallback.
    for _ in range(60):
        await _check_tenant_rate_limit("ten-iso-a")
    with pytest.raises(HTTPException) as exc:
        await _check_tenant_rate_limit("ten-iso-a")
    assert exc.value.status_code == 429

    # Tenant B on the same fallback dict must still have its full cap.
    for _ in range(60):
        await _check_tenant_rate_limit("ten-iso-b")
    with pytest.raises(HTTPException) as exc:
        await _check_tenant_rate_limit("ten-iso-b")
    assert exc.value.status_code == 429
