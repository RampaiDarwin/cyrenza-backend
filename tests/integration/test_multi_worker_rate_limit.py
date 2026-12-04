"""Multi-worker rate-limit shared-state proof.

Rate limiting is only a production safety net when the cap applies
*globally* across uvicorn workers — not per-process. The audit called
out that we had single-worker rate-limit coverage but no evidence the
Redis-backed counter actually enforces a shared ceiling.

This test spawns four real OS worker processes (mirroring uvicorn's
``--workers 4`` topology), each driving the same rate-limit helper
against a shared Redis. With a 60/min cap, four workers firing 60
requests each (240 total) must produce exactly 60 admissions and 180
rate-limit rejections across the fleet. Any worker observing >15
admissions alone would prove a per-process counter bug.

Runs under ``real_redis`` against an explicitly configured disposable Redis
database. It never guesses a developer Redis instance.
"""

from __future__ import annotations

import asyncio
import multiprocessing as mp
import os

import pytest
import pytest_asyncio
import redis.asyncio as aioredis

pytestmark = pytest.mark.real_redis


def _redis_url() -> str:
    url = os.environ.get("CYRENZA_TEST_REDIS_URL", "").strip()
    if not url:
        pytest.skip(
            "real_redis tests require an explicit disposable CYRENZA_TEST_REDIS_URL"
        )
    return url


def _worker_fire(tenant_id: str, n: int, redis_url: str) -> tuple[int, int]:
    """Runs in a spawned child process. Returns (admitted, rejected)."""

    async def _main() -> tuple[int, int]:
        # Fresh event loop, fresh Redis client, fresh module import —
        # mirroring a uvicorn worker's isolated process state.
        from fastapi import HTTPException

        import cyrenza.db as _db

        client = aioredis.from_url(redis_url, decode_responses=True)
        _db._redis = client
        try:
            from cyrenza.auth.middleware import _check_tenant_rate_limit

            admitted = 0
            rejected = 0
            for _ in range(n):
                try:
                    await _check_tenant_rate_limit(tenant_id)
                    admitted += 1
                except HTTPException as e:
                    if e.status_code == 429:
                        rejected += 1
                    else:
                        raise
            return admitted, rejected
        finally:
            await client.aclose()

    return asyncio.run(_main())


@pytest_asyncio.fixture
async def flushed_redis():
    """Ping + flush + close. Each test gets a clean DB."""
    url = _redis_url()
    client = aioredis.from_url(url, decode_responses=True)
    try:
        await client.ping()
    except Exception:
        pytest.skip(f"Redis unreachable at {url}")

    await client.flushdb()
    yield url
    await client.flushdb()
    await client.aclose()


@pytest.mark.asyncio
async def test_four_workers_enforce_global_60_per_minute_cap(flushed_redis):
    """Four workers × 60 requests each = 240 total; the 60/min tenant
    cap is shared across workers. Expected distribution: exactly 60
    admitted, 180 rejected."""
    url = flushed_redis
    tenant_id = "mw-rl-cap"
    workers = 4
    per_worker = 60  # total = 240
    cap = 60

    ctx = mp.get_context("spawn")
    with ctx.Pool(processes=workers) as pool:
        results: list[tuple[int, int]] = pool.starmap(
            _worker_fire,
            [(tenant_id, per_worker, url)] * workers,
        )

    admitted_total = sum(a for a, _ in results)
    rejected_total = sum(r for _, r in results)

    # Total accounting: every request must be either admitted or rejected.
    assert admitted_total + rejected_total == workers * per_worker

    # Shared-cap proof: the sum across workers must equal the global cap,
    # not workers * cap. A per-process counter would show up as 4 * cap = 240.
    assert admitted_total == cap, (
        f"Expected exactly {cap} admissions across {workers} workers "
        f"(global Redis-backed cap); got {admitted_total}. "
        f"Per-worker: {results}"
    )
    assert rejected_total == (workers * per_worker) - cap


@pytest.mark.asyncio
async def test_workers_do_not_starve_each_other_on_shared_cap(flushed_redis):
    """With a 60/min cap and 4 workers firing concurrently at a shared
    tenant, no single worker should see zero admissions — the admissions
    must be distributed (even if not perfectly evenly) because all four
    racing for the same Redis counter will each land some successful
    increments before the cap is reached."""
    url = flushed_redis
    tenant_id = "mw-rl-distribution"
    workers = 4
    per_worker = 30  # 4 * 30 = 120 total, cap still 60.

    ctx = mp.get_context("spawn")
    with ctx.Pool(processes=workers) as pool:
        results: list[tuple[int, int]] = pool.starmap(
            _worker_fire,
            [(tenant_id, per_worker, url)] * workers,
        )

    admitted_per_worker = [a for a, _ in results]
    total_admitted = sum(admitted_per_worker)

    # Global cap still enforced.
    assert total_admitted == 60, (
        f"Shared-cap violation: {total_admitted} admitted across workers; "
        f"per-worker: {admitted_per_worker}"
    )

    # At least 2 workers should have landed at least 1 admission each —
    # a single-worker monopolising the counter would indicate the Redis
    # INCR pipeline is not actually interleaving across processes.
    workers_with_admissions = sum(1 for a in admitted_per_worker if a > 0)
    assert workers_with_admissions >= 2, (
        f"Expected at least 2 of 4 workers to admit; "
        f"got {workers_with_admissions}. Per-worker admissions: {admitted_per_worker}"
    )


@pytest.mark.asyncio
async def test_per_worker_per_tenant_buckets_are_isolated(flushed_redis):
    """Different tenants must each get their own 60/min bucket across
    the worker fleet — one noisy tenant cannot starve others."""
    url = flushed_redis
    workers = 4

    ctx = mp.get_context("spawn")
    with ctx.Pool(processes=workers) as pool:
        # Fire 30 requests from each worker against TWO different
        # tenants — the bucket for each must be independent.
        tenant_a = [("mw-rl-tenant-a", 30, url)] * workers
        tenant_b = [("mw-rl-tenant-b", 30, url)] * workers
        results_a = pool.starmap(_worker_fire, tenant_a)
        results_b = pool.starmap(_worker_fire, tenant_b)

    admitted_a = sum(a for a, _ in results_a)
    admitted_b = sum(a for a, _ in results_b)

    # Each tenant's bucket should have admitted up to its 60/min cap
    # independently of the other — no cross-tenant contamination.
    assert admitted_a == 60, f"tenant-a admitted {admitted_a}, expected 60"
    assert admitted_b == 60, f"tenant-b admitted {admitted_b}, expected 60"
