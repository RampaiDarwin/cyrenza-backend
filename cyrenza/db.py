"""
Postgres + Redis connections. Async, pooled, one place.
Includes tenant context propagation for PostgreSQL Row-Level Security.
"""

from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from contextvars import ContextVar

import redis.asyncio as aioredis
import structlog
from sqlalchemy import event, select, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Session

from cyrenza.config import get_settings

logger = structlog.get_logger(__name__)


class Base(DeclarativeBase):
    pass


_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None
_identity_engine: AsyncEngine | None = None
_identity_session_factory: async_sessionmaker[AsyncSession] | None = None
_worker_engine: AsyncEngine | None = None
_worker_session_factory: async_sessionmaker[AsyncSession] | None = None
_platform_engine: AsyncEngine | None = None
_platform_session_factory: async_sessionmaker[AsyncSession] | None = None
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


async def bind_tenant_to_session(
    session: AsyncSession,
    tenant_id: str,
) -> None:
    """Bind RLS context to both this task and an already-open transaction.

    The engine ``begin`` hook is sufficient when authentication resolves the
    tenant before the first SQL statement. Identity-discovery flows are
    different: they must read an invitation or user before the tenant is
    known, so their transaction is already open when the boundary is chosen.
    Updating only the ContextVar cannot retroactively fire the begin hook.
    """

    pinned = session.info.get("worker_tenant_id")
    if pinned is not None and pinned != tenant_id:
        raise ValueError("A worker session cannot change tenant")
    set_current_tenant(tenant_id)
    if session.get_bind().dialect.name == "postgresql":
        await session.execute(
            text("SELECT set_config('app.current_tenant_id', :tenant_id, true)"),
            {"tenant_id": tenant_id},
        )


class _TenantWorkerSyncSession(Session):
    """A worker unit of work has one tenant for its whole session lifetime."""

    def __init__(self, *args, **kwargs):
        tenant_id = get_current_tenant()
        if not tenant_id:
            raise ValueError("Worker execution requires a tenant before opening a session")
        super().__init__(*args, **kwargs)
        self.info["worker_tenant_id"] = tenant_id


class TenantWorkerSession(AsyncSession):
    sync_session_class = _TenantWorkerSyncSession


@event.listens_for(_TenantWorkerSyncSession, "after_begin")
def _pin_worker_transaction(session, transaction, connection):
    if connection.dialect.name == "postgresql":
        connection.execute(
            text("SELECT set_config('app.current_tenant_id', :tenant, true)"),
            {"tenant": session.info["worker_tenant_id"]},
        )


async def run_tenant_maintenance(operation: Callable[[], Awaitable[object]]) -> None:
    """Discover only firm IDs, then run existing maintenance within each firm.

    Discovery uses the existing identity connection, never the production
    worker's data privileges. Pages release that read connection before work.
    Spawned tasks inherit the firm context; the caller's context is restored.
    """
    from cyrenza.models import TenantRow

    cursor = ""
    failures = 0
    while True:
        async with get_identity_session_factory()() as discovery:
            tenant_ids = list((await discovery.scalars(
                select(TenantRow.id).where(TenantRow.id > cursor).order_by(TenantRow.id).limit(100)
            )).all())
        if not tenant_ids:
            break
        for tenant_id in tenant_ids:
            token = _current_tenant_id.set(tenant_id)
            try:
                await _run_exclusive_maintenance(operation, tenant_id)
            # rationale: one failing firm must not starve other firms; surface
            # aggregate failure after restoring each isolated tenant context.
            except Exception as exc:
                failures += 1
                logger.error("tenant_maintenance_failed", tenant_id=tenant_id, error_type=type(exc).__name__)
            finally:
                _current_tenant_id.reset(token)
        cursor = tenant_ids[-1]
    if failures:
        raise RuntimeError(f"Tenant maintenance failed for {failures} firm(s)")


async def _run_exclusive_maintenance(operation: Callable[[], Awaitable[object]], tenant_id: str) -> None:
    """One active callback per firm across processes, using the existing DB.

    The coordination transaction owns only an advisory lock, no data rows.
    Its connection is released on failure/cancellation/process death. Durable
    work spawned by the callback still owns its existing per-job leases.
    """
    import hashlib

    async with get_worker_session_factory()() as coordination:
        if coordination.get_bind().dialect.name=="postgresql":
            identity=f"maintenance:{tenant_id}:{operation.__module__}.{operation.__qualname__}"
            key=int.from_bytes(hashlib.sha256(identity.encode()).digest()[:8],"big",signed=True)
            if not await coordination.scalar(text("SELECT pg_try_advisory_xact_lock(:key)"),{"key":key}):
                return
        await operation()


def _register_rls_hooks(engine: AsyncEngine) -> None:
    """
    Register SQLAlchemy event hooks that propagate tenant_id to PostgreSQL sessions.

    Listens on the per-transaction ``begin`` event (not ``checkout``) so that
    ``set_config(..., is_local=true)`` lands inside the transaction the
    application query will actually run in. The earlier ``checkout`` variant
    set the GUC inside an implicit autocommit micro-transaction that ended
    immediately after the call — by the time the real transaction began, the
    setting was already gone, so RLS policies (``current_setting('app.current_tenant_id', true)``)
    saw NULL and silently let every row through.

    Uses ``set_config(name, value, is_local=true)`` rather than ``SET LOCAL``
    because the latter does not accept parameter binding for the value;
    ``set_config`` does via SQLAlchemy ``text()`` bindparams, so the tenant_id
    is never interpolated into the SQL string.

    No-op for SQLite (tests).
    """
    if "postgresql" not in str(engine.url):
        return

    @event.listens_for(engine.sync_engine, "begin")
    def _set_tenant_on_begin(conn):
        """Bind ``app.current_tenant_id`` for the duration of this transaction.

        Fires after ``BEGIN`` on the real connection so the GUC outlives
        the call and is visible to RLS predicates on subsequent statements
        in this transaction.
        """
        tenant_id = _current_tenant_id.get(None)
        if tenant_id:
            conn.execute(
                text("SELECT set_config('app.current_tenant_id', :tid, true)"),
                {"tid": tenant_id},
            )

    logger.info("rls_hooks_registered")


async def init_db() -> None:
    """Create engine and session factory. Called once at startup."""
    global _engine, _session_factory
    global _identity_engine, _identity_session_factory
    global _worker_engine, _worker_session_factory
    global _platform_engine, _platform_session_factory
    settings = get_settings()

    def _build_engine(url: str) -> AsyncEngine:
        if "sqlite" in url:
            return create_async_engine(url, echo=settings.debug)
        return create_async_engine(
            url,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_timeout=settings.db_pool_timeout,
            # remediation Phase 1.3: managed Postgres (Cloud SQL) drops idle
            # connections; without pre-ping SQLAlchemy hands out a dead conn and
            # the request — including the persist commit — fails (a contributor
            # to "information gets lost / wiped"). pre_ping validates on
            # checkout; recycle caps connection age below the server idle
            # timeout so we never reuse a server-closed socket.
            pool_pre_ping=True,
            pool_recycle=1800,
            echo=settings.debug,
        )

    _engine = _build_engine(settings.database_url)
    _session_factory = async_sessionmaker(_engine, expire_on_commit=False)
    _register_rls_hooks(_engine)

    role_urls = {
        "identity": settings.identity_database_url or settings.database_url,
        "worker": settings.worker_database_url or settings.database_url,
        "platform": settings.platform_database_url or settings.database_url,
    }
    _identity_engine = _build_engine(role_urls["identity"])
    _worker_engine = _build_engine(role_urls["worker"])
    _platform_engine = _build_engine(role_urls["platform"])
    for role_engine in (_identity_engine, _worker_engine, _platform_engine):
        _register_rls_hooks(role_engine)
    _identity_session_factory = async_sessionmaker(
        _identity_engine, expire_on_commit=False,
    )
    _worker_session_factory = async_sessionmaker(
        _worker_engine, class_=TenantWorkerSession, expire_on_commit=False,
    )
    _platform_session_factory = async_sessionmaker(
        _platform_engine, expire_on_commit=False,
    )


async def close_db() -> None:
    global _engine, _session_factory
    global _identity_engine, _identity_session_factory
    global _worker_engine, _worker_session_factory
    global _platform_engine, _platform_session_factory
    engines = (_engine, _identity_engine, _worker_engine, _platform_engine)
    for engine in engines:
        if engine is not None:
            await engine.dispose()
    _engine = _identity_engine = _worker_engine = _platform_engine = None
    _session_factory = None
    _identity_session_factory = None
    _worker_session_factory = None
    _platform_session_factory = None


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


def get_identity_session_factory() -> async_sessionmaker[AsyncSession]:
    assert _identity_session_factory is not None, "Database not initialized"
    return _identity_session_factory


def get_worker_session_factory() -> async_sessionmaker[AsyncSession]:
    assert _worker_session_factory is not None, "Database not initialized"
    return _worker_session_factory


def get_platform_session_factory() -> async_sessionmaker[AsyncSession]:
    assert _platform_session_factory is not None, "Database not initialized"
    return _platform_session_factory


async def get_identity_session() -> AsyncGenerator[AsyncSession, None]:
    async with get_identity_session_factory()() as session:
        yield session


async def get_worker_session() -> AsyncGenerator[AsyncSession, None]:
    async with get_worker_session_factory()() as session:
        yield session


async def get_platform_session() -> AsyncGenerator[AsyncSession, None]:
    async with get_platform_session_factory()() as session:
        yield session


async def init_redis() -> aioredis.Redis:
    global _redis
    settings = get_settings()
    _redis = aioredis.from_url(settings.redis_url, decode_responses=True)
    # Test connection — log warning if Redis unavailable (rate limiting + refresh tokens will be disabled)
    try:
        await _redis.execute_command("PING")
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
