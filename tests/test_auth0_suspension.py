"""Firm suspension is immediate, reversible, and distinct from removal."""

from __future__ import annotations

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from cyrenza.auth.middleware import AuthContext
from cyrenza.routers import org


class _Request:
    def __init__(self, status: str):
        self.status = status

    async def json(self):
        return {"status": self.status}


@pytest.mark.asyncio
async def test_admin_suspends_and_reactivates_member(db_session):
    from cyrenza.models import SecurityAuditEventRow, TenantRow, UserRow

    tenant = TenantRow(name="Example Capital", slug="suspension-example")
    db_session.add(tenant)
    await db_session.flush()
    admin = UserRow(
        tenant_id=tenant.id,
        email="admin@example.com",
        role="admin",
        status="active",
    )
    member = UserRow(
        tenant_id=tenant.id,
        email="member@example.com",
        role="user",
        status="active",
        identity_provider="auth0",
        external_id="google-oauth2|member",
    )
    db_session.add_all([admin, member])
    await db_session.commit()
    auth = AuthContext(
        user_id=admin.id,
        tenant_id=tenant.id,
        email=admin.email,
        role="admin",
    )

    suspended = await org.change_user_status(
        member.id,
        _Request("suspended"),
        auth,
        db_session,
    )
    await db_session.refresh(member)
    assert suspended["status"] == "suspended"
    assert member.status == "suspended"
    assert member.external_id == "google-oauth2|member"

    reactivated = await org.change_user_status(
        member.id,
        _Request("active"),
        auth,
        db_session,
    )
    await db_session.refresh(member)
    events = (await db_session.execute(
        select(SecurityAuditEventRow.event_type).where(
            SecurityAuditEventRow.resource_id == member.id,
        )
    )).scalars().all()
    assert reactivated["status"] == "active"
    assert member.status == "active"
    assert events == ["identity.suspended", "identity.reactivated"]


@pytest.mark.asyncio
async def test_admin_cannot_suspend_owner_or_self(db_session):
    from cyrenza.models import TenantRow, UserRow

    tenant = TenantRow(name="Example Capital", slug="suspension-guards")
    db_session.add(tenant)
    await db_session.flush()
    owner = UserRow(
        tenant_id=tenant.id,
        email="owner@example.com",
        role="owner",
        status="active",
    )
    admin = UserRow(
        tenant_id=tenant.id,
        email="admin@example.com",
        role="admin",
        status="active",
    )
    db_session.add_all([owner, admin])
    await db_session.commit()
    admin_auth = AuthContext(
        user_id=admin.id,
        tenant_id=tenant.id,
        email=admin.email,
        role="admin",
    )

    with pytest.raises(HTTPException) as owner_exc:
        await org.change_user_status(
            owner.id,
            _Request("suspended"),
            admin_auth,
            db_session,
        )
    assert owner_exc.value.status_code == 400

    with pytest.raises(HTTPException) as self_exc:
        await org.change_user_status(
            admin.id,
            _Request("suspended"),
            admin_auth,
            db_session,
        )
    assert self_exc.value.status_code == 400
