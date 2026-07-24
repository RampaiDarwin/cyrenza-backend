"""Background maintenance loop for CRE runtime jobs."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import structlog

logger = structlog.get_logger(__name__)


async def scheduler_loop(interval: int = 60) -> None:
    """
    Background task for maintenance work: purges, ingestion drainers,
    firm knowledge, and memory jobs.
    """
    logger.info("scheduler_started", interval=interval)
    last_purge_run = datetime.now(UTC)
    last_consolidation_run = datetime.now(UTC)
    last_profile_sync = datetime.now(UTC)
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
                await _run_daily_purges()
                last_purge_run = now

            # Nightly memory consolidation.
            if (now - last_consolidation_run).total_seconds() >= 86400:
                await _run_memory_consolidation()
                last_consolidation_run = now

            # Weekly user profile sync.
            from cyrenza.config import get_settings
            profile_interval = getattr(
                get_settings(), "user_profile_sync_interval_seconds", 7 * 86400,
            )
            if (now - last_profile_sync).total_seconds() >= profile_interval:
                await _run_user_profile_sync()
                last_profile_sync = now

            # Vault reconciliation runs every 15 minutes.
            # Sweeps orphan PENDING rows (B2) + expired purge locks (B4).
            # Cheap enough to run frequently; the age gate ensures no
            # in-flight uploads get swept.
            if (now - last_vault_reconciler).total_seconds() >= 900:
                await _run_vault_reconciler()
                last_vault_reconciler = now

            # Byte-budget ledger cleanup runs every 5 minutes.
            if (now - last_byte_ledger_sweep).total_seconds() >= 300:
                await _run_byte_ledger_sweep()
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
                await _run_tool_audit_sweep()
                last_tool_audit_sweep = now

            # Firm Intelligence artifacts land in a durable ingest queue; this
            # tick drains due rows with retry and dead-letter handling.
            await _run_firm_knowledge_ingest_drainer()

            # Retry vault ingestions that stalled after the boot-time pass.
            # A
            # PendingIngestionRow that stalled AFTER boot (transient embed error,
            # pod restart mid-ingest) was never retried until the next deploy.
            # Staleness-guarded so an in-flight index is never double-fired.
            await _run_vault_ingest_drainer()

            # Tier A2 — batch_run recovery drainer (every 60s).
            # Picks up rows stuck in ``processing`` (pod crash) or
            # ``retrying`` (deterministic failure backing off) and
            # resumes them via the orchestrator with per-doc
            # checkpoint replay.
            await _run_batch_run_drainer()

        except asyncio.CancelledError:
            logger.info("scheduler_stopped")
            break
        # rationale: scheduler best-effort — one job's failure must not kill the tick loop
        except Exception as e:
            logger.error("scheduler_error", error=str(e))


async def _run_batch_run_drainer() -> None:
    """Tier A2 — drain up to 5 recoverable ``batch_runs`` rows per
    tick. Low cap (5 vs 25 for firm-knowledge) because each row can
    do 100 LLM calls' worth of work; running more than a handful
    per tick would saturate the provider limiter.

    Session-per-tick, commit once, swallow any drainer-level error
    so one tick's bug doesn't kill the scheduler loop.

    The drainer scans ``batch_runs`` across all tenants to find due
    rows — this is cross-tenant by design. Admin bypass is set on
    the session so RLS does not filter the scan to an empty set.
    Per-row processing inside ``drain_batch_runs`` still uses the
    row's ``tenant_id`` via ``OrchestratorContext`` for all queries,
    preserving tenant boundaries at the query level.
    """
    try:
        from cyrenza.db import get_redis, get_session
        from cyrenza.security.rls import set_admin_context
        from cyrenza.tools.batch.worker import drain_batch_runs
        redis = get_redis()
        async for session in get_session():
            try:
                # Cross-tenant scan: needs admin bypass for the discovery query.
                # Per-row processing inside the drainer uses row.tenant_id
                # via OrchestratorContext for all tenant-scoped follow-up queries.
                await set_admin_context(session)
                processed = await drain_batch_runs(
                    session, redis, max_batch=5,
                )
                if processed:
                    await session.commit()
                    logger.debug(
                        "batch_run_drained", processed=processed,
                    )
            finally:
                await session.close()
            break
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning(
            "batch_run_drainer_failed", error=str(e)[:300],
        )


async def _run_firm_knowledge_ingest_drainer() -> None:
    """Drain up to 25 due rows from the
    firm-knowledge ingest durable queue per tick. Exceptions at the
    per-row level are already handled inside
    :func:`drain_firm_knowledge_ingest_queue`; the catch here only
    guards against session / DB hand-off bugs."""
    try:
        from cyrenza.db import get_session, grant_rls_system_access
        from cyrenza.knowledge.ingest import (
            drain_firm_knowledge_ingest_queue,
        )
        async for session in get_session():
            try:
                # Scheduler session has no tenant contextvar — without
                # the system grant, FORCE RLS hid every queue row and
                # this drainer silently no-opped on every tick
                # (live-caught 2026-06-13: rows pending, 0 attempts).
                await grant_rls_system_access(session)
                processed = await drain_firm_knowledge_ingest_queue(
                    session, max_batch=25,
                )
                if processed:
                    await session.commit()
                    logger.info(
                        "firm_knowledge_ingest_drained",
                        processed=processed,
                    )
            finally:
                await session.close()
            break
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning(
            "firm_knowledge_ingest_drainer_failed",
            error=str(e)[:300],
        )


async def _run_vault_ingest_drainer() -> None:
    """Periodically re-drain stuck vault ingestions.

    ``retry_stuck_ingestions`` is self-contained (own session + RLS system
    grant) and only re-fires genuinely-stuck rows (staleness-guarded), so
    ticking it every 60s can never double-ingest a file that is still indexing.
    """
    try:
        from cyrenza.vault.ingestion_task import retry_stuck_ingestions

        await retry_stuck_ingestions()
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning("vault_ingest_drainer_failed", error=str(e)[:300])


async def _run_vault_reconciler() -> None:
    """Reconcile orphan rows and expired locks.

    Runs every 15 minutes. Cheap — each sweep is a single indexed delete.
    Uses the same session-factory pattern as ``_run_daily_purges``;
    failures are logged and swallowed so the scheduler loop keeps
    running.

    This also resets daily embedding budgets and sweeps orphan vectors.
    """
    from cyrenza.db import _session_factory
    if not _session_factory:
        return

    try:
        async with _session_factory() as session:
            # H9 — zero any tenant whose budget day has rolled over.
            try:
                from cyrenza.rag.budget import reset_daily_budgets
                reset = await reset_daily_budgets(session)
                if reset:
                    logger.info("embedding_budget_reset", tenants=reset)
            # rationale: scheduler best-effort — one job's failure must not kill the tick loop
            except Exception as e:
                logger.warning("embedding_budget_reset_failed", error=str(e))

            # H3 — pull active tenants for the orphan-vector sweep.
            tenant_ids: list[str] = []
            try:
                from sqlalchemy import select

                from cyrenza.models import TenantRow
                result = await session.execute(select(TenantRow.id))
                tenant_ids = [r[0] for r in result.all()]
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
    """Tranche 6: drop tool_invocation_audit rows older than the
    configured retention window (``settings.tool_audit_retention_hours``,
    default 48).

    Observability data, not business data. Hard-delete keeps the
    table bounded so dashboards stay fast.
    """
    from cyrenza.config import get_settings
    from cyrenza.db import _session_factory
    if not _session_factory:
        return
    try:
        max_age_hours = int(
            getattr(get_settings(), "tool_audit_retention_hours", 48) or 48
        )
        async with _session_factory() as session:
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
    from cyrenza.db import _session_factory
    if not _session_factory:
        return
    try:
        async with _session_factory() as session:
            from cyrenza.vault.byte_budget import sweep_orphan_reservations
            await sweep_orphan_reservations(session)
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning("byte_ledger_sweep_failed", error=str(e))


async def _run_daily_purges() -> None:
    """Run daily purges: soft-deleted vault files, artifacts, GDPR accounts."""
    from cyrenza.db import _session_factory
    if not _session_factory:
        return

    logger.info("daily_purges_started")

    async with _session_factory() as session:
        # 1. Purge soft-deleted vault files older than 30 days
        try:
            from datetime import timedelta

            from sqlalchemy import delete as sql_delete

            from cyrenza.models import VaultFileRow

            cutoff = datetime.now(UTC) - timedelta(days=30)
            result = await session.execute(
                sql_delete(VaultFileRow).where(
                    VaultFileRow.deleted_at.isnot(None),
                    VaultFileRow.deleted_at < cutoff,
                )
            )
            vault_purged = result.rowcount
            logger.info("vault_purge_complete", purged=vault_purged)
        # rationale: scheduler best-effort — one job's failure must not kill the tick loop
        except Exception as e:
            logger.warning("vault_purge_failed", error=str(e))

        # 2. Purge soft-deleted artifacts older than 30 days
        try:
            from cyrenza.models import ArtifactRow
            cutoff = datetime.now(UTC) - timedelta(days=30)
            result = await session.execute(
                sql_delete(ArtifactRow).where(
                    ArtifactRow.deleted_at.isnot(None),
                    ArtifactRow.deleted_at < cutoff,
                )
            )
            artifacts_purged = result.rowcount
            logger.info("artifact_purge_complete", purged=artifacts_purged)
        # rationale: scheduler best-effort — one job's failure must not kill the tick loop
        except Exception as e:
            logger.warning("artifact_purge_failed", error=str(e))

        # 3. GDPR pending account purges
        try:
            from cyrenza.security.data_purge import check_and_run_pending_purges
            await check_and_run_pending_purges(session)
        # rationale: scheduler best-effort — one job's failure must not kill the tick loop
        except Exception as e:
            logger.warning("gdpr_purge_failed", error=str(e))

        # 4. PR5.F1 — ActivityLogRow retention.
        try:
            await _purge_activity_logs(session)
        # rationale: scheduler best-effort — one job's failure must not kill the tick loop
        except Exception as e:
            logger.warning("activity_log_purge_failed", error=str(e))

        # 5. Capability 1 — MemoryRow retention.
        try:
            await _purge_expired_memories(session)
        # rationale: scheduler best-effort — one job's failure must not kill the tick loop
        except Exception as e:
            logger.warning("memory_purge_failed", error=str(e))

        await session.commit()


async def _run_firm_pov_synthesis() -> None:
    """Capability 3 — sweep every (tenant, industry) pair, synthesise
    the firm's current stance on each topic in the taxonomy, and
    persist draft rows awaiting admin approval.

    Cross-tenant by design (iterates tenants via admin bypass); every
    write lands tagged with the correct tenant_id so downstream RLS
    stays intact once an admin approves a POV and it enters retrieval.
    """
    from cyrenza.db import _session_factory
    from cyrenza.security.rls import set_admin_context
    if not _session_factory:
        return
    try:
        async with _session_factory() as session:
            await set_admin_context(session)
            from cyrenza.knowledge.pov_synthesis import (
                run_global_pov_synthesis,
            )
            written = await run_global_pov_synthesis(session)
            logger.info(
                "firm_pov_synthesis_complete", rows_written=written,
            )
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning(
            "firm_pov_synthesis_failed", error=str(e)[:300],
        )


async def _purge_activity_logs(session) -> None:
    """PR5.F1 — daily retention sweep over ``activity_log``.

    Rows older than ``settings.activity_log_retention_days``:
      * ``immutable=true`` rows are moved to ``activity_log_archive``
        (so the GDPR / compliance audit trail survives) — best-effort
        via raw INSERT…SELECT then DELETE under the same session.
      * ``immutable=false`` rows are deleted outright.

    A retention of 0 disables the sweep entirely (escape hatch for
    ops who want to keep everything; not recommended in production).
    """

    from sqlalchemy import delete as sql_delete
    from sqlalchemy import text

    from cyrenza.config import get_settings
    from cyrenza.models import ActivityLogRow

    days = int(getattr(get_settings(), "activity_log_retention_days", 365) or 0)
    if days <= 0:
        return
    cutoff = datetime.now(UTC) - timedelta(days=days)

    # Move immutable rows to the archive table FIRST so the subsequent
    # DELETE doesn't lose them. Use raw SQL because the archive table
    # is intentionally not a SQLAlchemy model — it's an append-only
    # cold store the application never reads.
    archive_sql = text(
        """
        INSERT INTO activity_log_archive
            (id, tenant_id, actor_id, actor_email, action, resource_type,
             resource_id, details, immutable, created_at, archived_at)
        SELECT
            id, tenant_id, actor_id, actor_email, action, resource_type,
            resource_id, details, immutable, created_at, :archived_at
        FROM activity_log
        WHERE immutable = true
          AND created_at < :cutoff
          AND archived_at IS NULL
        """
    )
    delete_immutable_sql = text(
        """
        DELETE FROM activity_log
        WHERE immutable = true AND created_at < :cutoff
        """
    )
    archived_count = 0
    try:
        archive_result = await session.execute(
            archive_sql,
            {"cutoff": cutoff, "archived_at": datetime.now(UTC)},
        )
        archived_count = archive_result.rowcount or 0
        await session.execute(delete_immutable_sql, {"cutoff": cutoff})
    # rationale: archive table may not exist on SQLite (tests) — fail-soft
    except Exception as e:
        logger.debug("activity_log_archive_skipped", error=str(e)[:200])

    # Delete non-immutable rows outright.
    deleted_result = await session.execute(
        sql_delete(ActivityLogRow).where(
            ActivityLogRow.immutable.is_(False),
            ActivityLogRow.created_at < cutoff,
        )
    )
    deleted_count = deleted_result.rowcount or 0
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

    from sqlalchemy import delete as sql_delete

    from cyrenza.config import get_settings
    from cyrenza.models import MemoryRow

    now = datetime.now(UTC)

    # 1. Explicit TTL sweep — unconditional.
    explicit_result = await session.execute(
        sql_delete(MemoryRow).where(
            MemoryRow.expires_at.isnot(None),
            MemoryRow.expires_at < now,
        )
    )
    explicit_deleted = explicit_result.rowcount or 0

    # 2. Default-retention sweep — gated on setting.
    default_deleted = 0
    days = int(getattr(get_settings(), "memory_retention_days", 365) or 0)
    if days > 0:
        cutoff = now - timedelta(days=days)
        default_result = await session.execute(
            sql_delete(MemoryRow).where(
                MemoryRow.expires_at.is_(None),
                MemoryRow.created_at < cutoff,
            )
        )
        default_deleted = default_result.rowcount or 0

    if explicit_deleted or default_deleted:
        logger.info(
            "memory_purge_complete",
            explicit_ttl_deleted=explicit_deleted,
            default_retention_deleted=default_deleted,
            retention_days=days,
        )




# ---------------------------------------------------------------------------
# Phase 5 — memory hygiene jobs
# ---------------------------------------------------------------------------


async def _run_memory_consolidation() -> None:
    """Run global memory consolidation across all tenants. Each tenant
    with any live memories gets its own session; the driver bounds
    concurrency internally so OpenAI quotas don't spike."""
    from cyrenza.db import _session_factory
    if not _session_factory:
        return
    try:
        from cyrenza.memory.consolidation import run_global_consolidation
        summary = await run_global_consolidation(_session_factory)
        logger.info("scheduler_memory_consolidation", summary=summary)
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning("scheduler_memory_consolidation_failed", error=str(e))


async def _run_user_profile_sync() -> None:
    """Run weekly user-profile synthesis across all users with enough
    qualifying memories."""
    from cyrenza.db import _session_factory
    if not _session_factory:
        return
    try:
        from cyrenza.memory.profile import run_global_profile_sync
        summary = await run_global_profile_sync(_session_factory)
        logger.info("scheduler_user_profile_sync", summary=summary)
    # rationale: scheduler best-effort — one job's failure must not kill the tick loop
    except Exception as e:
        logger.warning("scheduler_user_profile_sync_failed", error=str(e))
