"""30-day GDPR retention proof test (Tranche 7).

Pins the invariant that :func:`check_and_run_pending_purges` purges
accounts whose deletion request is older than 30 days and leaves
younger requests alone. Regressions on this boundary would breach
GDPR commitments — this test is the regression fence.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from cyrenza.models import TenantRow, UserRow
from cyrenza.security.data_purge import (
    DELETION_RETENTION_DAYS,
    check_and_run_pending_purges,
)


async def _seed_user(
    db_session, *, user_id: str, tenant_id: str,
    status: str, deletion_requested_at: datetime | None,
) -> UserRow:
    u = UserRow(
        id=user_id,
        tenant_id=tenant_id,
        email=f"{user_id}@example.com",
        username=user_id,
        role="user",
        status=status,
        deletion_requested_at=deletion_requested_at,
    )
    db_session.add(u)
    await db_session.flush()
    return u


async def _seed_tenant(db_session, *, tenant_id: str) -> TenantRow:
    t = TenantRow(
        id=tenant_id,
        name=f"Tenant {tenant_id}",
        slug=f"slug-{tenant_id}",
    )
    db_session.add(t)
    await db_session.flush()
    return t


@pytest.mark.asyncio
async def test_retention_constant_is_30_days():
    """Pin the constant so a silent change trips the build."""
    assert DELETION_RETENTION_DAYS == 30


@pytest.mark.asyncio
async def test_29_day_old_request_survives_retention_sweep(db_session):
    """A user marked for deletion 29 days ago is still within the
    retention window and must NOT be purged."""
    now = datetime.now(timezone.utc)
    await _seed_tenant(db_session, tenant_id="t-retain")
    await _seed_user(
        db_session,
        user_id="u-29day",
        tenant_id="t-retain",
        status="deletion_pending",
        deletion_requested_at=now - timedelta(days=29),
    )
    await db_session.commit()

    # Patch the execute_data_purge to a no-op so we can assert the
    # SELECT-based decision is correct without running the full cascade.
    with patch(
        "cyrenza.security.data_purge.execute_data_purge",
        new=AsyncMock(return_value={}),
    ) as mock_purge:
        purged = await check_and_run_pending_purges(db_session)

    assert purged == 0, "29-day-old request was purged before retention window"
    assert mock_purge.call_count == 0

    # Sanity: the row is still there.
    row = (await db_session.execute(
        select(UserRow).where(UserRow.id == "u-29day")
    )).scalar_one()
    assert row.status == "deletion_pending"


@pytest.mark.asyncio
async def test_31_day_old_request_is_purged(db_session):
    """A user marked for deletion 31 days ago has passed the retention
    window and should be queued for purge."""
    now = datetime.now(timezone.utc)
    await _seed_tenant(db_session, tenant_id="t-purge")
    await _seed_user(
        db_session,
        user_id="u-31day",
        tenant_id="t-purge",
        status="deletion_pending",
        deletion_requested_at=now - timedelta(days=31),
    )
    await db_session.commit()

    with patch(
        "cyrenza.security.data_purge.execute_data_purge",
        new=AsyncMock(return_value={"user": 1}),
    ) as mock_purge:
        purged = await check_and_run_pending_purges(db_session)

    assert purged == 1
    assert mock_purge.call_count == 1
    args, kwargs = mock_purge.call_args
    # execute_data_purge(user_id, tenant_id, db)
    assert args[0] == "u-31day"
    assert args[1] == "t-purge"


@pytest.mark.asyncio
async def test_mixed_ages_only_past_retention_purged(db_session):
    """Seed both 29-day and 31-day requests; only the 31-day one
    should be purged. Boundary test of the 30-day retention rule."""
    now = datetime.now(timezone.utc)
    await _seed_tenant(db_session, tenant_id="t-mixed")
    await _seed_user(
        db_session, user_id="u-keep",
        tenant_id="t-mixed", status="deletion_pending",
        deletion_requested_at=now - timedelta(days=29),
    )
    await _seed_user(
        db_session, user_id="u-purge",
        tenant_id="t-mixed", status="deletion_pending",
        deletion_requested_at=now - timedelta(days=31),
    )
    await db_session.commit()

    with patch(
        "cyrenza.security.data_purge.execute_data_purge",
        new=AsyncMock(return_value={"user": 1}),
    ) as mock_purge:
        purged = await check_and_run_pending_purges(db_session)

    assert purged == 1
    assert mock_purge.call_count == 1
    assert mock_purge.call_args[0][0] == "u-purge"

    # The 29-day row must still exist.
    survivor = (await db_session.execute(
        select(UserRow).where(UserRow.id == "u-keep")
    )).scalar_one()
    assert survivor.status == "deletion_pending"
