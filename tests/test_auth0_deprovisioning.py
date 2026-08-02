"""Auth0 Organization deprovisioning remains fail-closed and retry-safe."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from cyrenza.auth.middleware import AuthContext
from cyrenza.routers import org


@pytest.mark.asyncio
async def test_remove_user_deactivates_locally_and_removes_auth0_membership(
    db_session,
    monkeypatch,
):
    from cyrenza.auth import auth0_management
    from cyrenza.models import TenantRow, UserRow, WorkspaceMemberRow, WorkspaceRow

    tenant = TenantRow(
        name="Example Capital",
        slug="example-capital",
        auth0_org_id="org_example",
    )
    db_session.add(tenant)
    await db_session.flush()
    admin = UserRow(
        tenant_id=tenant.id,
        email="admin@example.com",
        username="admin",
        role="admin",
        status="active",
    )
    member = UserRow(
        tenant_id=tenant.id,
        email="member@example.com",
        username="member",
        role="user",
        status="active",
        identity_provider="auth0",
        external_id="google-oauth2|member-123",
    )
    db_session.add_all([admin, member])
    await db_session.flush()
    workspace = WorkspaceRow(
        tenant_id=tenant.id,
        owner_id=admin.id,
        name="Transactions",
        slug="transactions",
        is_personal=False,
        is_active=True,
    )
    db_session.add(workspace)
    await db_session.flush()
    membership = WorkspaceMemberRow(
        tenant_id=tenant.id,
        workspace_id=workspace.id,
        user_id=member.id,
        role="editor",
    )
    db_session.add(membership)
    await db_session.commit()
    membership_id = membership.id

    calls = []

    async def _remove_member(**kwargs):
        calls.append(kwargs)

    monkeypatch.setattr(
        org,
        "get_settings",
        lambda: SimpleNamespace(auth_provider="auth0"),
    )
    monkeypatch.setattr(
        auth0_management,
        "remove_organization_member",
        _remove_member,
    )

    await org.remove_user(
        member.id,
        AuthContext(
            user_id=admin.id,
            tenant_id=tenant.id,
            email=admin.email,
            role="admin",
        ),
        db_session,
    )

    await db_session.refresh(member)
    assert member.status == "deactivated"
    assert member.profile["identity_lifecycle"]["state"] == "deprovisioned"
    assert member.profile["identity_lifecycle"]["provider_membership_removed"] is True
    assert calls == [{
        "organization_id": "org_example",
        "member_id": "google-oauth2|member-123",
    }]
    assert await db_session.get(WorkspaceMemberRow, membership_id) is None


@pytest.mark.asyncio
async def test_remove_user_remains_locally_deactivated_when_auth0_is_unavailable(
    db_session,
    monkeypatch,
):
    from fastapi import HTTPException

    from cyrenza.auth import auth0_management
    from cyrenza.models import TenantRow, UserRow

    tenant = TenantRow(
        name="Example Capital",
        slug="example-capital-failure",
        auth0_org_id="org_example",
    )
    db_session.add(tenant)
    await db_session.flush()
    admin = UserRow(
        tenant_id=tenant.id,
        email="admin@example.com",
        username="admin-failure",
        role="admin",
        status="active",
    )
    member = UserRow(
        tenant_id=tenant.id,
        email="member@example.com",
        username="member-failure",
        role="user",
        status="active",
        identity_provider="auth0",
        external_id="google-oauth2|member-456",
    )
    db_session.add_all([admin, member])
    await db_session.commit()

    async def _remove_member(**_kwargs):
        raise HTTPException(503, "Auth0 unavailable")

    monkeypatch.setattr(
        org,
        "get_settings",
        lambda: SimpleNamespace(auth_provider="auth0"),
    )
    monkeypatch.setattr(
        auth0_management,
        "remove_organization_member",
        _remove_member,
    )

    with pytest.raises(HTTPException) as exc:
        await org.remove_user(
            member.id,
            AuthContext(
                user_id=admin.id,
                tenant_id=tenant.id,
                email=admin.email,
                role="admin",
            ),
            db_session,
        )

    assert exc.value.status_code == 503
    await db_session.refresh(member)
    assert member.status == "deactivated"
    assert (
        member.profile["identity_lifecycle"]["state"]
        == "provider_removal_pending"
    )
