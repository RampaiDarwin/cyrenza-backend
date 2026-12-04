"""Narrow Auth0 Management API client for Organization identity lifecycle."""

from __future__ import annotations

from dataclasses import dataclass
from time import monotonic
from typing import Literal
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException

from cyrenza.config import get_settings

REQUIRED_MANAGEMENT_SCOPES = frozenset({
    "create:organizations",
    "create:organization_connections",
    "create:organization_discovery_domains",
    "delete:organizations",
    "create:organization_invitations",
    "delete:organization_invitations",
    "delete:organization_members",
})

MfaOwner = Literal["identity_provider", "auth0"]


@dataclass(frozen=True)
class Auth0Invitation:
    invitation_id: str
    ticket_id: str
    invitation_url: str


@dataclass(frozen=True)
class Auth0Organization:
    organization_id: str
    name: str
    display_name: str


@dataclass(frozen=True)
class Auth0OrganizationDiscoveryDomain:
    discovery_domain_id: str
    domain: str
    status: str
    verification_host: str
    verification_txt: str
    use_for_organization_discovery: bool


_token: str = ""
_token_expires_at: float = 0.0


def _issuer_origin(domain: str) -> str:
    value = domain.strip().rstrip("/")
    if not value:
        raise HTTPException(503, "Auth0 Management API is not configured")
    if "://" not in value:
        value = f"https://{value}"
    parsed = urlparse(value)
    if parsed.scheme != "https" or not parsed.hostname or parsed.path not in ("", "/"):
        raise HTTPException(503, "Auth0 Management API domain is invalid")
    return f"https://{parsed.hostname}"


def _management_config() -> tuple[str, str, str, str]:
    settings = get_settings()
    origin = _issuer_origin(settings.auth0_domain)
    values = (
        origin,
        settings.auth0_management_client_id.strip(),
        settings.auth0_management_client_secret.strip(),
        settings.auth0_application_client_id.strip(),
    )
    if not all(values):
        raise HTTPException(503, "Auth0 Management API is not configured")
    return values


async def _management_token() -> str:
    global _token, _token_expires_at

    if _token and monotonic() < _token_expires_at:
        return _token

    origin, client_id, client_secret, _ = _management_config()
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            f"{origin}/oauth/token",
            json={
                "client_id": client_id,
                "client_secret": client_secret,
                "audience": f"{origin}/api/v2/",
                "grant_type": "client_credentials",
            },
        )
    if response.status_code != 200:
        raise HTTPException(503, "Auth0 invitation service is unavailable")

    payload = response.json()
    token = str(payload.get("access_token") or "")
    if not token:
        raise HTTPException(503, "Auth0 invitation service returned no access token")
    expires_in = max(60, int(payload.get("expires_in") or 3600))
    _token = token
    _token_expires_at = monotonic() + expires_in - min(60, expires_in // 4)
    return token


async def create_organization_invitation(
    *,
    organization_id: str,
    inviter_name: str,
    invitee_email: str,
    role: str,
    ttl_seconds: int = 604800,
) -> Auth0Invitation:
    origin, _, _, application_client_id = _management_config()
    token = await _management_token()
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            f"{origin}/api/v2/organizations/{organization_id}/invitations",
            headers={"authorization": f"Bearer {token}"},
            json={
                "inviter": {"name": inviter_name},
                "invitee": {"email": invitee_email},
                "client_id": application_client_id,
                "app_metadata": {"cyrenza_role": role},
                "ttl_sec": ttl_seconds,
                "send_invitation_email": True,
            },
        )
    if response.status_code not in (200, 201):
        raise HTTPException(503, "Auth0 could not create the Organization invitation")

    payload = response.json()
    invitation_id = str(payload.get("id") or "")
    ticket_id = str(payload.get("ticket_id") or "")
    invitation_url = str(payload.get("invitation_url") or "")
    if not invitation_id or not ticket_id:
        raise HTTPException(503, "Auth0 returned an incomplete Organization invitation")
    return Auth0Invitation(
        invitation_id=invitation_id,
        ticket_id=ticket_id,
        invitation_url=invitation_url,
    )


async def create_organization(
    *,
    name: str,
    display_name: str,
    connection_ids: tuple[str, ...],
    mfa_owner: MfaOwner,
    logo_url: str | None = None,
) -> Auth0Organization:
    """Create one invitation-only customer Organization."""
    if mfa_owner not in {"identity_provider", "auth0"}:
        raise ValueError("Unsupported Organization MFA owner")
    origin, _, _, _ = _management_config()
    token = await _management_token()
    body: dict = {
        "name": name,
        "display_name": display_name,
        "enabled_connections": [
            {
                "connection_id": connection_id,
                "assign_membership_on_login": False,
                "show_as_button": True,
            }
            for connection_id in connection_ids
        ],
        "metadata": {
            "provisioned_by": "cyrenza",
            "mfa_owner": mfa_owner,
        },
    }
    if logo_url:
        body["branding"] = {"logo_url": logo_url}

    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            f"{origin}/api/v2/organizations",
            headers={"authorization": f"Bearer {token}"},
            json=body,
        )
    if response.status_code != 201:
        raise HTTPException(503, "Auth0 could not create the firm Organization")

    payload = response.json()
    organization_id = str(payload.get("id") or "")
    organization_name = str(payload.get("name") or "")
    if not organization_id or organization_name != name:
        if organization_id:
            try:
                await delete_organization(organization_id=organization_id)
            except HTTPException:
                pass
        raise HTTPException(503, "Auth0 returned an incomplete firm Organization")
    return Auth0Organization(
        organization_id=organization_id,
        name=organization_name,
        display_name=str(payload.get("display_name") or display_name),
    )


async def create_organization_discovery_domain(
    *,
    organization_id: str,
    domain: str,
) -> Auth0OrganizationDiscoveryDomain:
    """Register a firm domain for DNS verification and login discovery."""
    origin, _, _, _ = _management_config()
    token = await _management_token()
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            f"{origin}/api/v2/organizations/{organization_id}/discovery-domains",
            headers={"authorization": f"Bearer {token}"},
            json={
                "domain": domain,
                "status": "pending",
                "use_for_organization_discovery": True,
            },
        )
    if response.status_code != 201:
        raise HTTPException(503, "Auth0 could not register the firm discovery domain")

    payload = response.json()
    discovery_domain_id = str(payload.get("id") or "")
    returned_domain = str(payload.get("domain") or "").lower()
    verification_host = str(payload.get("verification_host") or "")
    verification_txt = str(payload.get("verification_txt") or "")
    if (
        not discovery_domain_id
        or returned_domain != domain
        or not verification_host
        or not verification_txt
    ):
        raise HTTPException(503, "Auth0 returned an incomplete discovery domain")

    return Auth0OrganizationDiscoveryDomain(
        discovery_domain_id=discovery_domain_id,
        domain=returned_domain,
        status=str(payload.get("status") or "pending"),
        verification_host=verification_host,
        verification_txt=verification_txt,
        use_for_organization_discovery=bool(
            payload.get("use_for_organization_discovery", True)
        ),
    )


async def delete_organization(*, organization_id: str) -> None:
    """Compensate a failed Cyrenza firm-provisioning transaction."""
    origin, _, _, _ = _management_config()
    token = await _management_token()
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.delete(
            f"{origin}/api/v2/organizations/{organization_id}",
            headers={"authorization": f"Bearer {token}"},
        )
    if response.status_code not in (204, 404):
        raise HTTPException(503, "Auth0 could not remove the firm Organization")


async def delete_organization_invitation(
    *, organization_id: str, invitation_id: str
) -> None:
    origin, _, _, _ = _management_config()
    token = await _management_token()
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.delete(
            f"{origin}/api/v2/organizations/{organization_id}/invitations/{invitation_id}",
            headers={"authorization": f"Bearer {token}"},
        )
    if response.status_code not in (204, 404):
        raise HTTPException(503, "Auth0 could not cancel the Organization invitation")


async def remove_organization_member(
    *, organization_id: str, member_id: str
) -> None:
    """Remove one identity from a firm without deleting the global Auth0 user."""
    origin, _, _, _ = _management_config()
    token = await _management_token()
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.request(
            "DELETE",
            f"{origin}/api/v2/organizations/{organization_id}/members",
            headers={"authorization": f"Bearer {token}"},
            json={"members": [member_id]},
        )
    if response.status_code not in (204, 404):
        raise HTTPException(503, "Auth0 could not remove the Organization member")
