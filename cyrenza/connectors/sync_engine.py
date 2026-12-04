"""Recover durable connected-source imports and execute due synchronization."""

from __future__ import annotations

import asyncio
import hashlib
import time
import uuid
from collections.abc import AsyncIterator, Awaitable
from contextlib import asynccontextmanager
from copy import deepcopy
from datetime import UTC, datetime
from typing import cast

import structlog

from cyrenza.config import get_settings
from cyrenza.db import run_tenant_maintenance
from cyrenza.observability.runtime_readiness import (
    mark_runtime_failed,
    mark_runtime_ready,
)

logger = structlog.get_logger(__name__)

class ConnectorLockUnavailableError(RuntimeError):
    """Connector execution cannot establish or retain exclusive ownership."""


@asynccontextmanager
async def _connector_sync_session(connector_id: str) -> AsyncIterator:
    """Keep every import commit on the database connection owning its lock.

    Redis coordinates dispatch. PostgreSQL fences the writes, including the
    commits made by the existing file-ingestion helper. A lost connection may
    not reconnect and carry on under a successor's ownership. No new queue or
    ownership record is needed; disconnect releases the database lock.
    """
    from sqlalchemy import event, text

    from cyrenza.db import get_worker_session_factory

    factory = get_worker_session_factory()
    engine = factory.kw["bind"]
    if engine.dialect.name != "postgresql":
        if get_settings().environment != "test":
            raise ConnectorLockUnavailableError("Connector writes require PostgreSQL ownership")
        async with factory() as session:
            yield session
        return
    key = int.from_bytes(hashlib.sha256(f"connector-write:{connector_id}".encode()).digest()[:8],
                         "big", signed=True)
    identity_sql = text(
        "SELECT pid, backend_start FROM pg_stat_activity WHERE pid = pg_backend_pid()"
    )
    async with engine.connect() as connection:
        acquired = False
        try:
            acquired = bool(await connection.scalar(
                text("SELECT pg_try_advisory_lock(:key)"), {"key": key}))
            if not acquired:
                raise ConnectorLockUnavailableError("Connected-source writes already have an owner")
            identity = (await connection.execute(identity_sql)).one()
            await connection.commit()
            async with factory(bind=connection) as session:
                def require_owner(sync_session, transaction, active_connection):
                    current = active_connection.execute(identity_sql).one()
                    if current != identity:
                        raise ConnectorLockUnavailableError("Connected-source database ownership was lost")

                event.listen(session.sync_session, "after_begin", require_owner)
                try:
                    yield session
                finally:
                    event.remove(session.sync_session, "after_begin", require_owner)
        finally:
            if acquired:
                try:
                    await connection.rollback()
                    if connection.invalidated or (await connection.execute(identity_sql)).one() != identity:
                        await connection.invalidate()
                    else:
                        await connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": key})
                        await connection.commit()
                # rationale: a connection whose lock could not be released must
                # never return to the pool as a usable connection.
                except Exception:
                    await connection.invalidate()


async def sync_engine_loop(interval: int = 300) -> None:
    """Check for due connector syncs every `interval` seconds.

    Started in app.py lifespan alongside the scheduler.
    """
    logger.info("sync_engine_started", interval=interval)

    try:
        await run_tenant_maintenance(recover_interrupted_connector_syncs)
        mark_runtime_ready("connector_sync_engine")
    # rationale: any connector recovery failure must mark the engine unready and propagate through its supervised task boundary
    except Exception as exc:
        mark_runtime_failed("connector_sync_engine", exc)
        raise

    while True:
        try:
            await asyncio.sleep(interval)
            await run_tenant_maintenance(_check_and_sync)
            mark_runtime_ready("connector_sync_engine")
        except asyncio.CancelledError:
            logger.info("sync_engine_stopped")
            break
        # rationale: connector sync is best-effort; individual failures recorded in ConnectorSyncLogRow
        except Exception as e:
            mark_runtime_failed("connector_sync_engine", e)
            logger.error("sync_engine_error", error=str(e)[:300])


async def _check_and_sync() -> None:
    """Find due connector syncs and execute them."""
    from sqlalchemy import and_, select

    from cyrenza.db import _worker_session_factory
    from cyrenza.models import ConnectorConfigRow

    if not _worker_session_factory:
        return

    # Lease loss or a failed dispatch must not require another process restart.
    await recover_interrupted_connector_syncs()
    now = datetime.now(UTC)

    async with _worker_session_factory() as session:
        stmt = select(ConnectorConfigRow).where(and_(
            ConnectorConfigRow.is_active == True,  # noqa: E712
            ConnectorConfigRow.sync_schedule.isnot(None),
            ConnectorConfigRow.next_sync_at <= now,
        ))
        result = await session.execute(stmt)
        due_connectors = result.scalars().all()

    if not due_connectors:
        return

    logger.info("sync_engine_due_connectors", count=len(due_connectors))

    from cyrenza.observability.task_manager import spawn as _spawn_task

    for config_row in due_connectors:
        token = await _acquire_sync_lock(config_row.id)
        if not token:
            continue
        try:
            async with _worker_session_factory() as session:
                current = await session.get(ConnectorConfigRow, config_row.id)
                if current is None or not current.is_active:
                    await _release_sync_lock(config_row.id, token)
                    continue
                sync_log_id = await enqueue_connector_sync(
                    session, config_row=current, trigger="scheduled",
                )
            _spawn_task(
                f"connector_sync:{config_row.id}",
                _execute_connector_sync(
                    config_row.id, sync_log_id=sync_log_id, lock_token=token,
                ),
            )
        # rationale: connector sync is best-effort; individual failures recorded in ConnectorSyncLogRow
        except Exception as e:
            logger.error(
                "sync_engine_task_spawn_failed",
                connector_id=config_row.id,
                error=str(e)[:200],
            )
            await _release_sync_lock(config_row.id, token)


async def enqueue_connector_sync(
    session,
    *,
    config_row,
    trigger: str,
    resource_ids: list[str] | None = None,
):
    """Persist a connector operation before any background task is spawned."""
    if (config_row.config or {}).get("assistant_service_mailbox") is True:
        raise ValueError("The company mailbox must not be imported as workforce evidence")
    from cyrenza.models import ConnectorSyncLogRow

    sync_log = ConnectorSyncLogRow(
        connector_id=config_row.id,
        tenant_id=config_row.tenant_id,
        status="queued",
        started_at=datetime.now(UTC),
        files_synced=0,
        files_failed=0,
        total_bytes=0,
        metadata_={
            "trigger": trigger,
            "resource_ids": list(resource_ids or []),
        },
    )
    session.add(sync_log)
    await session.flush()
    sync_log_id = sync_log.id
    await session.commit()
    return sync_log_id


async def _execute_connector_sync(
    connector_id: str, *, sync_log_id: str, lock_token: str,
    renew_interval: float = 200,
) -> None:
    """Supervise the existing durable sync while its owner token is renewed.

    Loss of ownership stops this attempt. Its durable processing row remains
    recoverable; cancellation is never reported as a completed import.
    """
    from cyrenza.observability.task_manager import spawn

    if not await _renew_sync_lock(connector_id, lock_token):
        await _release_sync_lock(connector_id, lock_token)
        raise ConnectorLockUnavailableError("Connected-source ownership expired before execution")

    async def renew() -> None:
        while True:
            await asyncio.sleep(renew_interval)
            if not await _renew_sync_lock(connector_id, lock_token):
                raise ConnectorLockUnavailableError("Connected-source ownership was lost")

    worker = spawn(f"connector_work:{connector_id}", _run_connector_sync(connector_id, sync_log_id=sync_log_id))
    heartbeat = spawn(f"connector_lease:{connector_id}", renew())
    try:
        await asyncio.wait({worker, heartbeat}, return_when=asyncio.FIRST_COMPLETED)
        if heartbeat.done():
            # The task supervisor logs exceptions rather than propagating
            # them. This infinite heartbeat can finish only on loss/failure.
            raise ConnectorLockUnavailableError("Connected-source ownership could not be retained")
        await worker
    finally:
        for task in (worker, heartbeat):
            if not task.done():
                task.cancel()
        await asyncio.gather(worker, heartbeat, return_exceptions=True)
        await _release_sync_lock(connector_id, lock_token)


async def _run_connector_sync(
    connector_id: str,
    *,
    sync_log_id: str,
) -> None:
    """Execute a single connector sync. Runs as a background task."""
    from cyrenza.connectors.crypto import decrypt_credentials
    from cyrenza.connectors.registry import get_connector_registry
    from cyrenza.db import _worker_session_factory, get_redis, set_current_tenant
    from cyrenza.models import ConnectorConfigRow, ConnectorSyncLogRow

    settings = get_settings()
    started_at = datetime.now(UTC)
    start_mono = time.monotonic()

    if not _worker_session_factory:
        return

    async with _connector_sync_session(connector_id) as session:
        # Do not repeat terminal work or mutate another operation's receipt.
        sync_log = await session.get(ConnectorSyncLogRow, sync_log_id)
        if sync_log is None or sync_log.connector_id != connector_id:
            raise ConnectorLockUnavailableError("Connected-source operation is unavailable")
        if sync_log.status not in {"queued", "processing"}:
            return
        try:
            config_row = await session.get(ConnectorConfigRow, connector_id)
            if not config_row or not config_row.is_active:
                sync_log.status = "cancelled"
                sync_log.completed_at = datetime.now(UTC)
                await session.commit()
                return
            sync_log.status = "processing"
            sync_log.started_at = started_at
            await session.commit()

            # Set tenant context for RLS
            set_current_tenant(config_row.tenant_id)

            # Instantiate the connector
            registry = get_connector_registry()
            connector = registry.instantiate(config_row.connector_type)
            if not connector:
                logger.error(
                    "sync_engine_unknown_connector",
                    type=config_row.connector_type,
                    connector_id=connector_id,
                )
                sync_log.status = "failed"
                sync_log.completed_at = datetime.now(UTC)
                sync_log.error = "Connector type is not registered"
                await session.commit()
                return

            # Decrypt credentials. PR-F1 — pass dek_wrapped +
            # key_version so envelope-wrapped rows resolve via the
            # KEK registry; legacy rows (key_version=NULL) hit the
            # single-KEK fallback inside decrypt_credentials.
            if config_row.credentials_encrypted:
                decrypt_credentials(
                    config_row.credentials_encrypted,
                    settings.connector_encryption_key,
                    dek_wrapped=config_row.dek_wrapped,
                    key_version=config_row.key_version,
                )

            # Build context
            from cyrenza.connectors.base import ConnectorContext, SyncOptions
            ctx = ConnectorContext(
                tenant_id=config_row.tenant_id,
                workspace_id=config_row.workspace_id,
                user_id=config_row.created_by,
                db=session,
                redis=get_redis(),
                encryption_key=settings.connector_encryption_key,
                connector_id=config_row.id,
            )

            # Execute sync
            selected_resources = (
                (sync_log.metadata_ or {}).get("resource_ids")
                or config_row.config.get("resource_ids")
            )
            options = SyncOptions(
                full_sync=config_row.config.get("full_sync", False),
                resource_ids=selected_resources,
                since=(
                    None
                    if selected_resources or config_row.config.get("full_sync", False)
                    else config_row.last_sync_at
                ),
            )
            source_configuration = deepcopy(config_row.config)

            sync_result = await connector.sync(ctx, options)

            # Update config row
            completed_at = datetime.now(UTC)
            duration_ms = (time.monotonic() - start_mono) * 1000

            await session.refresh(config_row)
            if not config_row.is_active:
                sync_log.status = "cancelled"
                sync_log.completed_at = completed_at
                await session.commit()
                return
            # A partial/selected import does not establish that the whole
            # source was observed. Successful full-scope scans advance only
            # to their start, so changes arriving during download are retried.
            if (sync_result.status == "success" and not sync_result.errors
                    and not options.resource_ids and config_row.config == source_configuration):
                config_row.last_sync_at = started_at
            config_row.last_sync_status = sync_result.status
            config_row.sync_count = (config_row.sync_count or 0) + 1
            config_row.next_sync_at = _compute_next_sync(config_row.sync_schedule)
            config_row.verification_status = "unverified"
            config_row.verification_checked_at = None
            config_row.verification_report = {}

            # Log sync result
            sync_log.status = sync_result.status
            sync_log.completed_at = completed_at
            sync_log.duration_ms = round(duration_ms, 1)
            sync_log.files_synced = sync_result.files_synced
            sync_log.files_failed = sync_result.files_failed
            sync_log.total_bytes = sync_result.total_bytes
            sync_log.error = (
                "; ".join(sync_result.errors[:5])
                if sync_result.errors else None
            )
            sync_log.metadata_ = {
                **(sync_log.metadata_ or {}),
                **sync_result.source_metadata,
            }
            await session.commit()

            logger.info(
                "sync_engine_completed",
                connector_id=connector_id,
                type=config_row.connector_type,
                status=sync_result.status,
                files_synced=sync_result.files_synced,
                duration_ms=round(duration_ms, 1),
            )

        except ConnectorLockUnavailableError:
            raise
        # rationale: connector sync is best-effort; individual failures recorded in ConnectorSyncLogRow
        except Exception as e:
            logger.error(
                "sync_engine_sync_failed",
                connector_id=connector_id,
                error=str(e)[:300],
            )
            # Try to log failure
            try:
                await session.rollback()
                config_row = await session.get(ConnectorConfigRow, connector_id)
                if config_row:
                    config_row.last_sync_status = "failed"
                    config_row.next_sync_at = _compute_next_sync(config_row.sync_schedule)
                    config_row.verification_status = "unverified"
                    config_row.verification_checked_at = None
                    config_row.verification_report = {}

                log_row = await session.get(ConnectorSyncLogRow, sync_log_id)
                if log_row is not None:
                    log_row.status = "failed"
                    log_row.started_at = started_at
                    log_row.completed_at = datetime.now(UTC)
                    log_row.duration_ms = round(
                        (time.monotonic() - start_mono) * 1000, 1,
                    )
                    log_row.error = str(e)[:2000]
                await session.commit()
            # rationale: connector sync is best-effort; individual failures recorded in ConnectorSyncLogRow
            except Exception:
                logger.warning("connector_failure_record_deferred", connector_id=connector_id)


async def recover_interrupted_connector_syncs() -> int:
    """Redispatch unfinished imports without changing a live owner's receipt."""
    from sqlalchemy import select

    from cyrenza.db import _worker_session_factory
    from cyrenza.models import ConnectorSyncLogRow
    from cyrenza.observability.task_manager import spawn

    if not _worker_session_factory:
        return 0
    recovered = 0
    after_id = ""
    while recovered < 100:
        async with _worker_session_factory() as session:
            rows = (await session.execute(select(
                ConnectorSyncLogRow.id, ConnectorSyncLogRow.connector_id,
            ).where(
                ConnectorSyncLogRow.status.in_(("queued", "processing")),
                ConnectorSyncLogRow.id > after_id,
            ).order_by(ConnectorSyncLogRow.id).limit(100))).all()
        if not rows:
            break
        after_id = rows[-1].id
        for sync_log_id, connector_id in rows:
            token = await _acquire_sync_lock(connector_id)
            if not token:
                continue
            # The worker rechecks status and connection activity under its
            # database write lock. Scanning must not requeue live work.
            spawn(
                f"connector_sync_recovery:{connector_id}",
                _execute_connector_sync(
                    connector_id, sync_log_id=sync_log_id, lock_token=token,
                ),
            )
            recovered += 1
            if recovered == 100:
                break
    return recovered

def _compute_next_sync(cron_expression: str | None) -> datetime | None:
    """Compute the next sync time from a cron expression."""
    if not cron_expression:
        return None
    try:
        from croniter import croniter
        now = datetime.now(UTC)
        cron = croniter(cron_expression, now)
        return cron.get_next(datetime).replace(tzinfo=UTC)
    # rationale: connector sync is best-effort; individual failures recorded in ConnectorSyncLogRow
    except Exception:
        # Fallback: 6 hours from now
        from datetime import timedelta
        return datetime.now(UTC) + timedelta(hours=6)


# ---------------------------------------------------------------------------
# Token-owned distributed lock. Outage never creates a local substitute.
# ---------------------------------------------------------------------------


async def _acquire_sync_lock(connector_id: str, ttl: int = 600) -> str | None:
    """Return an exclusive owner token, or None when already held."""
    lock_key = f"connector:lock:{connector_id}"
    token = uuid.uuid4().hex
    try:
        from cyrenza.db import get_redis
        redis = get_redis()
        acquired = await redis.set(lock_key, token, nx=True, ex=ttl)
        return token if acquired else None
    # rationale: unknown distributed ownership must prevent a second importer.
    except Exception as exc:
        raise ConnectorLockUnavailableError("Connected-source coordination is unavailable") from exc


async def _release_sync_lock(connector_id: str, token: str) -> None:
    """Release only our token; an expired owner cannot delete its successor."""
    lock_key = f"connector:lock:{connector_id}"
    try:
        from cyrenza.db import get_redis
        redis = get_redis()
        await cast(Awaitable[int], redis.eval(
            "if redis.call('get',KEYS[1])==ARGV[1] then return redis.call('del',KEYS[1]) else return 0 end",
            1, lock_key, token))
    # rationale: cleanup failure leaves the exact token to expire; never delete
    # another owner's lock or obscure a completed/cancelled attempt.
    except Exception as exc:
        logger.warning("connector_lock_release_failed", connector_id=connector_id, error=type(exc).__name__)


async def _renew_sync_lock(connector_id: str, token: str, ttl: int = 600) -> bool:
    from cyrenza.db import get_redis

    try:
        return bool(await cast(Awaitable[int], get_redis().eval(
            "if redis.call('get',KEYS[1])==ARGV[1] then return redis.call('expire',KEYS[1],ARGV[2]) else return 0 end",
            1, f"connector:lock:{connector_id}", token, ttl)))
    # rationale: failure to renew means execution cannot assume ownership.
    except Exception as exc:
        raise ConnectorLockUnavailableError("Connected-source ownership could not be renewed") from exc
