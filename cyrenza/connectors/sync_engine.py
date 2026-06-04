"""
Background sync engine — checks for due connector syncs and executes them.
Follows the exact same pattern as scheduler/runner.py: infinite async loop,
distributed Redis lock, croniter for next-run computation.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone

import structlog

from cyrenza.config import get_settings
from cyrenza.exceptions import ConnectorError

logger = structlog.get_logger(__name__)

# In-memory lock fallback for single-instance dev mode
_inmem_locks: set[str] = set()


async def sync_engine_loop(interval: int = 300) -> None:
    """Check for due connector syncs every `interval` seconds.

    Started in app.py lifespan alongside the scheduler.
    """
    logger.info("sync_engine_started", interval=interval)

    while True:
        try:
            await asyncio.sleep(interval)
            await _check_and_sync()
        except asyncio.CancelledError:
            logger.info("sync_engine_stopped")
            break
        # rationale: connector sync is best-effort; individual failures recorded in ConnectorSyncLogRow
        except Exception as e:
            logger.error("sync_engine_error", error=str(e)[:300])


async def _check_and_sync() -> None:
    """Find due connector syncs and execute them."""
    from sqlalchemy import and_, select, text

    from cyrenza.db import _session_factory, get_redis
    from cyrenza.models import ConnectorConfigRow

    if not _session_factory:
        return

    now = datetime.now(timezone.utc)

    async with _session_factory() as session:
        # Cross-tenant scan: this background loop walks every tenant to find
        # due syncs, so RLS would hide everything without admin bypass.
        # Each due connector is then handed to _execute_connector_sync which
        # sets per-tenant context for its own work.
        await session.execute(text("SET LOCAL app.is_admin = 'true'"))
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
            _spawn_task(
                f"connector_sync:{config_row.id}",
                _execute_connector_sync(config_row.id),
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


async def _execute_connector_sync(connector_id: str) -> None:
    """Execute a single connector sync. Runs as a background task."""
    from cyrenza.connectors.crypto import decrypt_credentials
    from cyrenza.connectors.registry import get_connector_registry
    from cyrenza.db import _session_factory, get_redis, set_current_tenant
    from cyrenza.models import ConnectorConfigRow, ConnectorSyncLogRow

    settings = get_settings()
    started_at = datetime.now(timezone.utc)
    start_mono = time.monotonic()

    if not _session_factory:
        return

    try:
        async with _session_factory() as session:
            # Bootstrap lookup happens before we know the tenant; bypass RLS
            # for this single read, then bind tenant context for everything
            # downstream (subsequent queries on this session re-establish the
            # tenant binding via the begin event hook).
            from sqlalchemy import text
            await session.execute(text("SET LOCAL app.is_admin = 'true'"))
            config_row = await session.get(ConnectorConfigRow, connector_id)
            if not config_row or not config_row.is_active:
                return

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
                return

            # Decrypt credentials. PR-F1 — pass dek_wrapped +
            # key_version so envelope-wrapped rows resolve via the
            # KEK registry; legacy rows (key_version=NULL) hit the
            # single-KEK fallback inside decrypt_credentials.
            credentials = {}
            if config_row.credentials_encrypted:
                credentials = decrypt_credentials(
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
            )

            # Execute sync
            options = SyncOptions(
                full_sync=config_row.config.get("full_sync", False),
                resource_ids=config_row.config.get("resource_ids"),
            )

            sync_result = await connector.sync(ctx, options)

            # Update config row
            completed_at = datetime.now(timezone.utc)
            duration_ms = (time.monotonic() - start_mono) * 1000

            config_row.last_sync_at = completed_at
            config_row.last_sync_status = sync_result.status
            config_row.sync_count = (config_row.sync_count or 0) + 1
            config_row.next_sync_at = _compute_next_sync(config_row.sync_schedule)

            # Log sync result
            log_row = ConnectorSyncLogRow(
                connector_id=connector_id,
                tenant_id=config_row.tenant_id,
                status=sync_result.status,
                started_at=started_at,
                completed_at=completed_at,
                duration_ms=round(duration_ms, 1),
                files_synced=sync_result.files_synced,
                files_failed=sync_result.files_failed,
                total_bytes=sync_result.total_bytes,
                error="; ".join(sync_result.errors[:5]) if sync_result.errors else None,
                metadata_=sync_result.source_metadata,
            )
            session.add(log_row)
            await session.commit()

            logger.info(
                "sync_engine_completed",
                connector_id=connector_id,
                type=config_row.connector_type,
                status=sync_result.status,
                files_synced=sync_result.files_synced,
                duration_ms=round(duration_ms, 1),
            )

            # Phase H.6 / H.7 — release any incomplete-followup queue
            # items that were waiting on this connector. Best-effort;
            # never blocks sync completion if the release path fails.
            # H.7: pass ``resources_synced`` so resource-specific waits
            # (``connector:clio:court_filings``) only fire when the
            # right resource type actually moved.
            try:
                from cyrenza.workers.followup_release import (
                    release_incomplete_followups_for_connector,
                )
                _resources = list(getattr(sync_result, "resources_synced", []) or [])
                released = await release_incomplete_followups_for_connector(
                    tenant_id=config_row.tenant_id,
                    connector_type=config_row.connector_type,
                    db=session,
                    resources_synced=_resources or None,
                )
                if released:
                    logger.info(
                        "phase_h6_followup_released",
                        connector_id=connector_id,
                        connector_type=config_row.connector_type,
                        resources_synced=_resources,
                        items_released=released,
                    )
            # rationale: followup release best-effort; sync engine
            # must not crash if the queue helper hiccups
            except Exception as _exc:
                logger.debug(
                    "phase_h6_followup_release_failed",
                    error=str(_exc)[:200],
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
            async with _session_factory() as session:
                config_row = await session.get(ConnectorConfigRow, connector_id)
                if config_row:
                    config_row.last_sync_status = "failed"
                    config_row.next_sync_at = _compute_next_sync(config_row.sync_schedule)

                log_row = ConnectorSyncLogRow(
                    connector_id=connector_id,
                    tenant_id=config_row.tenant_id if config_row else "",
                    status="failed",
                    started_at=started_at,
                    completed_at=datetime.now(timezone.utc),
                    duration_ms=round((time.monotonic() - start_mono) * 1000, 1),
                    error=str(e)[:2000],
                )
                session.add(log_row)
                await session.commit()
        # rationale: connector sync is best-effort; individual failures recorded in ConnectorSyncLogRow
        except Exception:
            pass  # Best-effort error logging
    finally:
        await _release_sync_lock(connector_id)


def _compute_next_sync(cron_expression: str | None) -> datetime | None:
    """Compute the next sync time from a cron expression."""
    if not cron_expression:
        return None
    try:
        from croniter import croniter
        now = datetime.now(timezone.utc)
        cron = croniter(cron_expression, now)
        return cron.get_next(datetime).replace(tzinfo=timezone.utc)
    # rationale: connector sync is best-effort; individual failures recorded in ConnectorSyncLogRow
    except Exception:
        # Fallback: 6 hours from now
        from datetime import timedelta
        return datetime.now(timezone.utc) + timedelta(hours=6)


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
