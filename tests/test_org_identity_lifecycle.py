"""Firm invitation cancellation and ownership lifecycle."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from cyrenza.auth.middleware import AuthContext
from cyrenza.routers import org


class _Request:
    def __init__(self, body: dict):
        self._body = body

    async def json(self) -> dict:
        return self._body


@pytest.mark.asyncio
async def test_invitation_cancellation_fails_closed_when_auth0_is_unavailable(
    db_session,
    monkeypatch,
):
    from cyrenza.auth import auth0_management
    from cyrenza.models import InvitationRow, TenantRow, UserRow

    tenant = TenantRow(
        name="Example Capital",
        slug="invitation-cancel-firm",
        auth0_org_id="org_example",
    )
    db_session.add(tenant)
    await db_session.flush()
    owner = UserRow(
        tenant_id=tenant.id,
        email="owner@example.com",
        username="owner",
        role="owner",
        status="active",
    )
    db_session.add(owner)
    await db_session.flush()
    invitation = InvitationRow(
        tenant_id=tenant.id,
        email="analyst@example.com",
        role="member",
        invited_by=owner.id,
        token="cancel-ticket",
        provider_invitation_id="uinv_cancel",
        status="pending",
        expires_at=datetime.now(UTC) + timedelta(days=1),
    )
    db_session.add(invitation)
    await db_session.commit()

    async def _fail_delete(**_kwargs):
        raise HTTPException(503, "Auth0 unavailable")

    monkeypatch.setattr(
        auth0_management,
        "delete_organization_invitation",
        _fail_delete,
    )

    with pytest.raises(HTTPException) as exc:
        await org.cancel_invitation(
            invitation.id,
            AuthContext(
                user_id=owner.id,
                tenant_id=tenant.id,
                email=owner.email,
                role="owner",
            ),
            db_session,
        )

    assert exc.value.status_code == 503
    await db_session.refresh(invitation)
    assert invitation.status == "cancellation_pending"


@pytest.mark.asyncio
async def test_owner_can_transfer_firm_ownership_to_active_member(db_session):
    from cyrenza.models import (
        SecurityAuditEventRow,
        TenantRow,
        UserRow,
        WorkspaceMemberRow,
        WorkspaceRow,
    )

    tenant = TenantRow(name="Example Capital", slug="ownership-firm")
    db_session.add(tenant)
    await db_session.flush()
    owner = UserRow(
        tenant_id=tenant.id,
        email="owner@example.com",
        username="owner",
        role="owner",
        status="active",
    )
    successor = UserRow(
        tenant_id=tenant.id,
        email="successor@example.com",
        username="successor",
        role="admin",
        status="active",
    )
    db_session.add_all([owner, successor])
    await db_session.flush()
    workspace = WorkspaceRow(
        tenant_id=tenant.id,
        name="Firm Workspace",
        slug="firm",
        owner_id=owner.id,
        is_personal=False,
        is_active=True,
    )
    db_session.add(workspace)
    await db_session.flush()
    membership = WorkspaceMemberRow(
        tenant_id=tenant.id,
        workspace_id=workspace.id,
        user_id=successor.id,
        role="editor",
    )
    db_session.add(membership)
    await db_session.commit()

    result = await org.transfer_ownership(
        _Request({"target_user_id": successor.id}),  # type: ignore[arg-type]
        AuthContext(
            user_id=owner.id,
            tenant_id=tenant.id,
            email=owner.email,
            role="owner",
            credential_id="token-1",
            request_id="request-1",
        ),
        db_session,
    )

    await db_session.refresh(owner)
    await db_session.refresh(successor)
    await db_session.refresh(workspace)
    await db_session.refresh(membership)
    audit = (await db_session.execute(
        select(SecurityAuditEventRow).where(
            SecurityAuditEventRow.tenant_id == tenant.id,
            SecurityAuditEventRow.event_type
            == "identity.ownership_transferred",
        )
    )).scalar_one()

    assert result["owner_id"] == successor.id
    assert owner.role == "admin"
    assert successor.role == "owner"
    assert workspace.owner_id == successor.id
    assert membership.role == "admin"
    assert audit.resource_id == successor.id
