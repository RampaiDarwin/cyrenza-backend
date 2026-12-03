"""Background maintenance loop for CRE runtime jobs."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import structlog

from cyrenza.db import run_tenant_maintenance
from cyrenza.db_typing import affected_rows
from cyrenza.observability.runtime_readiness import (
    mark_runtime_failed,
    mark_runtime_ready,
)

logger = structlog.get_logger(__name__)


async def scheduler_loop(interval: int = 60) -> None:
    """
    Background task for maintenance work: purges, ingestion drainers,
    firm knowledge, and memory jobs.
    """
    logger.info("scheduler_started", interval=interval)
    mark_runtime_ready("scheduler_loop")
    last_purge_run = datetime.now(UTC)
    # The 15-minute vault reconciler starts after service initialization so
    # the service has time to finish
    # startup before we start sweeping tables.
    last_vault_reconciler = datetime.now(UTC)
    # The byte-budget ledger sweep marks orphan
    # pending reservations as expired and trims the ledger past 24h.
    last_byte_ledger_sweep = datetime.now(UTC)
    # Concurrent-upload semaphore GC runs every 60 seconds.
    last_upload_semaphore_gc = datetime.now(UTC)
    # The tool-invocation audit sweep drops rows
    # older than 48h (observability-only, bounded retention).
    last_tool_audit_sweep = datetime.now(UTC)

    while True:
        try:
            await asyncio.sleep(interval)

            # Daily purges (every 24h)
            now = datetime.now(UTC)
            if (now - last_purge_run).total_seconds() >= 86400:
                await run_tenant_maintenance(_run_daily_purges)
                last_purge_run = now

            # Vault reconciliation runs every 15 minutes.
            # Sweeps orphan PENDING rows (B2) + expired purge locks (B4).
            # Cheap enough to run frequently; the age gate ensures no
            # in-flight uploads get swept.
            if (now - last_vault_reconciler).total_seconds() >= 900:
                await run_tenant_maintenance(_run_vault_reconciler)
                last_vault_reconciler = now

            # Byte-budget ledger cleanup runs every 5 minutes.
            if (now - last_byte_ledger_sweep).total_seconds() >= 300:
                await run_tenant_maintenance(_run_byte_ledger_sweep)
                last_byte_ledger_sweep = now

            # Concurrent-upload semaphore cleanup runs every 60 seconds.
            if (now - last_upload_semaphore_gc).total_seconds() >= 60:
                try:
                    from cyrenza.routers.vault import gc_idle_upload_semaphores
                    removed = await gc_idle_upload_semaphores()
                    if removed:
                        logger.debug(
                            "upload_semaphore_gc", removed=removed,
                        )
                # rationale: scheduler best-effort — one job's failure must not kill the tick loop
                except Exception as e:
                    logger.warning(
                        "upload_semaphore_gc_failed", error=str(e),
                    )
                last_upload_semaphore_gc = now

            # Tool-audit cleanup runs every 5 minutes.
            if (now - last_tool_audit_sweep).total_seconds() >= 300:
                await run_tenant_maintenance(_run_tool_audit_sweep)
                last_tool_audit_sweep = now

            # A process exit after a connected Deal-intake selection commits
            # cannot run the task-local exception handler. Recover stale rows
            # so the browser can safely retry the same selection.
            await run_tenant_maintenance(_run_connected_intake_recovery)

            # Retry vault ingestions that stalled after the boot-time pass.
            # A
            # PendingIngestionRow that stalled AFTER boot (transient embed error,
            # pod restart mid-ingest) was never retried until the next deploy.
            # Staleness-guarded so an in-flight index is never double-fired.
            await run_tenant_maintenance(_run_vault_ingest_drainer)

            # Deal-document extraction and interpretation are durable work,
            # not process-local callbacks. Reclaim due retries and abandoned
            # processing attempts on the same bounded maintenance cadence.
            await run_tenant_maintenance(_run_document_processing_drainer)

            # Tabular executions are durable leased queue rows. Reclaim queued
            # work and owners whose lease expired after a process exit.
            await run_tenant_maintenance(_run_tabular_drainer)

            # An abrupt process exit cannot run the stream cancellation path.
            # Convert abandoned snapshots into explicit recoverable state.
            await run_tenant_maintenance(_run_stream_snapshot_recovery)
            # Continue only instructions already accepted by the shared mail
            # boundary; this does not scan a mailbox or create scheduled work.
            from cyrenza.assistant.email import recover_email_instructions

            await run_tenant_maintenance(recover_email_instructions)
            from cyrenza.assistant.mail_notifications import recover_mail_notifications

            await recover_mail_notifications()

            # Auth0 outages must not leave provider memberships pending
            # indefinitely after Cyrenza has revoked local access.
            await run_tenant_maintenance(_run_auth0_deprovisioning_drainer)
            await run_tenant_maintenance(_run_billing_delivery)
            mark_runtime_ready("scheduler_loop")

        except asyncio.CancelledError:
            logger.info("scheduler_stopped")
            break
        # rationale: scheduler best-effort — one job's failure must not kill the tick loop
        except Exception as e:
            mark_runtime_failed("scheduler_loop", e)
            logger.error("scheduler_error", error=str(e))


async def _run_billing_delivery() -> None:
    from cyrenza.billing.usage import deliver_pending_metering
    from cyrenza.db import _worker_session_factory

    if _worker_session_factory:
        async with _worker_session_factory() as session:
            await deliver_pending_metering(session)


async def _run_connected_intake_recovery() -> None:
    """Recover connected Deal-intake jobs abandoned by a process exit."""
    try:
        from cyrenza.cre.connected_intake import (
            recover_interrupted_connected_intakes,
        )
        from cyrenza.db import get_worker_session

        async for session in get_worker_session():
            try:
                recovered = await recover_interrupted_connected_intakes(
                    session,
                    stale_before=datetime.now(UTC) - timedelta(hours=1),
                )
                if recovered:
                    logger.warning(
                        "connected_intakes_recovered",
                        count=recovered,
                    )
            finally:
                await session.close()
            break
    # rationale: scheduler best-effort — one recovery boundary must not stop other jobs
    except Exception as e:
        logger.warning(
            "connected_intake_recovery_failed",
            error=str(e)[:300],
        )


async def _run_auth0_deprovisioning_drainer() -> None:
    """Retry bounded Auth0 membership removals with the worker identity."""
    try:
        from cyrenza.auth.deprovisioning import (
            retry_pending_auth0_deprovisioning,
        )
        from cyrenza.db import get_worker_session

        async for session in get_worker_session():
            try:
                processed = await retry_pending_auth0_deprovisioning(session)
                if processed:
                    logger.info(
                        "auth0_deprovisioning_drained",
                        processed=processed,
                    )
            finally:
                await session.close()
            break
    # rationale: this maintenance job is best-effort and must never terminate
    # the shared scheduler loop when Auth0 or its worker session is unavailable.
    # rationale: scheduler isolation keeps other durable queues draining while recording this queue as not ready
    except Exception as exc:
        logger.warning(
            "auth0_deprovisioning_drainer_failed",
            error=str(exc)[:300],
        )


async def _run_vault_ingest_drainer() -> None:
    """Periodically re-drain stuck vault ingestions.

    ``retry_stuck_ingestions`` is self-contained on the worker identity and
    only re-fires genuinely-stuck rows (staleness-guarded), so
    ticking it every 60s can never double-ingest a file that is still indexing.
    """
    try:
        from cyrenza.vault.ingestion_task import retry_stuck_ingestions

        await retry_stuck_ingestions()
        mark_runtime_ready("vault_ingest_recovery")
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        mark_runtime_failed("vault_ingest_recovery", e)
        logger.warning("vault_ingest_drainer_failed", error=str(e)[:300])


async def _run_document_processing_drainer() -> None:
    """Recover Deal and Work document-production runs."""
    from cyrenza.cre.document_processing import recover_document_processing_runs
    from cyrenza.cre.work_document_interpretation import (
        recover_work_document_interpretation_runs,
    )

    recoveries = (
        ("document_processing_recovery", recover_document_processing_runs),
        (
            "work_document_interpretation_recovery",
            recover_work_document_interpretation_runs,
        ),
    )
    for component, recovery in recoveries:
        try:
            await recovery()
            mark_runtime_ready(component)
        # rationale: one document family must never terminate the shared scheduler
        except Exception as exc:
            mark_runtime_failed(component, exc)
            logger.warning(
                "document_processing_drainer_failed",
                component=component,
                error_type=exc.__class__.__name__,
            )


async def _run_tabular_drainer() -> None:
    try:
        from cyrenza.cre.tabular import recover_tabular_runs

        await recover_tabular_runs()
        mark_runtime_ready("tabular_recovery")
    # rationale: scheduler isolation keeps other durable queues draining while recording this queue as not ready
    except Exception as exc:
        mark_runtime_failed("tabular_recovery", exc)
        logger.warning("tabular_drainer_failed", error=str(exc)[:300])


async def _run_stream_snapshot_recovery() -> None:
    try:
        from cyrenza.pipeline.stream_persistence import (
            recover_stale_stream_snapshots,
        )

        await recover_stale_stream_snapshots()
        mark_runtime_ready("stream_recovery")
    # rationale: scheduler isolation keeps other durable queues draining while recording this queue as not ready
    except Exception as exc:
        mark_runtime_failed("stream_recovery", exc)
        logger.warning(
            "stream_snapshot_recovery_failed",
            error=str(exc)[:300],
        )


async def _run_vault_reconciler() -> None:
    """Reconcile orphan rows and expired locks.

    Runs every 15 minutes. Cheap — each sweep is a single indexed delete.
    Uses the same session-factory pattern as ``_run_daily_purges``;
    failures are logged and swallowed so the scheduler loop keeps
    running.

    This also resets daily embedding budgets and sweeps orphan vectors.
    """
    from cyrenza.db import _worker_session_factory
    if not _worker_session_factory:
        return

    try:
        async with _worker_session_factory() as session:
            # Reset embedding budgets whose accounting day has rolled over.
            try:
                from cyrenza.rag.budget import reset_daily_budgets
                reset = await reset_daily_budgets(session)
                if reset:
                    logger.info("embedding_budget_reset", tenants=reset)
            # rationale: scheduler best-effort — one job's failure must not kill the tick loop
            except Exception as e:
                logger.warning("embedding_budget_reset_failed", error=str(e))

            # Platform workforce identities never own Vault vectors.
            tenant_ids: list[str] = []
            try:
                from sqlalchemy import select

                from cyrenza.auth.platform import is_platform_workforce
                from cyrenza.models import TenantRow

                result = await session.execute(select(TenantRow))
                tenant_ids = [
                    tenant.id
                    for tenant in result.scalars().all()
                    if not is_platform_workforce(tenant)
                ]
            # rationale: scheduler best-effort — one job's failure must not kill the tick loop
            except Exception as e:
                logger.warning("reconciler_tenant_list_failed", error=str(e))

            from cyrenza.vault.reconciler import run_reconciler
            await run_reconciler(
                session,
                sweep_vectors_for_tenants=tenant_ids or None,
            )
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning("vault_reconciler_crashed", error=str(e))


async def _run_tool_audit_sweep() -> None:
    """Drop tool invocation audit rows older than the
    configured retention window (``settings.tool_audit_retention_hours``,
    default 48).

    Observability data, not business data. Hard-delete keeps the
    table bounded so dashboards stay fast.
    """
    from cyrenza.config import get_settings
    from cyrenza.db import _worker_session_factory
    if not _worker_session_factory:
        return
    try:
        max_age_hours = int(
            getattr(get_settings(), "tool_audit_retention_hours", 48) or 48
        )
        async with _worker_session_factory() as session:
            from cyrenza.tools.tool_audit import sweep_old_audit_rows
            await sweep_old_audit_rows(session, max_age_hours=max_age_hours)
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning("tool_audit_sweep_failed", error=str(e))




async def _run_byte_ledger_sweep() -> None:
    """Tranche 5: sweep byte-budget ledger.

    Marks reservations stuck in ``pending`` for more than 5 minutes
    as ``expired`` (defends against crashes that would otherwise leave
    bytes reserved indefinitely). Hard-deletes settled rows older
    than 24h to keep the table bounded.

    Errors are logged and swallowed — the loop must keep running.
    """
    from cyrenza.db import _worker_session_factory
    if not _worker_session_factory:
        return
    try:
        async with _worker_session_factory() as session:
            from cyrenza.vault.byte_budget import sweep_orphan_reservations
            await sweep_orphan_reservations(session)
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning("byte_ledger_sweep_failed", error=str(e))


async def _run_daily_purges() -> None:
    """Run daily purges: soft-deleted vault files, artifacts, GDPR accounts."""
    from cyrenza.db import _worker_session_factory
    if not _worker_session_factory:
        return

    logger.info("daily_purges_started")

    async with _worker_session_factory() as session:
        # 1. Purge soft-deleted Vault evidence older than 30 days. The
        # lifecycle service removes blobs and searchable derivatives before
        # deleting authoritative rows, and retains failed purges for retry.
        try:
            from datetime import timedelta

            from cyrenza.vault.trash import purge_expired_vault_trash

            cutoff = datetime.now(UTC) - timedelta(days=30)
            vault_purged = await purge_expired_vault_trash(
                session, cutoff=cutoff,
            )
            logger.info("vault_purge_complete", **vault_purged)
            await session.commit()
        # rationale: scheduler best-effort — one job's failure must not kill the tick loop
        except Exception as e:
            await session.rollback()
            logger.warning("vault_purge_failed", error=str(e))

        # 2. Purge soft-deleted artifacts older than 30 days
        try:
            from cyrenza.security.artifact_retention import purge_expired_artifacts
            cutoff = datetime.now(UTC) - timedelta(days=30)
            result = await purge_expired_artifacts(session, cutoff=cutoff)
            await session.commit()
            logger.info("artifact_purge_complete", **result)
        # rationale: scheduler best-effort — one job's failure must not kill the tick loop
        except Exception as e:
            await session.rollback()
            logger.warning("artifact_purge_failed", error=str(e))

        # 3. GDPR pending account purges
        try:
            from cyrenza.security.data_purge import check_and_run_pending_purges
            await check_and_run_pending_purges(session)
            await session.commit()
        # rationale: scheduler best-effort — one job's failure must not kill the tick loop
        except Exception as e:
            await session.rollback()
            logger.warning("gdpr_purge_failed", error=str(e))

        # 4. PR5.F1 — ActivityLogRow retention.
        try:
            await _purge_activity_logs(session)
            await session.commit()
        # rationale: scheduler best-effort — one job's failure must not kill the tick loop
        except Exception as e:
            await session.rollback()
            logger.warning("activity_log_purge_failed", error=str(e))

        # 5. Capability 1 — MemoryRow retention.
        try:
            await _purge_expired_memories(session)
        # rationale: scheduler best-effort — one job's failure must not kill the tick loop
        except Exception as e:
            await session.rollback()
            logger.warning("memory_purge_failed", error=str(e))

        await session.commit()


async def _purge_activity_logs(session) -> None:
    """PR5.F1 — daily retention sweep over ``activity_log``.

    Rows older than ``settings.activity_log_retention_days``:
      * ``immutable=true`` rows are marked archived in their existing store;
        their identity, content and original timestamp remain intact.
      * ``immutable=false`` rows are deleted outright.

    A retention of 0 disables the sweep entirely (escape hatch for
    ops who want to keep everything; not recommended in production).
    """

    from sqlalchemy import delete as sql_delete
    from sqlalchemy import update

    from cyrenza.config import get_settings
    from cyrenza.models import ActivityLogRow

    days = int(getattr(get_settings(), "activity_log_retention_days", 365) or 0)
    if days <= 0:
        return
    cutoff = datetime.now(UTC) - timedelta(days=days)

    # The baseline contains no separate archive table. Preserve immutable
    # records in place rather than attempting an unsupported INSERT/DELETE
    # that aborts PostgreSQL's transaction and starves later maintenance.
    archive_result = await session.execute(
        update(ActivityLogRow).where(
            ActivityLogRow.immutable.is_(True),
            ActivityLogRow.created_at < cutoff,
            ActivityLogRow.archived_at.is_(None),
        ).values(archived_at=datetime.now(UTC)).execution_options(synchronize_session="fetch")
    )
    archived_count = affected_rows(archive_result)

    # Delete non-immutable rows outright.
    deleted_result = await session.execute(
        sql_delete(ActivityLogRow).where(
            ActivityLogRow.immutable.is_(False),
            ActivityLogRow.created_at < cutoff,
        ).execution_options(synchronize_session="fetch")
    )
    deleted_count = affected_rows(deleted_result)
    logger.info(
        "activity_log_purge_complete",
        archived=archived_count,
        deleted=deleted_count,
        retention_days=days,
    )


async def _purge_expired_memories(session) -> None:
    """Capability 1 — daily retention sweep over ``memories``.

    Two sweeps in one transaction:

    1. **Explicit TTL** — delete rows where ``expires_at`` has passed.
       Runs regardless of ``memory_retention_days`` setting; an
       explicit expires_at signals the caller's intent.
    2. **Default retention** — delete rows with no ``expires_at`` set
       that are older than ``settings.memory_retention_days``. The
       cap exists to bound unchecked growth of the MemoryRow table.
       Setting ``memory_retention_days`` to 0 disables this sweep
       (explicit TTL still fires).

    Memories don't carry GDPR audit obligations the way activity_log
    does, so neither sweep archives — it deletes outright.
    """

    from sqlalchemy import and_, or_, select

    from cyrenza.config import get_settings
    from cyrenza.models import MemoryRow
    from cyrenza.rag.vector_store import get_vector_store

    now = datetime.now(UTC)

    expired = [and_(MemoryRow.expires_at.is_not(None), MemoryRow.expires_at < now)]
    days = int(getattr(get_settings(), "memory_retention_days", 365) or 0)
    if days > 0:
        cutoff = now - timedelta(days=days)
        expired.append(and_(MemoryRow.expires_at.is_(None), MemoryRow.created_at < cutoff))
    identifiers = list((await session.scalars(select(MemoryRow.id).where(
        or_(*expired),
    ).order_by(MemoryRow.created_at, MemoryRow.id).limit(100))).all())
    deleted = 0
    for identifier in identifiers:
        try:
            memory = await session.scalar(select(MemoryRow).where(
                MemoryRow.id == identifier, or_(*expired),
            ).with_for_update(skip_locked=True).execution_options(populate_existing=True))
            if memory is None:
                await session.rollback()
                continue
            store = await get_vector_store()
            await store.delete_memory(memory.tenant_id, memory.user_id, memory.id)
            await session.delete(memory)
            await session.commit()
            deleted += 1
        # rationale: historical memories may have vector copies; failed erasure
        # retains the authoritative identity for retry instead of orphaning data.
        except Exception as exc:
            await session.rollback()
            logger.warning("memory_erasure_deferred", memory_id=identifier, error_type=type(exc).__name__)
    if deleted:
        logger.info("memory_purge_complete", deleted=deleted, retention_days=days)
