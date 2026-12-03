"""Governed firm provisioning across Auth0 and Cyrenza."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from cyrenza.auth.auth0_management import (
    Auth0Invitation,
    Auth0Organization,
    Auth0OrganizationDiscoveryDomain,
)
from cyrenza.auth.middleware import AuthContext
from cyrenza.routers.platform import tenants


def _operator() -> AuthContext:
    return AuthContext(
        user_id="platform-user",
        tenant_id="cyrenza-workforce",
        email="operator@cyrenza.com",
        role="operator",
        principal_type="platform_operator",
        credential_id="token-1",
        request_id="request-1",
    )


def _request(**overrides) -> tenants.FirmProvisionRequest:
    values = {
        "name": "Example Capital",
        "slug": "example-capital",
        "owner_email": "owner@example.com",
        "owner_first_name": "Ada",
        "owner_last_name": "Lovelace",
        "plan": "enterprise",
        "logo_url": "https://assets.example.com/logo.png",
        "connection_ids": ["con_google"],
        "discovery_domains": ["example.com"],
        "mfa_owner": "identity_provider",
    }
    values.update(overrides)
    return tenants.FirmProvisionRequest(**values)


@pytest.mark.asyncio
async def test_platform_operator_provisions_firm_and_first_owner(
    db_session,
    monkeypatch,
):
    from cyrenza.auth import auth0_management
    from cyrenza.models import (
        InvitationRow,
        SecurityAuditEventRow,
        TenantRow,
        UserRow,
        WorkspaceRow,
    )

    calls: list[tuple[str, dict]] = []

    async def _create_organization(**kwargs):
        calls.append(("organization.create", kwargs))
        return Auth0Organization(
            organization_id="org_example",
            name=kwargs["name"],
            display_name=kwargs["display_name"],
        )

    async def _create_invitation(**kwargs):
        calls.append(("invitation.create", kwargs))
        return Auth0Invitation(
            invitation_id="uinv_owner",
            ticket_id="owner-ticket",
            invitation_url="https://cyrenza-dev.us.auth0.com/invite",
        )

    async def _create_discovery_domain(**kwargs):
        calls.append(("discovery_domain.create", kwargs))
        return Auth0OrganizationDiscoveryDomain(
            discovery_domain_id="ord_example",
            domain=kwargs["domain"],
            status="pending",
            verification_host="_auth0.example.com",
            verification_txt="auth0-domain-verification=token",
            use_for_organization_discovery=True,
        )

    monkeypatch.setattr(
        tenants,
        "get_settings",
        lambda: SimpleNamespace(
            auth_provider="auth0",
            auth0_organization_connection_ids="",
        ),
    )
    monkeypatch.setattr(
        auth0_management,
        "create_organization",
        _create_organization,
    )
    monkeypatch.setattr(
        auth0_management,
        "create_organization_discovery_domain",
        _create_discovery_domain,
    )
    monkeypatch.setattr(
        auth0_management,
        "create_organization_invitation",
        _create_invitation,
    )

    result = await tenants.provision_tenant(
        _request(),
        _operator(),
        db_session,
    )

    tenant = await db_session.get(TenantRow, result["tenant_id"])
    owner = await db_session.get(UserRow, result["owner"]["user_id"])
    workspace = await db_session.get(WorkspaceRow, result["workspace_id"])
    invitation = (await db_session.execute(
        select(InvitationRow).where(
            InvitationRow.tenant_id == tenant.id,
            InvitationRow.email == "owner@example.com",
        )
    )).scalar_one()
    audit = (await db_session.execute(
        select(SecurityAuditEventRow).where(
            SecurityAuditEventRow.tenant_id == tenant.id,
            SecurityAuditEventRow.event_type == "firm.provisioned",
        )
    )).scalar_one()

    assert tenant.auth0_org_id == "org_example"
    assert tenant.settings["identity"]["membership_mode"] == "invitation_only"
    assert tenant.settings["identity"]["mfa_owner"] == "identity_provider"
    assert tenant.settings["identity"]["discovery_domains"][0]["domain"] == (
        "example.com"
    )
    assert result["discovery_domains"][0]["status"] == "pending"
    assert owner.status == "pending"
    assert owner.role == "owner"
    assert workspace.owner_id == owner.id
    assert workspace.is_personal is False
    assert invitation.provider_invitation_id == "uinv_owner"
    assert invitation.invited_by == owner.id
    assert audit.principal_type == "platform_operator"
    assert [call[0] for call in calls] == [
        "organization.create",
        "discovery_domain.create",
        "invitation.create",
    ]
    assert calls[0][1]["connection_ids"] == ("con_google",)
    assert calls[0][1]["mfa_owner"] == "identity_provider"
    assert calls[1][1]["domain"] == "example.com"


@pytest.mark.asyncio
async def test_first_owner_invitation_activates_authoritative_owner(
    db_session,
    monkeypatch,
):
    from cyrenza.auth import auth0_management
    from cyrenza.auth.auth0 import Auth0Claims, resolve_auth0_identity
    from cyrenza.models import (
        InvitationRow,
        UserRow,
        WorkspaceMemberRow,
        WorkspaceRow,
    )

    async def _create_organization(**kwargs):
        return Auth0Organization(
            organization_id="org_owner_activation",
            name=kwargs["name"],
            display_name=kwargs["display_name"],
        )

    async def _create_invitation(**_kwargs):
        return Auth0Invitation(
            invitation_id="uinv_owner_activation",
            ticket_id="owner-activation-ticket",
            invitation_url="https://cyrenza-dev.us.auth0.com/invite",
        )

    async def _create_discovery_domain(**kwargs):
        return Auth0OrganizationDiscoveryDomain(
            discovery_domain_id="ord_owner_activation",
            domain=kwargs["domain"],
            status="pending",
            verification_host="_auth0.example.com",
            verification_txt="auth0-domain-verification=token",
            use_for_organization_discovery=True,
        )

    monkeypatch.setattr(
        tenants,
        "get_settings",
        lambda: SimpleNamespace(
            auth_provider="auth0",
            auth0_organization_connection_ids="con_google",
        ),
    )
    monkeypatch.setattr(
        auth0_management,
        "create_organization",
        _create_organization,
    )
    monkeypatch.setattr(
        auth0_management,
        "create_organization_discovery_domain",
        _create_discovery_domain,
    )
    monkeypatch.setattr(
        auth0_management,
        "create_organization_invitation",
        _create_invitation,
    )

    provisioned = await tenants.provision_tenant(
        _request(connection_ids=[]),
        _operator(),
        db_session,
    )
    owner_id = provisioned["owner"]["user_id"]
    claims = Auth0Claims(
        subject="google-oauth2|owner-123",
        organization_id="org_owner_activation",
        authorized_party="workspace-client",
        email="owner@example.com",
        email_verified=True,
        first_name="Ada",
        last_name="Lovelace",
        display_name="Ada Lovelace",
        avatar_url="https://images.example.com/ada.jpg",
        connection="google-oauth2",
        permissions=(),
        token_id="login-token-1",
    )

    owner, tenant, events = await resolve_auth0_identity(db_session, claims)

    invitation = (await db_session.execute(
        select(InvitationRow).where(
            InvitationRow.tenant_id == tenant.id,
            InvitationRow.email == "owner@example.com",
        )
    )).scalar_one()
    workspace = (await db_session.execute(
        select(WorkspaceRow).where(
            WorkspaceRow.tenant_id == tenant.id,
            WorkspaceRow.is_personal.is_(False),
        )
    )).scalar_one()
    personal_workspace = (await db_session.execute(
        select(WorkspaceRow).where(
            WorkspaceRow.tenant_id == tenant.id,
            WorkspaceRow.owner_id == owner.id,
            WorkspaceRow.is_personal.is_(True),
        )
    )).scalar_one()
    membership = (await db_session.execute(
        select(WorkspaceMemberRow).where(
            WorkspaceMemberRow.workspace_id == workspace.id,
            WorkspaceMemberRow.user_id == owner.id,
        )
    )).scalar_one_or_none()

    assert owner.id == owner_id
    assert owner.status == "active"
    assert owner.role == "owner"
    assert owner.external_id == "google-oauth2|owner-123"
    assert invitation.status == "accepted"
    assert membership is None
    assert personal_workspace.is_active is True
    assert "identity.provisioned" in events
    assert "identity.personal_workspace_provisioned" in events
    assert "identity.shared_workspace_membership_provisioned" not in events
    assert await db_session.get(UserRow, owner_id) is owner


@pytest.mark.asyncio
async def test_provider_failure_rolls_back_local_firm_and_auth0_org(
    db_session,
    monkeypatch,
):
    from cyrenza.auth import auth0_management
    from cyrenza.models import TenantRow

    deleted: list[str] = []

    async def _create_organization(**kwargs):
        return Auth0Organization(
            organization_id="org_rollback",
            name=kwargs["name"],
            display_name=kwargs["display_name"],
        )

    async def _fail_invitation(**_kwargs):
        raise HTTPException(503, "Invitation unavailable")

    async def _create_discovery_domain(**kwargs):
        return Auth0OrganizationDiscoveryDomain(
            discovery_domain_id="ord_rollback",
            domain=kwargs["domain"],
            status="pending",
            verification_host="_auth0.example.com",
            verification_txt="auth0-domain-verification=token",
            use_for_organization_discovery=True,
        )

    async def _delete_organization(*, organization_id):
        deleted.append(organization_id)

    monkeypatch.setattr(
        tenants,
        "get_settings",
        lambda: SimpleNamespace(
            auth_provider="auth0",
            auth0_organization_connection_ids="con_google",
        ),
    )
    monkeypatch.setattr(
        auth0_management,
        "create_organization",
        _create_organization,
    )
    monkeypatch.setattr(
        auth0_management,
        "create_organization_discovery_domain",
        _create_discovery_domain,
    )
    monkeypatch.setattr(
        auth0_management,
        "create_organization_invitation",
        _fail_invitation,
    )
    monkeypatch.setattr(
        auth0_management,
        "delete_organization",
        _delete_organization,
    )

    with pytest.raises(HTTPException) as exc:
        await tenants.provision_tenant(
            _request(connection_ids=[]),
            _operator(),
            db_session,
        )

    assert exc.value.status_code == 503
    assert deleted == ["org_rollback"]
    assert (await db_session.execute(select(TenantRow))).scalars().all() == []


@pytest.mark.asyncio
async def test_duplicate_slug_is_rejected_before_auth0_mutation(
    db_session,
    monkeypatch,
):
    from cyrenza.auth import auth0_management
    from cyrenza.models import TenantRow

    db_session.add(TenantRow(
        name="Existing Firm",
        slug="example-capital",
        auth0_org_id="org_existing",
    ))
    await db_session.commit()

    called = False

    async def _create_organization(**_kwargs):
        nonlocal called
        called = True

    monkeypatch.setattr(
        tenants,
        "get_settings",
        lambda: SimpleNamespace(
            auth_provider="auth0",
            auth0_organization_connection_ids="con_google",
        ),
    )
    monkeypatch.setattr(
        auth0_management,
        "create_organization",
        _create_organization,
    )

    with pytest.raises(HTTPException) as exc:
        await tenants.provision_tenant(
            _request(),
            _operator(),
            db_session,
        )

    assert exc.value.status_code == 409
    assert called is False


@pytest.mark.parametrize(
    "domains",
    [
        ["https://example.com"],
        ["*.example.com"],
        ["localhost"],
        ["example.com", "EXAMPLE.COM."],
        ["127.0.0.1"],
    ],
)
def test_discovery_domains_reject_unsafe_or_duplicate_values(domains):
    with pytest.raises(HTTPException) as exc:
        tenants._validated_discovery_domains(domains)

    assert exc.value.status_code == 400
