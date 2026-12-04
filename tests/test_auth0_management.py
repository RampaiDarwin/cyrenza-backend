"""Auth0 Management API boundary for governed firm invitations."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from cyrenza.auth import auth0_management


class _Response:
    def __init__(self, status_code: int, payload: dict | None = None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload


class _Client:
    calls: list[tuple[str, str, dict]] = []

    def __init__(self, **_kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def post(self, url, **kwargs):
        self.calls.append(("POST", url, kwargs))
        if url.endswith("/oauth/token"):
            return _Response(200, {"access_token": "management-token", "expires_in": 3600})
        if url.endswith("/api/v2/organizations"):
            body = kwargs["json"]
            return _Response(201, {
                "id": "org_123",
                "name": body["name"],
                "display_name": body["display_name"],
            })
        if url.endswith("/discovery-domains"):
            body = kwargs["json"]
            return _Response(201, {
                "id": "ord_123",
                "domain": body["domain"],
                "status": body["status"],
                "verification_host": "_auth0.example.com",
                "verification_txt": "auth0-domain-verification=token",
                "use_for_organization_discovery": True,
            })
        return _Response(200, {
            "id": "uinv_123",
            "ticket_id": "ticket_123",
            "invitation_url": "https://login.example.com/invitation",
        })

    async def delete(self, url, **kwargs):
        self.calls.append(("DELETE", url, kwargs))
        return _Response(204)

    async def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return _Response(204)


@pytest.fixture(autouse=True)
def _configured_management_client(monkeypatch):
    _Client.calls = []
    auth0_management._token = ""
    auth0_management._token_expires_at = 0.0
    monkeypatch.setattr(
        auth0_management,
        "get_settings",
        lambda: SimpleNamespace(
            auth0_domain="tenant.eu.auth0.com",
            auth0_management_client_id="m2m-client",
            auth0_management_client_secret="m2m-secret",
            auth0_application_client_id="workspace-client",
        ),
    )
    monkeypatch.setattr(auth0_management.httpx, "AsyncClient", _Client)


@pytest.mark.asyncio
async def test_create_invitation_uses_server_side_management_credentials():
    result = await auth0_management.create_organization_invitation(
        organization_id="org_firm",
        inviter_name="Firm Administrator",
        invitee_email="analyst@example.com",
        role="member",
    )

    assert result.invitation_id == "uinv_123"
    assert result.ticket_id == "ticket_123"
    token_call, invitation_call = _Client.calls
    assert token_call[1] == "https://tenant.eu.auth0.com/oauth/token"
    assert token_call[2]["json"]["client_secret"] == "m2m-secret"
    assert invitation_call[1].endswith("/organizations/org_firm/invitations")
    assert invitation_call[2]["json"] == {
        "inviter": {"name": "Firm Administrator"},
        "invitee": {"email": "analyst@example.com"},
        "client_id": "workspace-client",
        "app_metadata": {"cyrenza_role": "member"},
        "ttl_sec": 604800,
        "send_invitation_email": True,
    }


@pytest.mark.asyncio
async def test_delete_invitation_uses_provider_invitation_id():
    await auth0_management.delete_organization_invitation(
        organization_id="org_firm",
        invitation_id="uinv_123",
    )

    assert _Client.calls[-1][0] == "DELETE"
    assert _Client.calls[-1][1].endswith(
        "/organizations/org_firm/invitations/uinv_123"
    )


@pytest.mark.asyncio
async def test_create_organization_is_invitation_only():
    result = await auth0_management.create_organization(
        name="example-capital",
        display_name="Example Capital",
        connection_ids=("con_google", "con_enterprise"),
        mfa_owner="identity_provider",
        logo_url="https://assets.example.com/logo.png",
    )

    assert result.organization_id == "org_123"
    _, url, kwargs = _Client.calls[-1]
    assert url.endswith("/api/v2/organizations")
    assert kwargs["json"] == {
        "name": "example-capital",
        "display_name": "Example Capital",
        "enabled_connections": [
            {
                "connection_id": "con_google",
                "assign_membership_on_login": False,
                "show_as_button": True,
            },
            {
                "connection_id": "con_enterprise",
                "assign_membership_on_login": False,
                "show_as_button": True,
            },
        ],
        "metadata": {
            "provisioned_by": "cyrenza",
            "mfa_owner": "identity_provider",
        },
        "branding": {"logo_url": "https://assets.example.com/logo.png"},
    }


@pytest.mark.asyncio
async def test_create_organization_rejects_unknown_mfa_owner():
    with pytest.raises(ValueError, match="MFA owner"):
        await auth0_management.create_organization(
            name="example-capital",
            display_name="Example Capital",
            connection_ids=("con_google",),
            mfa_owner="always",  # type: ignore[arg-type]
        )


@pytest.mark.asyncio
async def test_delete_organization_is_idempotent():
    await auth0_management.delete_organization(organization_id="org_123")

    assert _Client.calls[-1][0] == "DELETE"
    assert _Client.calls[-1][1].endswith("/api/v2/organizations/org_123")


@pytest.mark.asyncio
async def test_create_discovery_domain_requires_dns_verification():
    result = await auth0_management.create_organization_discovery_domain(
        organization_id="org_123",
        domain="example.com",
    )

    assert result.discovery_domain_id == "ord_123"
    assert result.status == "pending"
    _, url, kwargs = _Client.calls[-1]
    assert url.endswith("/organizations/org_123/discovery-domains")
    assert kwargs["json"] == {
        "domain": "example.com",
        "status": "pending",
        "use_for_organization_discovery": True,
    }
    assert result.verification_host == "_auth0.example.com"
    assert result.verification_txt == "auth0-domain-verification=token"


@pytest.mark.asyncio
async def test_remove_member_preserves_global_identity():
    await auth0_management.remove_organization_member(
        organization_id="org_firm",
        member_id="google-oauth2|member-123",
    )

    method, url, kwargs = _Client.calls[-1]
    assert method == "DELETE"
    assert url.endswith("/organizations/org_firm/members")
    assert kwargs["json"] == {"members": ["google-oauth2|member-123"]}


@pytest.mark.asyncio
async def test_management_client_fails_closed_when_credentials_are_missing(monkeypatch):
    monkeypatch.setattr(
        auth0_management,
        "get_settings",
        lambda: SimpleNamespace(
            auth0_domain="tenant.eu.auth0.com",
            auth0_management_client_id="",
            auth0_management_client_secret="",
            auth0_application_client_id="",
        ),
    )

    with pytest.raises(HTTPException) as exc:
        await auth0_management.create_organization_invitation(
            organization_id="org_firm",
            inviter_name="Firm Administrator",
            invitee_email="analyst@example.com",
            role="member",
        )

    assert exc.value.status_code == 503
