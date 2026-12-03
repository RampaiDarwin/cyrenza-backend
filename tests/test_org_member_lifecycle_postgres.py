"""Firm access changes serialize with target account cleanup under RLS."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from cyrenza.auth.middleware import AuthContext
from cyrenza.db import set_current_tenant
from cyrenza.models import UserRow
from cyrenza.routers.org import FirmUserStatusUpdate, change_user_status
from tests.test_rls_production import TENANT_A, real_db  # noqa: F401

pytestmark = pytest.mark.real_db


@pytest.mark.asyncio
async def test_status_change_waits_for_cleanup_and_cannot_reactivate_its_target(real_db):  # noqa: F811
    _, factory = real_db
    set_current_tenant(TENANT_A)
    uid = f"user-{TENANT_A}"
    async with factory() as db:
        db.add(UserRow(id="cleanup-target", tenant_id=TENANT_A, email="cleanup@example.test",
            status="active", role="user"))
        await db.commit()
    auth = AuthContext(tenant_id=TENANT_A, user_id=uid, role="owner")

    async def reactivate():
        async with factory() as db:
            with pytest.raises(HTTPException) as error:
                await change_user_status("cleanup-target", FirmUserStatusUpdate(status="active"), auth, db)
            assert error.value.status_code == 409
            await db.rollback()

    async with factory() as cleanup:
        target = await cleanup.scalar(select(UserRow).where(UserRow.id == "cleanup-target").with_for_update())
        target.status = "deletion_pending"
        target.deletion_requested_at = target.deletion_started_at = datetime.now(UTC)
        await cleanup.flush()
        pending = asyncio.create_task(reactivate())
        try:
            await asyncio.sleep(0.05)
            assert not pending.done()
            await cleanup.commit()
            await asyncio.wait_for(pending, 5)
        finally:
            if not pending.done():
                pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)
    async with factory() as db:
        target = await db.get(UserRow, "cleanup-target")
        assert target.status == "deletion_pending" and target.deletion_started_at is not None


@pytest.mark.asyncio
async def test_two_administrators_cannot_deadlock_or_use_revoked_authority(real_db):  # noqa: F811
    _, factory = real_db
    set_current_tenant(TENANT_A)
    first, second = f"user-{TENANT_A}", "other-firm-admin"
    async with factory() as db:
        (await db.get(UserRow, first)).role = "admin"
        db.add(UserRow(id=second, tenant_id=TENANT_A, email="admin@example.test", status="active", role="admin"))
        await db.commit()

    async def suspend(actor, target):
        async with factory() as db:
            try:
                await change_user_status(target, FirmUserStatusUpdate(status="suspended"),
                    AuthContext(tenant_id=TENANT_A, user_id=actor, role="admin"), db)
                return True
            except HTTPException as error:
                assert error.status_code == 403
                await db.rollback()
                return False

    outcomes = await asyncio.wait_for(asyncio.gather(suspend(first, second), suspend(second, first)), 5)
    assert sum(outcomes) == 1
    async with factory() as db:
        states = (await db.scalars(select(UserRow.status).where(UserRow.id.in_([first, second])))).all()
        assert sorted(states) == ["active", "suspended"]
