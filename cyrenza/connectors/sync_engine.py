"""
Background sync engine — checks for due connector syncs and executes them.
Follows the exact same pattern as scheduler/runner.py: infinite async loop,
distributed Redis lock, croniter for next-run computation.
"""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime

import structlog

from cyrenza.config import get_settings
from cyrenza.observability.runtime_readiness import (
    mark_runtime_failed,
    mark_runtime_ready,
)

logger = structlog.get_logger(__name__)

# In-memory lock fallback for single-instance dev mode
_inmem_locks: set[str] = set()


async def sync_engine_loop(interval: int = 300) -> None:
    """Check for due connector syncs every `interval` seconds.

    Started in app.py lifespan alongside the scheduler.
    """
    logger.info("sync_engine_started", interval=interval)

    try:
        await recover_interrupted_connector_syncs()
        mark_runtime_ready("connector_sync_engine")
    # rationale: any connector recovery failure must mark the engine unready and propagate through its supervised task boundary
    except Exception as exc:
        mark_runtime_failed("connector_sync_engine", exc)
        raise

    while True:
        try:
            await asyncio.sleep(interval)
            await _check_and_sync()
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

    def _make_release_on_error(connector_id: str):
        # Per-iteration factory binds connector_id at spawn time so the
        # callback releases the right lock (avoids the classic
        # closure-over-loop-variable bug).
        async def _release_on_error(_name: str, _exc: BaseException) -> None:
            await _release_sync_lock(connector_id)
        return _release_on_error

    for config_row in due_connectors:
        if not await _acquire_sync_lock(config_row.id):
            continue
        try:
            async with _worker_session_factory() as session:
                current = await session.get(ConnectorConfigRow, config_row.id)
                if current is None or not current.is_active:
                    await _release_sync_lock(config_row.id)
                    continue
                sync_log_id = await enqueue_connector_sync(
                    session, config_row=current, trigger="scheduled",
                )
            _spawn_task(
                f"connector_sync:{config_row.id}",
                _execute_connector_sync(
                    config_row.id, sync_log_id=sync_log_id,
                ),
                on_error=_make_release_on_error(config_row.id),
            )
        # rationale: connector sync is best-effort; individual failures recorded in ConnectorSyncLogRow
        except Exception as e:
            logger.error(
                "sync_engine_task_spawn_failed",
                connector_id=config_row.id,
                error=str(e)[:200],
            )
            await _release_sync_lock(config_row.id)


async def enqueue_connector_sync(
    session,
    *,
    config_row,
    trigger: str,
    resource_ids: list[str] | None = None,
):
    """Persist a connector operation before any background task is spawned."""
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
    connector_id: str,
    *,
    sync_log_id: str | None = None,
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

    try:
        async with _worker_session_factory() as session:
            config_row = await session.get(ConnectorConfigRow, connector_id)
            sync_log = (
                await session.get(ConnectorSyncLogRow, sync_log_id)
                if sync_log_id else None
            )
            if not config_row or not config_row.is_active:
                if sync_log is not None:
                    sync_log.status = "cancelled"
                    sync_log.completed_at = datetime.now(UTC)
                    await session.commit()
                return
            if sync_log is None:
                sync_log_id = await enqueue_connector_sync(
                    session, config_row=config_row, trigger="internal",
                )
                sync_log = await session.get(ConnectorSyncLogRow, sync_log_id)
            if sync_log is None:
                raise RuntimeError("Connector sync log was not persisted")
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
            options = SyncOptions(
                full_sync=config_row.config.get("full_sync", False),
                resource_ids=(
                    (sync_log.metadata_ or {}).get("resource_ids")
                    or config_row.config.get("resource_ids")
                ),
                since=(
                    None
                    if config_row.config.get("full_sync", False)
                    else config_row.last_sync_at
                ),
            )

            sync_result = await connector.sync(ctx, options)

            # Update config row
            completed_at = datetime.now(UTC)
            duration_ms = (time.monotonic() - start_mono) * 1000

            config_row.last_sync_at = completed_at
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

    # rationale: connector sync is best-effort; individual failures recorded in ConnectorSyncLogRow
    except Exception as e:
        logger.error(
            "sync_engine_sync_failed",
            connector_id=connector_id,
            error=str(e)[:300],
        )
        # Try to log failure
        try:
            async with _worker_session_factory() as session:
                config_row = await session.get(ConnectorConfigRow, connector_id)
                if config_row:
                    config_row.last_sync_status = "failed"
                    config_row.next_sync_at = _compute_next_sync(config_row.sync_schedule)
                    config_row.verification_status = "unverified"
                    config_row.verification_checked_at = None
                    config_row.verification_report = {}

                log_row = (
                    await session.get(ConnectorSyncLogRow, sync_log_id)
                    if sync_log_id else None
                )
                if log_row is None and config_row is not None:
                    recovered_log_id = await enqueue_connector_sync(
                        session, config_row=config_row, trigger="recovered_failure",
                    )
                    log_row = await session.get(
                        ConnectorSyncLogRow, recovered_log_id,
                    )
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
            pass  # Best-effort error logging
    finally:
        await _release_sync_lock(connector_id)


async def recover_interrupted_connector_syncs() -> int:
    """Resume connector operations persisted before a process interruption."""
    from sqlalchemy import select

    from cyrenza.db import _worker_session_factory
    from cyrenza.models import ConnectorConfigRow, ConnectorSyncLogRow
    from cyrenza.observability.task_manager import spawn

    if not _worker_session_factory:
        return 0
    async with _worker_session_factory() as session:
        rows = list((await session.scalars(
            select(ConnectorSyncLogRow).where(
                ConnectorSyncLogRow.status.in_(("queued", "processing")),
            ).order_by(ConnectorSyncLogRow.created_at).limit(100)
        )).all())
        recoverable: list[tuple[str, str]] = []
        for row in rows:
            config = await session.get(ConnectorConfigRow, row.connector_id)
            if config is None or not config.is_active:
                row.status = "cancelled"
                row.completed_at = datetime.now(UTC)
                continue
            row.status = "queued"
            recoverable.append((config.id, row.id))
        await session.commit()

    recovered = 0
    for connector_id, sync_log_id in recoverable:
        if not await _acquire_sync_lock(connector_id):
            continue
        spawn(
            f"connector_sync_recovery:{connector_id}",
            _execute_connector_sync(
                connector_id, sync_log_id=sync_log_id,
            ),
        )
        recovered += 1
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
# Distributed lock (Redis + in-memory fallback)
# ---------------------------------------------------------------------------


async def _acquire_sync_lock(connector_id: str, ttl: int = 600) -> bool:
    """Acquire a distributed lock for a connector sync. Returns True if acquired."""
    lock_key = f"connector:lock:{connector_id}"
    try:
        from cyrenza.db import get_redis
        redis = get_redis()
        acquired = await redis.set(lock_key, "1", nx=True, ex=ttl)
        return bool(acquired)
    # rationale: connector sync is best-effort; individual failures recorded in ConnectorSyncLogRow
    except Exception:
        # Single-instance fallback
        if connector_id in _inmem_locks:
            return False
        _inmem_locks.add(connector_id)
        return True


async def _release_sync_lock(connector_id: str) -> None:
    """Release the distributed lock for a connector sync."""
    lock_key = f"connector:lock:{connector_id}"
    try:
        from cyrenza.db import get_redis
        redis = get_redis()
        await redis.delete(lock_key)
    # rationale: connector sync is best-effort; individual failures recorded in ConnectorSyncLogRow
    except Exception:
        pass
    _inmem_locks.discard(connector_id)
