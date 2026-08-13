"""GDPR purge lock — Phase 7 remediation B4.

A GDPR purge deletes every trace of a user: vault files, artifacts,
messages, memories, audit-log PII. Pre-remediation there was no barrier
against a concurrent upload racing the purge: purge reads the user's
vault rows at T0, a background agent uploads a new file at T0.5, purge
deletes at T1 — the new file survives the purge.

This module plugs that hole:

* :func:`acquire_purge_lock` — idempotent single-writer lock keyed on
  ``user_id``. Uses the ``gdpr_purge_locks`` table (one row per active
  purge) so the lock is durable across process crashes. Returns
  ``True`` if this caller now owns the lock.
* :func:`release_purge_lock` — always-succeeds release by ``user_id``.
* :func:`is_purge_in_progress` — read-side check used by the upload
  endpoints to short-circuit with HTTP 423 Locked when an active lock
  exists.
* ``lease_expires_at`` — if the purge process dies without calling
  release, the vault reconciler
  (:func:`cyrenza.vault.reconciler.sweep_expired_purge_locks`) reaps
  the stuck lock so the user isn't permanently blocked from uploads.

The lock table uses ``user_id`` as PK so the ``INSERT ... ON CONFLICT
DO NOTHING`` approach below behaves correctly across concurrent
callers.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.db_typing import affected_rows
from cyrenza.models import GdprPurgeLockRow

logger = structlog.get_logger(__name__)


def _now_utc() -> datetime:
    return datetime.now(UTC)


def _as_utc_aware(dt: datetime) -> datetime:
    """Make *dt* timezone-aware (treat naive as UTC).

    SQLite loses timezone info on write; Postgres preserves it. Every
    comparison with ``datetime.now(timezone.utc)`` needs both sides on
    the same footing.
    """
    if dt is None:
        return dt
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


# Default lease: 1 hour. A real GDPR purge completes in seconds-to-minutes
# for a typical user's data; one hour is the far-tail scenario (huge
# tenant, big vault). The reconciler will reap this on a 15-min cadence.
DEFAULT_LEASE_SECONDS: int = 3600


async def acquire_purge_lock(
    db: AsyncSession,
    user_id: str,
    *,
    tenant_id: str,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
    started_by_user_id: str | None = None,
    reason: str | None = None,
) -> bool:
    """Try to acquire the purge lock for *user_id*.

    Returns ``True`` iff this caller now holds the lock. Returns
    ``False`` when another purge is already in progress (lock row
    exists AND lease has not expired).

    Implementation notes:

    * Uses a portable pattern that works on both SQLite (tests) and
      PostgreSQL (prod). We select-then-insert within one transaction;
      the ``user_id`` primary key makes the insert atomic — two
      concurrent acquirers can't both succeed.
    * On expired lease: we delete the stale row and insert a fresh
      one. This path is how the reconciler-recovered case completes
      without operator intervention.
    """
    now = _now_utc()
    lease_expires = now + timedelta(seconds=lease_seconds)

    existing = (await db.execute(
        select(GdprPurgeLockRow).where(
            GdprPurgeLockRow.tenant_id == tenant_id,
            GdprPurgeLockRow.user_id == user_id,
        )
    )).scalar_one_or_none()
    if existing is not None:
        if _as_utc_aware(existing.lease_expires_at) > now:
            # Held by another active purge.
            return False
        # Stale lease — reclaim.
        await db.delete(existing)
        await db.flush()

    row = GdprPurgeLockRow(
        user_id=user_id,
        tenant_id=tenant_id,
        started_at=now,
        lease_expires_at=lease_expires,
        started_by_user_id=started_by_user_id,
        reason=reason,
    )
    db.add(row)
    try:
        await db.commit()
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception:
        # A concurrent acquirer beat us to the PK. Roll back and report
        # non-acquisition.
        await db.rollback()
        logger.debug(
            "purge_lock_insert_conflict",
            user_id=user_id,
        )
        return False

    logger.info(
        "purge_lock_acquired",
        user_id=user_id,
        lease_expires_at=lease_expires.isoformat(),
    )
    return True


async def release_purge_lock(
    db: AsyncSession, user_id: str, *, tenant_id: str,
) -> None:
    """Release the purge lock for *user_id*.

    Always succeeds — idempotent over repeated calls and tolerates
    a non-existent lock (e.g. lease already reaped by the
    reconciler).
    """
    stmt = delete(GdprPurgeLockRow).where(
        GdprPurgeLockRow.tenant_id == tenant_id,
        GdprPurgeLockRow.user_id == user_id,
    )
    result = await db.execute(stmt)
    await db.commit()
    if affected_rows(result):
        logger.info("purge_lock_released", user_id=user_id)


async def is_purge_in_progress(
    db: AsyncSession, user_id: str, *, tenant_id: str,
) -> bool:
    """True iff an unexpired purge lock exists for *user_id*.

    The read path on upload endpoints consults this before touching
    storage or DB. Returns False on DB errors (fail-open on the
    read-only check — a stuck DB shouldn't block uploads).
    """
    try:
        stmt = (
            select(GdprPurgeLockRow)
            .where(
                GdprPurgeLockRow.tenant_id == tenant_id,
                GdprPurgeLockRow.user_id == user_id,
            )
            .limit(1)
        )
        row = (await db.execute(stmt)).scalar_one_or_none()
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception as e:
        logger.warning("purge_lock_read_failed", user_id=user_id, error=str(e))
        return False

    if row is None:
        return False
    return _as_utc_aware(row.lease_expires_at) > _now_utc()
