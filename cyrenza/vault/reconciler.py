"""Vault reconciler — Phase 7 remediation B2 + B4 + M5.

Periodic background job that reconciles Postgres and storage. Runs on a
15-minute cadence from ``cyrenza.scheduler.runner``. The reconciler is
idempotent and fail-safe: individual step failures are logged but don't
block other steps.

Sweeps performed (each returns a count):

* :func:`sweep_orphan_pending_rows` — mark abandoned reservations failed,
  preserving their identity and object location for explicit retry/cleanup.
* :func:`sweep_expired_purge_locks` — drop ``gdpr_purge_locks`` rows
  where ``lease_expires_at < now()``. Recovers from a purge process
  that crashed without releasing its lock. Implements B4's safety
  valve.

Additional implemented sweeps remove orphan Weaviate sources and requeue
recoverable ingestion rows.

Every sweep runs inside the worker's bound firm and ordinary PostgreSQL RLS.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.db_typing import affected_rows
from cyrenza.models import GdprPurgeLockRow, VaultFileRow

logger = structlog.get_logger(__name__)


@dataclass
class ReconcilerReport:
    """Aggregated result of a single reconciler run."""

    pending_rows_failed: int = 0
    expired_locks_deleted: int = 0
    orphan_vector_sources_deleted: int = 0
    ingestions_requeued: int = 0
    errors: list[str] = field(default_factory=list)

    def as_log_fields(self) -> dict:
        return {
            "pending_rows_failed": self.pending_rows_failed,
            "expired_locks_deleted": self.expired_locks_deleted,
            "orphan_vector_sources_deleted": self.orphan_vector_sources_deleted,
            "ingestions_requeued": self.ingestions_requeued,
            "errors": len(self.errors),
        }


async def sweep_orphan_pending_rows(
    db: AsyncSession, *, max_age_minutes: int = 60,
) -> int:
    """Retain stale upload reservations as failed; skip actively locked writes."""
    cutoff = datetime.now(UTC) - timedelta(minutes=max_age_minutes)
    stmt = select(VaultFileRow).where(
        VaultFileRow.status == "pending",
        VaultFileRow.created_at < cutoff,
    ).order_by(VaultFileRow.created_at).limit(100).with_for_update(skip_locked=True)
    rows = list((await db.scalars(stmt)).all())
    for row in rows:
        row.status = "failed"
        row.indexing_status = "failed"
        row.indexing_error = "Upload interrupted before processing; retry with the original source"
    await db.commit()
    if rows:
        logger.info(
            "vault_reconciler_orphan_pending_swept",
            failed=len(rows), cutoff_minutes=max_age_minutes,
        )
    return len(rows)


async def sweep_expired_purge_locks(db: AsyncSession) -> int:
    """Drop GDPR purge locks whose lease has expired.

    The acquire path sets ``lease_expires_at = now() + lease_seconds``;
    if the purge process crashes mid-way the row lingers. This sweep
    prevents a stuck lock from blocking all future uploads for the
    target user forever.

    Returns the number of expired locks removed.
    """
    now = datetime.now(UTC)
    # See sweep_orphan_pending_rows for rationale on synchronize_session=False.
    stmt = delete(GdprPurgeLockRow).where(
        GdprPurgeLockRow.lease_expires_at < now,
    ).execution_options(synchronize_session=False)
    result = await db.execute(stmt)
    await db.commit()
    deleted = affected_rows(result)
    if deleted:
        logger.info(
            "vault_reconciler_expired_locks_swept",
            deleted=deleted,
        )
    return deleted


async def sweep_orphan_vectors(
    db: AsyncSession, tenant_id: str,
) -> int:
    """Phase 7 H3: delete Weaviate chunks whose ``source_id`` no
    longer maps to a live ``VaultFileRow``.

    Runs per-tenant because the Weaviate listing is O(chunks) per
    tenant and we don't want a global sweep hammering the cluster.
    Safe on transient failure: any chunk we failed to delete this
    round gets retried on the next cadence.

    Invariant (PR9.H5): this is safe ONLY because the
    re-ingestion path is idempotent — if the Weaviate snapshot
    misses an in-flight write we delete its chunks here; the next
    ingest re-creates them with the same deterministic UUIDs. A
    future "purge orphans immediately on file delete" optimisation
    would break that recovery path. Don't tighten the timing
    without re-thinking the invariant.

    Returns the number of distinct source_ids whose chunks were
    deleted (not the chunk count — one ``delete_by_source`` call may
    remove many).
    """
    from cyrenza.rag.vector_store import get_vector_store

    store = await get_vector_store()
    # The document collection also contains Firm Intelligence artifacts.
    # Vault chunks have an empty ``source_type``; generated institutional
    # knowledge has an explicit type and must never be treated as an orphaned
    # Vault file merely because it is absent from ``vault_files``.
    vec_sources = await store.list_source_ids(tenant_id, source_type="")
    # Legacy generated artifacts predate the typed metadata. Their durable
    # namespace is still unambiguous, so exclude it fail-closed as well.
    vec_sources = {
        source_id for source_id in vec_sources
        if not source_id.startswith("artifact:")
    }
    if not vec_sources:
        return 0

    # 2026-06-11 INCIDENT FIX — the live-files select runs under FORCE
    # RLS: without the tenant context on this session it returned ZERO
    # rows, every vector source became an "orphan", and the sweep
    # deleted the tenant's ENTIRE vector corpus on each cadence
    # (live-caught: platform-wide chunk count hit 0 twice in one day
    # while Postgres still showed the files as indexed).
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        from cyrenza.db import bind_tenant_to_session
        await bind_tenant_to_session(db, tenant_id)

    stmt = select(VaultFileRow.id).where(
        VaultFileRow.tenant_id == tenant_id,
        VaultFileRow.deleted_at.is_(None),
    )
    live_ids = {row[0] for row in (await db.execute(stmt)).all()}

    # Abort-guard (defense in depth): vectors exist but ZERO live files
    # visible is overwhelmingly a context/visibility bug, not truth — a
    # real all-files-deleted tenant self-heals on a later cadence once
    # the condition is trustworthy. Skipping costs one sweep; proceeding
    # costs the corpus.
    if not live_ids:
        logger.error(
            "vault_reconciler_vector_sweep_aborted_empty_live_set",
            tenant_id=tenant_id,
            vector_sources=len(vec_sources),
        )
        return 0

    orphan_sources = vec_sources - live_ids
    deleted = 0
    for source_id in orphan_sources:
        try:
            await store.delete_by_source(source_id, tenant_id)
            deleted += 1
        # rationale: reconciler best-effort; partial reconciliation better than aborted sweep
        except Exception as e:
            logger.warning(
                "vault_reconciler_vector_delete_failed",
                tenant_id=tenant_id, source_id=source_id,
                error=str(e)[:200],
            )
    if deleted:
        logger.info(
            "vault_reconciler_orphan_vectors_swept",
            tenant_id=tenant_id, sources_deleted=deleted,
        )
    return deleted


async def run_reconciler(
    db: AsyncSession,
    *,
    pending_max_age_minutes: int = 60,
    sweep_vectors_for_tenants: list[str] | None = None,
) -> ReconcilerReport:
    """Execute every sweep once and return a consolidated report.

    Individual sweep failures are logged and captured in
    ``report.errors`` but do not interrupt subsequent sweeps — the
    reconciler should make forward progress even when a single
    component is sick.

    The orphan-vector sweep (Phase 7 H3) is tenant-scoped; pass a
    list of tenant_ids to reconcile or ``None`` to skip that sweep.
    Scheduler caller pulls every active tenant; tests pass an
    explicit short list.
    """
    report = ReconcilerReport()

    try:
        report.pending_rows_failed = await sweep_orphan_pending_rows(
            db, max_age_minutes=pending_max_age_minutes,
        )
    # rationale: reconciler best-effort; partial reconciliation better than aborted sweep
    except Exception as e:
        msg = f"sweep_orphan_pending_rows failed: {e}"
        await db.rollback()
        report.errors.append(msg)
        logger.warning("vault_reconciler_step_failed", step="pending", error=str(e))

    try:
        report.expired_locks_deleted = await sweep_expired_purge_locks(db)
    # rationale: reconciler best-effort; partial reconciliation better than aborted sweep
    except Exception as e:
        msg = f"sweep_expired_purge_locks failed: {e}"
        await db.rollback()
        report.errors.append(msg)
        logger.warning("vault_reconciler_step_failed", step="locks", error=str(e))

    # 2026-06-12 — re-fire ingestions the spawn pipeline lost (elapsed
    # retry backoff / worker died mid-flight). Before this step a single
    # provider outage parked every in-flight ingestion until app restart.
    try:
        from cyrenza.vault.ingestion_task import requeue_stuck_ingestions
        report.ingestions_requeued = await requeue_stuck_ingestions()
    # rationale: reconciler best-effort; partial reconciliation better than aborted sweep
    except Exception as e:
        msg = f"requeue_stuck_ingestions failed: {e}"
        report.errors.append(msg)
        logger.warning("vault_reconciler_step_failed", step="requeue", error=str(e))

    if sweep_vectors_for_tenants:
        for tenant_id in sweep_vectors_for_tenants:
            try:
                n = await sweep_orphan_vectors(db, tenant_id)
                report.orphan_vector_sources_deleted += n
            # rationale: reconciler best-effort; partial reconciliation better than aborted sweep
            except Exception as e:
                msg = f"sweep_orphan_vectors[{tenant_id}] failed: {e}"
                await db.rollback()
                report.errors.append(msg)
                logger.warning(
                    "vault_reconciler_step_failed",
                    step="vectors", tenant_id=tenant_id, error=str(e),
                )

    logger.info("vault_reconciler_run_complete", **report.as_log_fields())
    return report
