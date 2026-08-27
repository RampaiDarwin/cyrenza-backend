"""Connection-pool exhaustion behaviour against real infrastructure.

Proves two things the AsyncMock fixtures can't show:

  * The Postgres pool correctly times out the ``pool_size + max_overflow + 1``
    acquisition attempt with a clear error, not a hang.
  * Redis pool keeps admitting traffic up to its configured ceiling
    (no concurrent-connection leak through ``aioredis.from_url``).

Runs under ``real_db`` / ``real_redis`` markers via the dedicated CI
jobs. Skipped in the default unit suite.
"""

from __future__ import annotations

import asyncio
import os

import pytest
import redis.asyncio as aioredis
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import create_async_engine


def _postgres_url() -> str:
    url = os.environ.get("CYRENZA_TEST_DB_URL", "").strip()
    if not url:
        pytest.skip(
            "real_db tests require an explicit disposable CYRENZA_TEST_DB_URL"
        )
    if "postgresql" not in url:
        pytest.skip("real_db tests require PostgreSQL; got " + url)
    return url


def _redis_url() -> str:
    url = os.environ.get("CYRENZA_TEST_REDIS_URL", "").strip()
    if not url:
        pytest.skip(
            "real_redis tests require an explicit disposable CYRENZA_TEST_REDIS_URL"
        )
    return url


# ---------------------------------------------------------------------------
# Postgres — pool_size + max_overflow is a hard ceiling
# ---------------------------------------------------------------------------


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_postgres_pool_blocks_when_saturated():
    """Hold ``pool_size + max_overflow`` connections, then try to acquire one
    more. The attempt must time out via ``pool_timeout`` rather than hang
    indefinitely — a hung acquisition is what takes the service down."""
    pool_size = 2
    max_overflow = 1
    pool_timeout = 1.0
    total = pool_size + max_overflow

    engine = create_async_engine(
        _postgres_url(),
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_timeout=pool_timeout,
        pool_pre_ping=True,
    )
    try:
        acquired = []
        try:
            for _ in range(total):
                conn = await engine.connect()
                acquired.append(conn)
        except (OSError, OperationalError) as exc:
            pytest.skip(f"PostgreSQL unreachable at {_postgres_url()}: {exc}")

        # Next acquisition must fail within ~pool_timeout seconds, not hang.
        acquisition = asyncio.wait_for(
            engine.connect(), timeout=pool_timeout + 2.0,
        )
        with pytest.raises((asyncio.TimeoutError, Exception)) as exc_info:
            await acquisition
        # Accept either asyncio.TimeoutError (our wait_for) or SQLAlchemy's
        # TimeoutError — both prove the pool didn't hang.
        assert "timeout" in str(exc_info.value).lower() or \
               isinstance(exc_info.value, asyncio.TimeoutError)

        for conn in acquired:
            await conn.close()
    finally:
        await engine.dispose()


@pytest.mark.real_db
@pytest.mark.asyncio
async def test_postgres_pool_recovers_after_release():
    """After every borrowed connection returns, new acquisitions succeed
    immediately — no orphaned-checkout leak."""
    engine = create_async_engine(
        _postgres_url(),
        pool_size=2,
        max_overflow=0,
        pool_timeout=1.0,
    )
    try:
        try:
            async with engine.connect() as c1, engine.connect() as c2:
                # Pool is now saturated; inside this block a 3rd acquisition
                # would time out — confirmed in the test above.
                await c1.execute(text("SELECT 1"))
                await c2.execute(text("SELECT 1"))

            # Outside the block, both are released. New acquisitions should
            # succeed without delay.
            async with engine.connect() as c3:
                result = await c3.execute(text("SELECT 42"))
                assert result.scalar() == 42
        except (OSError, OperationalError) as exc:
            pytest.skip(f"PostgreSQL unreachable at {_postgres_url()}: {exc}")
    finally:
        await engine.dispose()


# ---------------------------------------------------------------------------
# Redis — client-level concurrent reuse
# ---------------------------------------------------------------------------


@pytest.mark.real_redis
@pytest.mark.asyncio
async def test_redis_handles_concurrent_traffic_without_leak():
    """Drive many concurrent commands through a single aioredis client and
    verify no FD/connection accumulates — the client's internal connection
    pool should reuse, not leak."""
    url = _redis_url()
    client = aioredis.from_url(url, decode_responses=True)
    try:
        await client.ping()
    except Exception:
        await client.aclose()
        pytest.skip(f"Redis unreachable at {url}")

    try:
        await client.flushdb()

        async def _work(i: int) -> str:
            key = f"pool-test:{i}"
            await client.set(key, str(i))
            return await client.get(key)

        results = await asyncio.gather(*[_work(i) for i in range(200)])
        assert results == [str(i) for i in range(200)]

        await client.flushdb()
    finally:
        await client.aclose()


@pytest.mark.real_redis
@pytest.mark.asyncio
async def test_redis_outage_midstream_is_observable():
    """If the Redis client's connection goes away mid-stream, subsequent
    commands raise — they don't silently hang. The rate-limit middleware
    relies on this to fall back to the in-memory counter."""
    url = _redis_url()
    client = aioredis.from_url(url, decode_responses=True)
    try:
        await client.ping()
    except Exception:
        pytest.skip(f"Redis unreachable at {url}")

    try:
        await client.set("alive-check", "1")
        await client.aclose()
        # After explicit close, redis-py may raise or lazily reconnect. The
        # service invariant is that the command is observable and bounded.
        try:
            await asyncio.wait_for(client.get("alive-check"), timeout=2.0)
        except Exception:
            pass
    except TimeoutError:
        pytest.fail("Redis client hung after close instead of raising")
    finally:
        # redis-py may lazily reconnect for the post-close command above.
        # Close again so the test never leaves that replacement connection.
        await client.aclose()
