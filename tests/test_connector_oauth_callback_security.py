"""OAuth callback re-establishes tenancy and re-authorizes its initiator."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from sqlalchemy import select


async def _seed_callback_principal(db_session, *, status: str, member_role: str):
    from cyrenza.models import (
        TenantRow,
        UserRow,
        WorkspaceMemberRow,
        WorkspaceRow,
    )

    tenant = TenantRow(
        name="OAuth callback firm",
        slug=f"oauth-callback-{status}-{member_role}",
        is_active=True,
    )
    db_session.add(tenant)
    await db_session.flush()
    owner = UserRow(
        tenant_id=tenant.id,
        email=f"owner-{status}-{member_role}@example.com",
        role="owner",
        status="active",
    )
    initiator = UserRow(
        tenant_id=tenant.id,
        email=f"initiator-{status}-{member_role}@example.com",
        role="user",
        status=status,
    )
    db_session.add_all([owner, initiator])
    await db_session.flush()
    workspace = WorkspaceRow(
        tenant_id=tenant.id,
        owner_id=owner.id,
        name="Transactions",
        slug=f"transactions-{status}-{member_role}",
        is_personal=False,
        is_active=True,
    )
    db_session.add(workspace)
    await db_session.flush()
    db_session.add(
        WorkspaceMemberRow(
            tenant_id=tenant.id,
            workspace_id=workspace.id,
            user_id=initiator.id,
            role=member_role,
        )
    )
    await db_session.commit()
    return tenant, initiator, workspace


def _context(tenant, user, workspace):
    return {
        "tenant_id": tenant.id,
        "user_id": user.id,
        "connector_type": "google_drive",
        "workspace_id": workspace.id,
    }


@pytest.mark.asyncio
async def test_callback_rejects_a_suspended_initiator(
    db_session,
    monkeypatch,
):
    from cyrenza import db
    from cyrenza.connectors import oauth
    from cyrenza.routers import connectors

    tenant, user, workspace = await _seed_callback_principal(
        db_session,
        status="suspended",
        member_role="admin",
    )
    monkeypatch.setattr(db, "get_redis", lambda: object())
    monkeypatch.setattr(
        oauth,
        "validate_oauth_state",
        AsyncMock(return_value=_context(tenant, user, workspace)),
    )
    exchange = AsyncMock()
    monkeypatch.setattr(oauth, "exchange_code_for_tokens", exchange)

    with pytest.raises(HTTPException) as exc:
        await connectors.oauth_callback("code", "state", db_session)

    assert exc.value.status_code == 403
    exchange.assert_not_awaited()


@pytest.mark.asyncio
async def test_callback_rechecks_workspace_admin_authority(
    db_session,
    monkeypatch,
):
    from cyrenza import db
    from cyrenza.connectors import oauth
    from cyrenza.routers import connectors

    tenant, user, workspace = await _seed_callback_principal(
        db_session,
        status="active",
        member_role="viewer",
    )
    monkeypatch.setattr(db, "get_redis", lambda: object())
    monkeypatch.setattr(
        oauth,
        "validate_oauth_state",
        AsyncMock(return_value=_context(tenant, user, workspace)),
    )
    exchange = AsyncMock()
    monkeypatch.setattr(oauth, "exchange_code_for_tokens", exchange)

    with pytest.raises(HTTPException) as exc:
        await connectors.oauth_callback("code", "state", db_session)

    assert exc.value.status_code == 403
    exchange.assert_not_awaited()


@pytest.mark.asyncio
async def test_callback_binds_tenant_before_storing_credentials(
    db_session,
    monkeypatch,
):
    from cyrenza import db
    from cyrenza.config import get_settings
    from cyrenza.connectors import crypto, oauth
    from cyrenza.models import ConnectorConfigRow
    from cyrenza.routers import connectors

    monkeypatch.setattr(get_settings(), "google_oauth_client_id", "controlled-client")
    monkeypatch.setattr(get_settings(), "google_oauth_client_secret", "controlled-secret")

    tenant, user, workspace = await _seed_callback_principal(
        db_session,
        status="active",
        member_role="admin",
    )
    context = _context(tenant, user, workspace)
    monkeypatch.setattr(db, "get_redis", lambda: object())
    monkeypatch.setattr(
        oauth,
        "validate_oauth_state",
        AsyncMock(return_value=context),
    )
    monkeypatch.setattr(
        oauth,
        "exchange_code_for_tokens",
        AsyncMock(return_value={"access_token": "provider-token"}),
    )
    monkeypatch.setattr(
        crypto,
        "encrypt_credentials",
        lambda *_args: (b"ciphertext", b"wrapped-key", 1),
    )
    bound_tenants: list[str] = []

    async def _bind(_session, tenant_id):
        bound_tenants.append(tenant_id)

    monkeypatch.setattr(db, "bind_tenant_to_session", _bind)

    response = await connectors.oauth_callback("code", "state", db_session)

    assert response.status_code == 302
    assert bound_tenants == [tenant.id]
    connector = (await db_session.execute(
        select(ConnectorConfigRow).where(
            ConnectorConfigRow.tenant_id == tenant.id,
        )
    )).scalar_one()
    assert connector.workspace_id == workspace.id
    assert connector.created_by == user.id
