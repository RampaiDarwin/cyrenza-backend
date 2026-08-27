"""Endpoint-layer rate limit — exercised against a real Redis.

The audit flagged that our rate-limit behaviour wasn't tested at the
endpoint layer. This file runs the actual ``_check_*_rate_limit``
helpers against a live Redis instance and verifies:

  * The 61st request in a minute returns 429 with a ``Retry-After`` header.
  * Per-tenant and per-user buckets are independent.
  * Redis outage is tolerated by falling back to the in-memory counter.
  * Upload traffic uses its own bucket and doesn't compete with the default.

Runs under the ``real_redis`` marker against an explicitly configured
disposable Redis database. It never guesses a developer Redis instance.
"""

from __future__ import annotations

import os

import pytest
import pytest_asyncio
import redis.asyncio as aioredis
from fastapi import HTTPException

pytestmark = pytest.mark.real_redis


def _test_redis_url() -> str:
    url = os.environ.get("CYRENZA_TEST_REDIS_URL", "").strip()
    if not url:
        pytest.skip(
            "real_redis tests require an explicit disposable CYRENZA_TEST_REDIS_URL"
        )
    return url


@pytest_asyncio.fixture
async def real_redis_client():
    """Real aioredis client. Flushes the test DB before and after each test."""
    url = _test_redis_url()
    client = aioredis.from_url(url, decode_responses=True)
    try:
        await client.ping()
    except Exception:
        pytest.skip(f"Redis unreachable at {url}")

    # Swap the module-level _redis so the middleware helpers use this client.
    import cyrenza.db as _db
    previous = _db._redis
    _db._redis = client

    await client.flushdb()
    try:
        yield client
    finally:
        await client.flushdb()
        _db._redis = previous
        await client.aclose()


@pytest.mark.asyncio
async def test_tenant_rate_limit_passes_up_to_cap(real_redis_client):
    """60 requests within one window must all succeed."""
    from cyrenza.auth.middleware import _check_tenant_rate_limit

    for _ in range(60):
        await _check_tenant_rate_limit("tenant-rl-1")
    # If this raised, pytest would catch it — explicit assert for clarity.
    assert True


@pytest.mark.asyncio
async def test_tenant_rate_limit_raises_429_with_retry_after(real_redis_client):
    """61st request within the same window must return HTTP 429 with
    a ``Retry-After`` header."""
    from cyrenza.auth.middleware import _check_tenant_rate_limit

    for _ in range(60):
        await _check_tenant_rate_limit("tenant-rl-2")

    with pytest.raises(HTTPException) as exc:
        await _check_tenant_rate_limit("tenant-rl-2")
    assert exc.value.status_code == 429
    assert "Retry-After" in exc.value.headers
    # Retry-After should be a positive integer (seconds).
    assert int(exc.value.headers["Retry-After"]) > 0


@pytest.mark.asyncio
async def test_per_user_rate_limit_is_independent_of_tenant(real_redis_client):
    """Per-user has a tighter cap (20/min). Hitting it must not affect
    the tenant-level bucket, and vice-versa."""
    from cyrenza.auth.middleware import (
        _check_tenant_rate_limit,
        _check_user_rate_limit,
    )

    # Drive the user bucket to its cap first (20 req).
    for _ in range(20):
        await _check_user_rate_limit("user-rl-a", "tenant-rl-3")

    with pytest.raises(HTTPException) as exc:
        await _check_user_rate_limit("user-rl-a", "tenant-rl-3")
    assert exc.value.status_code == 429

    # Tenant bucket should still have plenty of room (20 < 60).
    await _check_tenant_rate_limit("tenant-rl-3")


@pytest.mark.asyncio
async def test_upload_bucket_does_not_compete_with_default(real_redis_client):
    """Upload traffic uses its own bucket (default 120/min user, 360/min
    tenant) so a noisy chat workload can't starve uploads."""
    from cyrenza.auth.middleware import (
        _check_tenant_rate_limit,
        _check_upload_rate_limit,
    )

    # Exhaust the default tenant bucket (60/min).
    for _ in range(60):
        await _check_tenant_rate_limit("tenant-rl-4")
    with pytest.raises(HTTPException):
        await _check_tenant_rate_limit("tenant-rl-4")

    # Upload traffic for the same tenant is still allowed.
    for _ in range(10):
        await _check_upload_rate_limit("user-rl-u", "tenant-rl-4")


@pytest.mark.asyncio
async def test_redis_outage_falls_back_to_inmem(real_redis_client):
    """When Redis raises, the middleware must still admit traffic via
    the in-memory fallback (up to the same configured cap)."""
    import cyrenza.db as _db
    from cyrenza.auth.middleware import _check_tenant_rate_limit

    # Simulate Redis outage by pointing _redis at a closed client.
    closed = aioredis.from_url("redis://127.0.0.1:1/0")
    await closed.aclose()
    previous = _db._redis
    _db._redis = closed
    try:
        # Should succeed via the inmem fallback, not raise on first call.
        await _check_tenant_rate_limit("tenant-rl-outage")
    finally:
        _db._redis = previous
