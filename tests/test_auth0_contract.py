"""Code-level Auth0 identity contract."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from sqlalchemy import select

from cyrenza.auth.auth0 import (
    PLATFORM_PERMISSION,
    Auth0JWKSCache,
    resolve_auth0_identity,
    validate_auth0_token,
)


def _b64url(value: int) -> str:
    raw = value.to_bytes((value.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


@dataclass
class _Settings:
    auth0_domain: str = "tenant.eu.auth0.com"
    auth0_audience: str = "https://api.cyrenza.com"
    auth0_identity_claim: str = "https://api.cyrenza.com/identity"
    auth0_jwks_cache_seconds: int = 300
    auth0_application_client_id: str = "workspace-client"
    auth0_platform_org_id: str = "org_cyrenza_workforce"
    auth0_platform_application_client_id: str = "workforce-client"


@pytest.fixture
def auth0_signing_material():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    numbers = private_key.public_key().public_numbers()
    jwks = {
        "keys": [{
            "kty": "RSA",
            "kid": "test-key",
            "use": "sig",
            "alg": "RS256",
            "n": _b64url(numbers.n),
            "e": _b64url(numbers.e),
        }]
    }
    return private_key, jwks


def _token(private_key, **overrides):
    now = datetime.now(UTC)
    payload = {
        "sub": "auth0|user-1",
        "org_id": "org_firm_1",
        "iss": "https://tenant.eu.auth0.com/",
        "aud": "https://api.cyrenza.com",
        "azp": "workspace-client",
        "iat": now,
        "exp": now + timedelta(minutes=5),
        "email": "analyst@example.com",
        "permissions": ["deals:read"],
    }
    payload.update(overrides)
    return jwt.encode(
        payload,
        private_key,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )


def test_valid_token_requires_and_returns_organization(auth0_signing_material):
    private_key, jwks = auth0_signing_material
    claims = validate_auth0_token(
        _token(private_key),
        settings=_Settings(),  # type: ignore[arg-type]
        jwks=jwks,
    )

    assert claims.subject == "auth0|user-1"
    assert claims.organization_id == "org_firm_1"
    assert claims.authorized_party == "workspace-client"
    assert claims.permissions == ("deals:read",)


@pytest.mark.asyncio
@pytest.mark.parametrize("method,path,allowed", [
    ("GET","/v1/users/me",True),
    ("GET","/v1/users/me/deletion-status",True),
    ("POST","/v1/users/me/cancel-deletion",True),
    ("POST","/v1/chat/completions",False),
    ("POST","/v1/workspaces",False),
    ("PUT","/v1/users/me",False),
])
async def test_pending_auth0_deletion_can_be_cancelled_without_reopening_work(
    test_client,monkeypatch,auth0_signing_material,method,path,allowed,
):
    from unittest.mock import AsyncMock

    from starlette.requests import Request

    from cyrenza.auth.auth0 import authenticate_auth0_request
    from cyrenza.models import TenantRow, UserRow, WorkspaceRow

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        db.add(TenantRow(id="deleting-auth0-firm", name="Deleting firm", slug="deleting-auth0-firm",
                         auth0_org_id="org_firm_1"))
        await db.flush()
        db.add(UserRow(id="deleting-auth0-user",tenant_id="deleting-auth0-firm",email="analyst@example.com",
            external_id="auth0|user-1",identity_provider="auth0",role="user",status="deletion_pending"))
        await db.commit()
    private_key,jwks = auth0_signing_material
    monkeypatch.setattr("cyrenza.auth.auth0.get_settings",lambda:_Settings())
    monkeypatch.setattr("cyrenza.auth.auth0._jwks_cache.get",AsyncMock(return_value=jwks))
    monkeypatch.setattr("cyrenza.db.get_identity_session_factory",lambda:factory)
    request = Request({"type":"http","method":method,"path":path,"headers":[]})
    if allowed:
        auth = await authenticate_auth0_request(_token(private_key),request)
        assert auth.user_id == "deleting-auth0-user"
    else:
        with pytest.raises(HTTPException) as denied:
            await authenticate_auth0_request(_token(private_key),request)
        assert denied.value.status_code == 403
    async with factory() as db:
        assert (await db.get(UserRow,"deleting-auth0-user")).status == "deletion_pending"
        assert await db.scalar(select(WorkspaceRow.id).where(WorkspaceRow.owner_id=="deleting-auth0-user")) is None


def test_namespaced_identity_profile_is_normalized(auth0_signing_material):
    private_key, jwks = auth0_signing_material
    claims = validate_auth0_token(
        _token(
            private_key,
            **{
                "https://api.cyrenza.com/identity": {
                    "email": " Analyst@Example.com ",
                    "email_verified": True,
                    "given_name": "  Ada ",
                    "family_name": " Lovelace ",
                    "name": " Ada   Lovelace ",
                    "picture": "https://images.example.com/ada.jpg",
                    "connection": "google-oauth2",
                },
            },
        ),
        settings=_Settings(),  # type: ignore[arg-type]
        jwks=jwks,
    )

    assert claims.email == "analyst@example.com"
    assert claims.email_verified is True
    assert claims.first_name == "Ada"
    assert claims.last_name == "Lovelace"
    assert claims.display_name == "Ada Lovelace"
    assert claims.avatar_url == "https://images.example.com/ada.jpg"
    assert claims.connection == "google-oauth2"


def test_insecure_avatar_url_is_ignored(auth0_signing_material):
    private_key, jwks = auth0_signing_material
    claims = validate_auth0_token(
        _token(private_key, picture="http://images.example.com/ada.jpg"),
        settings=_Settings(),  # type: ignore[arg-type]
        jwks=jwks,
    )

    assert claims.avatar_url == ""


def test_token_without_organization_is_rejected(auth0_signing_material):
    private_key, jwks = auth0_signing_material
    with pytest.raises(HTTPException) as exc:
        validate_auth0_token(
            _token(private_key, org_id=None),
            settings=_Settings(),  # type: ignore[arg-type]
            jwks=jwks,
        )
    assert exc.value.status_code == 401


def test_wrong_audience_is_rejected(auth0_signing_material):
    private_key, jwks = auth0_signing_material
    with pytest.raises(HTTPException):
        validate_auth0_token(
            _token(private_key, aud="https://other.example"),
            settings=_Settings(),  # type: ignore[arg-type]
            jwks=jwks,
        )


def test_token_from_unapproved_auth0_application_is_rejected(
    auth0_signing_material,
):
    private_key, jwks = auth0_signing_material
    with pytest.raises(HTTPException) as exc:
        validate_auth0_token(
            _token(private_key, azp="unapproved-client"),
            settings=_Settings(),  # type: ignore[arg-type]
            jwks=jwks,
        )
    assert exc.value.status_code == 401


def test_workforce_token_requires_separate_auth0_application(
    auth0_signing_material,
):
    private_key, jwks = auth0_signing_material
    claims = validate_auth0_token(
        _token(
            private_key,
            org_id="org_cyrenza_workforce",
            azp="workforce-client",
            permissions=[PLATFORM_PERMISSION],
        ),
        settings=_Settings(),  # type: ignore[arg-type]
        jwks=jwks,
    )
    assert claims.authorized_party == "workforce-client"

    with pytest.raises(HTTPException) as exc:
        validate_auth0_token(
            _token(
                private_key,
                org_id="org_cyrenza_workforce",
                azp="workspace-client",
                permissions=[PLATFORM_PERMISSION],
            ),
            settings=_Settings(),  # type: ignore[arg-type]
            jwks=jwks,
        )
    assert exc.value.status_code == 401


def test_platform_permission_name_is_stable():
    assert PLATFORM_PERMISSION == "cyrenza:platform:operate"


@pytest.mark.asyncio
async def test_pending_invitation_provisions_auth0_identity(
    db_session,
    auth0_signing_material,
):
    from cyrenza.db import clear_current_tenant, get_current_tenant
    from cyrenza.models import (
        InvitationRow,
        TenantRow,
        UserRow,
        WorkspaceMemberRow,
        WorkspaceRow,
    )

    tenant = TenantRow(
        name="Example Firm",
        slug="example-firm",
        auth0_org_id="org_firm_1",
    )
    db_session.add(tenant)
    await db_session.flush()
    inviter = UserRow(
        tenant_id=tenant.id,
        email="owner@example.com",
        username="owner",
        status="active",
        role="admin",
    )
    db_session.add(inviter)
    await db_session.flush()
    workspace = WorkspaceRow(
        tenant_id=tenant.id,
        name="Example Firm Workspace",
        slug="example-firm-workspace",
        owner_id=inviter.id,
    )
    db_session.add(workspace)
    await db_session.flush()
    invitation = InvitationRow(
        tenant_id=tenant.id,
        email="analyst@example.com",
        role="member",
        invited_by=inviter.id,
        token="invitation-token",
        expires_at=datetime.now(UTC) + timedelta(days=1),
    )
    db_session.add(invitation)
    await db_session.commit()

    private_key, jwks = auth0_signing_material
    claims = validate_auth0_token(
        _token(
            private_key,
            email_verified=True,
            **{
                "https://api.cyrenza.com/identity": {
                    "email": "analyst@example.com",
                    "email_verified": True,
                    "given_name": "Ada",
                    "family_name": "Lovelace",
                    "name": "Ada Lovelace",
                    "picture": "https://images.example.com/ada.jpg",
                    "connection": "google-oauth2",
                },
            },
        ),
        settings=_Settings(),  # type: ignore[arg-type]
        jwks=jwks,
    )
    user, resolved_tenant, events = await resolve_auth0_identity(
        db_session,
        claims,
    )

    assert resolved_tenant.id == tenant.id
    assert user.external_id == "auth0|user-1"
    assert user.identity_provider == "auth0"
    assert user.profile["first_name"] == "Ada"
    assert user.profile["last_name"] == "Lovelace"
    assert user.profile["avatar_url"] == "https://images.example.com/ada.jpg"
    assert invitation.status == "accepted"
    assert get_current_tenant() == tenant.id
    assert "identity.provisioned" in events
    assert "identity.profile_synced" in events
    assert "identity.personal_workspace_provisioned" in events
    assert "identity.shared_workspace_membership_provisioned" not in events
    personal_workspace = (await db_session.execute(
        select(WorkspaceRow).where(
            WorkspaceRow.tenant_id == tenant.id,
            WorkspaceRow.owner_id == user.id,
            WorkspaceRow.is_personal.is_(True),
        )
    )).scalar_one()
    assert personal_workspace.is_active is True
    membership = (await db_session.execute(
        select(WorkspaceMemberRow).where(
            WorkspaceMemberRow.workspace_id == workspace.id,
            WorkspaceMemberRow.user_id == user.id,
        )
    )).scalar_one_or_none()
    assert membership is None
    clear_current_tenant()


@pytest.mark.asyncio
async def test_uninvited_auth0_identity_is_rejected(
    db_session,
    auth0_signing_material,
):
    from cyrenza.models import TenantRow

    db_session.add(TenantRow(
        name="Example Firm",
        slug="example-firm",
        auth0_org_id="org_firm_1",
    ))
    await db_session.commit()

    private_key, jwks = auth0_signing_material
    claims = validate_auth0_token(
        _token(private_key, email_verified=True),
        settings=_Settings(),  # type: ignore[arg-type]
        jwks=jwks,
    )
    with pytest.raises(HTTPException) as exc:
        await resolve_auth0_identity(db_session, claims)

    assert exc.value.status_code == 403
    assert "not invited" in exc.value.detail


@pytest.mark.asyncio
async def test_customer_organization_cannot_resolve_to_workforce_tenant(
    db_session,
    auth0_signing_material,
):
    from cyrenza.auth.platform import PLATFORM_WORKFORCE_BOUNDARY
    from cyrenza.models import TenantRow

    db_session.add(TenantRow(
        name="Misclassified Workforce",
        slug="misclassified-workforce",
        auth0_org_id="org_firm_1",
        settings={"identity_boundary": PLATFORM_WORKFORCE_BOUNDARY},
    ))
    await db_session.commit()

    private_key, jwks = auth0_signing_material
    claims = validate_auth0_token(
        _token(private_key, email_verified=True),
        settings=_Settings(),  # type: ignore[arg-type]
        jwks=jwks,
    )
    with pytest.raises(HTTPException) as exc:
        await resolve_auth0_identity(
            db_session,
            claims,
            settings=_Settings(),  # type: ignore[arg-type]
        )
    assert exc.value.status_code == 403
    assert "boundary mismatch" in exc.value.detail


@pytest.mark.asyncio
async def test_existing_auth0_identity_reconciles_firm_workspace_membership(
    db_session,
    auth0_signing_material,
):
    from cyrenza.models import (
        TenantRow,
        UserRow,
        WorkspaceMemberRow,
        WorkspaceRow,
    )

    tenant = TenantRow(
        name="Example Firm",
        slug="example-firm",
        auth0_org_id="org_firm_1",
    )
    db_session.add(tenant)
    await db_session.flush()
    user = UserRow(
        tenant_id=tenant.id,
        email="analyst@example.com",
        username="analyst",
        external_id="auth0|user-1",
        identity_provider="auth0",
        status="active",
        role="user",
    )
    db_session.add(user)
    await db_session.flush()
    workspace = WorkspaceRow(
        tenant_id=tenant.id,
        name="Example Firm Workspace",
        slug="example-firm-workspace",
        owner_id=user.id,
    )
    db_session.add(workspace)
    await db_session.commit()

    private_key, jwks = auth0_signing_material
    claims = validate_auth0_token(
        _token(private_key, email_verified=True),
        settings=_Settings(),  # type: ignore[arg-type]
        jwks=jwks,
    )
    resolved_user, _, events = await resolve_auth0_identity(db_session, claims)

    personal_workspace = (await db_session.execute(
        select(WorkspaceRow).where(
            WorkspaceRow.tenant_id == tenant.id,
            WorkspaceRow.owner_id == resolved_user.id,
            WorkspaceRow.is_personal.is_(True),
        )
    )).scalar_one()
    assert personal_workspace.is_active is True
    membership = (await db_session.execute(
        select(WorkspaceMemberRow).where(
            WorkspaceMemberRow.workspace_id == workspace.id,
            WorkspaceMemberRow.user_id == resolved_user.id,
        )
    )).scalar_one_or_none()
    assert membership is None
    assert "identity.personal_workspace_provisioned" in events


@pytest.mark.asyncio
async def test_same_auth0_subject_cannot_belong_to_another_firm(
    db_session,
    auth0_signing_material,
):
    from cyrenza.models import TenantRow, UserRow

    firm_one = TenantRow(
        name="Firm One",
        slug="firm-one",
        auth0_org_id="org_firm_1",
    )
    firm_two = TenantRow(
        name="Firm Two",
        slug="firm-two",
        auth0_org_id="org_firm_2",
    )
    db_session.add_all([firm_one, firm_two])
    await db_session.flush()
    user_one = UserRow(
        tenant_id=firm_one.id,
        email="analyst@one.example",
        username="analyst",
        external_id="auth0|user-1",
        identity_provider="auth0",
        status="active",
    )
    db_session.add(user_one)
    await db_session.commit()

    private_key, jwks = auth0_signing_material
    claims = validate_auth0_token(
        _token(private_key, org_id="org_firm_2"),
        settings=_Settings(),  # type: ignore[arg-type]
        jwks=jwks,
    )
    with pytest.raises(HTTPException) as exc:
        await resolve_auth0_identity(db_session, claims)
    assert exc.value.status_code == 409
    assert "another firm" in str(exc.value.detail)


@pytest.mark.asyncio
async def test_jwks_cache_can_be_forced_to_refresh(monkeypatch):
    responses = [
        {"keys": [{"kid": "old-key"}]},
        {"keys": [{"kid": "new-key"}]},
    ]

    class _Response:
        def __init__(self, body):
            self._body = body

        def raise_for_status(self):
            return None

        def json(self):
            return self._body

    class _Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def get(self, _url):
            return _Response(responses.pop(0))

    monkeypatch.setattr("cyrenza.auth.auth0.httpx.AsyncClient", lambda **_kwargs: _Client())
    cache = Auth0JWKSCache()
    settings = _Settings()

    first = await cache.get(settings)  # type: ignore[arg-type]
    cached = await cache.get(settings)  # type: ignore[arg-type]
    rotated = await cache.get(settings, force_refresh=True)  # type: ignore[arg-type]

    assert first == cached
    assert first["keys"][0]["kid"] == "old-key"
    assert rotated["keys"][0]["kid"] == "new-key"
