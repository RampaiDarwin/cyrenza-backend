"""Tenant-scoped, ownership-fenced coordination for account cleanup.

This lock coordinates deletion; it does not establish a retention policy or
authorize deletion of firm records. A lost/unknown lease stops execution.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import and_, delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.db_typing import affected_rows
from cyrenza.models import GdprPurgeLockRow, UserRow

DEFAULT_LEASE_SECONDS = 3600


class PurgeCoordinationError(HTTPException):
    """Unknown deletion state must not authorize writes or cleanup."""
    def __init__(self):
        super().__init__(503, "Account cleanup coordination is temporarily unavailable; retry shortly")


class PurgeLeaseLostError(RuntimeError):
    """This cleanup attempt no longer owns the account's lease."""


async def require_account_write_access(db: AsyncSession, user_id: str, *, tenant_id: str) -> None:
    """Fence a write transaction against cleanup's exclusive account lock.

    Shared locks allow independent writes to proceed together, while cleanup
    cannot establish its irreversible start until those transactions finish.
    Call again after commits; request-time authorization alone is insufficient.
    """
    user = await db.scalar(select(UserRow).where(
        UserRow.id == user_id, UserRow.tenant_id == tenant_id,
    ).with_for_update(read=True).execution_options(populate_existing=True))
    if user is None or user.status != "active" or user.deletion_started_at is not None:
        raise PermissionError("This account cannot create or change work")


def _now_utc() -> datetime:
    return datetime.now(UTC)


async def acquire_purge_lock(
    db: AsyncSession, user_id: str, *, tenant_id: str,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
    started_by_user_id: str | None = None, reason: str | None = None,
) -> str | None:
    """Atomically claim an absent/expired lease; return its unique owner token."""
    if not user_id or not tenant_id or lease_seconds <= 0:
        raise ValueError("Purge lease requires a user, tenant and positive duration")
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    now = _now_utc()
    token = str(uuid.uuid4())
    values = dict(user_id=user_id, tenant_id=tenant_id, owner_token=token,
                  started_at=now, lease_expires_at=now+timedelta(seconds=lease_seconds),
                  started_by_user_id=started_by_user_id, reason=reason)
    statement = insert(GdprPurgeLockRow).values(**values).on_conflict_do_update(
        index_elements=["user_id"],
        set_=values,
        where=and_(GdprPurgeLockRow.tenant_id == tenant_id,
                   GdprPurgeLockRow.lease_expires_at <= now),
    ).returning(GdprPurgeLockRow.owner_token)
    try:
        acquired = (await db.execute(statement)).scalar_one_or_none()
        await db.commit()
        return acquired
    except SQLAlchemyError as exc:
        await db.rollback()
        raise PurgeCoordinationError() from exc


async def renew_purge_lock(
    db: AsyncSession, user_id: str, *, tenant_id: str, owner_token: str,
    lease_seconds: int = DEFAULT_LEASE_SECONDS,
) -> bool:
    """Fence and extend this attempt inside its transaction, without committing work."""
    if not owner_token or lease_seconds <= 0:
        return False
    now = _now_utc()
    result = await db.execute(update(GdprPurgeLockRow).where(
        GdprPurgeLockRow.user_id == user_id,
        GdprPurgeLockRow.tenant_id == tenant_id,
        GdprPurgeLockRow.owner_token == owner_token,
        GdprPurgeLockRow.lease_expires_at > now,
    ).values(lease_expires_at=now+timedelta(seconds=lease_seconds))
      .execution_options(synchronize_session=False))
    return affected_rows(result) == 1


async def release_purge_lock(
    db: AsyncSession, user_id: str, *, tenant_id: str, owner_token: str,
) -> bool:
    """Release only this owner; caller owns commit/rollback of its transaction."""
    if not owner_token:
        return False
    result = await db.execute(delete(GdprPurgeLockRow).where(
        GdprPurgeLockRow.tenant_id == tenant_id,
        GdprPurgeLockRow.user_id == user_id,
        GdprPurgeLockRow.owner_token == owner_token,
    ).execution_options(synchronize_session=False))
    return affected_rows(result) == 1


async def is_purge_in_progress(db: AsyncSession, user_id: str, *, tenant_id: str) -> bool:
    """An active lease or started cleanup blocks uploads, including retry gaps."""
    try:
        result = await db.execute(select(GdprPurgeLockRow.user_id).where(
            GdprPurgeLockRow.tenant_id == tenant_id,
            GdprPurgeLockRow.user_id == user_id,
            GdprPurgeLockRow.lease_expires_at > _now_utc(),
        ).limit(1))
        if result.scalar_one_or_none() is not None:
            return True
        started = await db.execute(select(UserRow.id).where(
            UserRow.id == user_id, UserRow.tenant_id == tenant_id,
            UserRow.deletion_started_at.is_not(None),
        ).limit(1))
        return started.scalar_one_or_none() is not None
    # rationale: any unknown coordination state must block upload/cleanup.
    except Exception as exc:
        raise PurgeCoordinationError() from exc
