"""Auth0 token verification and internal identity resolution.

Auth0 authenticates the principal and supplies Organization membership.
Cyrenza's database remains authoritative for firm activation and user roles.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any

import httpx
import jwt
from fastapi import HTTPException, Request
from sqlalchemy import select

from cyrenza.auth.middleware import AuthContext
from cyrenza.config import Settings, get_settings
from cyrenza.observability.log_context import bind_tenant_context

PLATFORM_PERMISSION = "cyrenza:platform:operate"


@dataclass(frozen=True)
class Auth0Claims:
    subject: str
    organization_id: str
    email: str
    email_verified: bool
    permissions: tuple[str, ...]
    token_id: str


def _issuer(settings: Settings) -> str:
    domain = settings.auth0_domain.strip().removeprefix("https://").rstrip("/")
    if not domain:
        raise RuntimeError("AUTH0_DOMAIN is required")
    return f"https://{domain}/"


def validate_auth0_token(
    token: str,
    *,
    settings: Settings,
    jwks: dict[str, Any],
) -> Auth0Claims:
    """Verify an Auth0 access token and enforce the Organization contract."""
    if not settings.auth0_audience:
        raise RuntimeError("AUTH0_AUDIENCE is required")

    try:
        header = jwt.get_unverified_header(token)
        kid = header.get("kid")
        if header.get("alg") != "RS256" or not kid:
            raise jwt.InvalidTokenError("Unsupported token header")
        key_data = next(
            key for key in jwks.get("keys", [])
            if key.get("kid") == kid and key.get("kty") == "RSA"
        )
        signing_key = jwt.PyJWK.from_dict(key_data).key
        payload = jwt.decode(
            token,
            signing_key,
            algorithms=["RS256"],
            audience=settings.auth0_audience,
            issuer=_issuer(settings),
            options={"require": ["exp", "iat", "sub"]},
        )
    except (KeyError, StopIteration, jwt.PyJWTError) as exc:
        raise HTTPException(401, "Invalid Auth0 access token") from exc

    organization_id = str(payload.get("org_id") or "").strip()
    if not organization_id:
        raise HTTPException(401, "Auth0 Organization membership is required")

    raw_permissions = payload.get("permissions") or []
    if not isinstance(raw_permissions, list):
        raise HTTPException(401, "Invalid Auth0 permissions claim")

    return Auth0Claims(
        subject=str(payload["sub"]),
        organization_id=organization_id,
        email=str(payload.get("email") or ""),
        email_verified=bool(payload.get("email_verified", False)),
        permissions=tuple(
            permission for permission in raw_permissions
            if isinstance(permission, str)
        ),
        token_id=str(payload.get("jti") or ""),
    )


class Auth0JWKSCache:
    """Small process-local JWKS cache with bounded network behavior."""

    def __init__(self) -> None:
        self._jwks: dict[str, Any] | None = None
        self._expires_at = 0.0
        self._domain = ""
        self._lock = asyncio.Lock()

    async def get(self, settings: Settings) -> dict[str, Any]:
        domain = settings.auth0_domain.strip().removeprefix("https://").rstrip("/")
        now = time.monotonic()
        if self._jwks is not None and self._domain == domain and now < self._expires_at:
            return self._jwks

        async with self._lock:
            now = time.monotonic()
            if self._jwks is not None and self._domain == domain and now < self._expires_at:
                return self._jwks
            if not domain:
                raise RuntimeError("AUTH0_DOMAIN is required")
            try:
                async with httpx.AsyncClient(timeout=5.0) as client:
                    response = await client.get(f"https://{domain}/.well-known/jwks.json")
                    response.raise_for_status()
                    jwks = response.json()
            except (httpx.HTTPError, ValueError) as exc:
                raise HTTPException(503, "Identity provider keys unavailable") from exc
            if not isinstance(jwks, dict) or not isinstance(jwks.get("keys"), list):
                raise HTTPException(503, "Identity provider returned invalid keys")
            self._jwks = jwks
            self._domain = domain
            self._expires_at = now + max(30, settings.auth0_jwks_cache_seconds)
            return jwks


_jwks_cache = Auth0JWKSCache()


async def authenticate_auth0_request(token: str, request: Request) -> AuthContext:
    """Authenticate Auth0 and resolve its subject to an active Cyrenza user."""
    from cyrenza.db import get_identity_session_factory, set_current_tenant
    from cyrenza.models import TenantRow, UserRow

    settings = get_settings()
    claims = validate_auth0_token(
        token,
        settings=settings,
        jwks=await _jwks_cache.get(settings),
    )
    async with get_identity_session_factory()() as session:
        result = await session.execute(
            select(UserRow, TenantRow)
            .join(TenantRow, TenantRow.id == UserRow.tenant_id)
            .where(
                TenantRow.auth0_org_id == claims.organization_id,
                UserRow.external_id == claims.subject,
                UserRow.identity_provider == "auth0",
            )
        )
        row = result.one_or_none()
        if row is None:
            raise HTTPException(403, "Auth0 identity is not provisioned in Cyrenza")
        user, tenant = row
        if not tenant.is_active or user.status != "active":
            raise HTTPException(403, "Cyrenza identity is inactive")

        principal_type = "human"
        if claims.organization_id == settings.auth0_platform_org_id:
            if PLATFORM_PERMISSION not in claims.permissions:
                raise HTTPException(403, "Platform operation permission required")
            principal_type = "platform_operator"

        auth = AuthContext(
            user_id=user.id,
            tenant_id=tenant.id,
            email=user.email,
            role=user.role,
            scopes=list(claims.permissions),
            request_id=getattr(request.state, "request_id", ""),
            principal_type=principal_type,
            credential_id=claims.token_id,
        )
        set_current_tenant(tenant.id)
        bind_tenant_context(tenant.id, user.id)
        return auth


__all__ = [
    "Auth0Claims",
    "Auth0JWKSCache",
    "PLATFORM_PERMISSION",
    "authenticate_auth0_request",
    "validate_auth0_token",
]
