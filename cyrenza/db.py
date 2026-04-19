"""
Postgres + Redis connections. Async, pooled, one place.
Includes tenant context propagation for PostgreSQL Row-Level Security.
"""

from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import AsyncGenerator

import structlog
import redis.asyncio as aioredis
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from cyrenza.config import get_settings

logger = structlog.get_logger(__name__)


class Base(DeclarativeBase):
    pass


_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None
_redis: aioredis.Redis | None = None

# ---------------------------------------------------------------------------
# Tenant context for Row-Level Security
# ---------------------------------------------------------------------------

_current_tenant_id: ContextVar[str | None] = ContextVar("current_tenant_id", default=None)


def set_current_tenant(tenant_id: str) -> None:
    """Set the current tenant for RLS enforcement. Called from auth middleware."""
    _current_tenant_id.set(tenant_id)


def get_current_tenant() -> str | None:
    """Get the current tenant_id from request context."""
    return _current_tenant_id.get()


def clear_current_tenant() -> None:
    """Clear tenant context. Called at end of request if needed."""
    _current_tenant_id.set(None)


def _register_rls_hooks(engine: AsyncEngine) -> None:
    """
    Register SQLAlchemy event hooks that propagate tenant_id to PostgreSQL sessions.
    SET LOCAL scopes to the current transaction — safe for connection pooling.
    No-op for SQLite (tests).
    """
    is_postgres = "postgresql" in str(engine.url)
    if not is_postgres:
        return

    @event.listens_for(engine.sync_engine, "checkout")
    def _set_tenant_on_checkout(dbapi_conn, connection_record, connection_proxy):
        """Set tenant_id when a connection is checked out from the pool.

        Uses ``set_config(name, value, is_local=true)`` rather than ``SET LOCAL``
        because the latter does not accept parameter binding for the value;
        ``set_config`` does, so the tenant_id never enters the SQL string.
        """
        tenant_id = _current_tenant_id.get(None)
        if tenant_id:
            cursor = dbapi_conn.cursor()
            cursor.execute(
                "SELECT set_config('app.current_tenant_id', %s, true)",
                (tenant_id,),
            )
            cursor.close()

    logger.info("rls_hooks_registered")


async def init_db() -> None:
    """Create engine and session factory. Called once at startup."""
    global _engine, _session_factory
    settings = get_settings()

    # SQLite doesn't support pool_size/max_overflow — use different config
    if "sqlite" in settings.database_url:
        _engine = create_async_engine(
            settings.database_url,
            echo=settings.debug,
        )
    else:
        _engine = create_async_engine(
            settings.database_url,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_timeout=settings.db_pool_timeout,
            echo=settings.debug,
        )
    _session_factory = async_sessionmaker(_engine, expire_on_commit=False)

    # Register RLS hooks (no-op for SQLite)
    _register_rls_hooks(_engine)


async def close_db() -> None:
    global _engine, _session_factory
    if _engine:
        await _engine.dispose()
        _engine = None
        _session_factory = None


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """Dependency: yields an async DB session."""
    assert _session_factory is not None, "Database not initialized. Call init_db() first."
    async with _session_factory() as session:
        yield session


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return the configured async sessionmaker.

    Used by helpers that need to open a one-off session outside of a
    request scope (e.g. the rate-limit middleware looking up
    per-tenant overrides). Raises if ``init_db`` hasn't run.
    """
    assert _session_factory is not None, "Database not initialized. Call init_db() first."
    return _session_factory


async def init_redis() -> aioredis.Redis:
    global _redis
    settings = get_settings()
    _redis = aioredis.from_url(settings.redis_url, decode_responses=True)
    # Test connection — log warning if Redis unavailable (rate limiting + refresh tokens will be disabled)
    try:
        await _redis.ping()
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception:
        import logging
        logging.getLogger(__name__).warning("Redis not available — rate limiting and refresh tokens will be disabled")
    return _redis


async def close_redis() -> None:
    global _redis
    if _redis:
        await _redis.aclose()
        _redis = None


def get_redis() -> aioredis.Redis:
    assert _redis is not None, "Redis not initialized. Call init_redis() first."
    return _redis


@asynccontextmanager
async def lifespan_db():
    """Context manager for DB + Redis lifecycle."""
    await init_db()
    await init_redis()
    try:
        yield
    finally:
        await close_redis()
        await close_db()
