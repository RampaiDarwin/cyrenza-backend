"""Auth0 token verification and internal identity resolution.

Auth0 authenticates the principal and supplies Organization membership.
Cyrenza's database remains authoritative for firm activation and user roles.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

import httpx
import jwt
from fastapi import HTTPException, Request
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.auth.middleware import AuthContext
from cyrenza.config import Settings, get_settings
from cyrenza.observability.log_context import bind_tenant_context

PLATFORM_PERMISSION = "cyrenza:platform:operate"
_PROFILE_FIELDS = ("first_name", "last_name", "display_name", "avatar_url")
_LOGIN_TOUCH_INTERVAL = timedelta(minutes=15)


@dataclass(frozen=True)
class Auth0Claims:
    subject: str
    organization_id: str
    authorized_party: str
    email: str
    email_verified: bool
    first_name: str
    last_name: str
    display_name: str
    avatar_url: str
    connection: str
    permissions: tuple[str, ...]
    token_id: str


def _issuer(settings: Settings) -> str:
    domain = settings.auth0_domain.strip().removeprefix("https://").rstrip("/")
    if not domain:
        raise RuntimeError("AUTH0_DOMAIN is required")
    return f"https://{domain}/"


def _clean_text(value: Any, *, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.strip().split())[:limit]


def _clean_avatar_url(value: Any) -> str:
    url = _clean_text(value, limit=2048)
    if not url:
        return ""
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc or parsed.username:
        return ""
    return url


def _identity_payload(payload: dict[str, Any], settings: Settings) -> dict[str, Any]:
    claim_name = settings.auth0_identity_claim.strip()
    identity = payload.get(claim_name) if claim_name else None
    return identity if isinstance(identity, dict) else {}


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

    authorized_party = str(
        payload.get("azp") or payload.get("client_id") or ""
    ).strip()
    if not authorized_party:
        raise HTTPException(401, "Auth0 authorized party is required")
    is_platform_token = (
        bool(settings.auth0_platform_org_id)
        and organization_id == settings.auth0_platform_org_id
    )
    expected_party = (
        settings.auth0_platform_application_client_id
        if is_platform_token
        else settings.auth0_application_client_id
    ).strip()
    if not expected_party:
        boundary = "platform" if is_platform_token else "workspace"
        raise RuntimeError(f"Auth0 {boundary} application client ID is required")
    if authorized_party != expected_party:
        raise HTTPException(401, "Auth0 token was issued to an unauthorized client")

    raw_permissions = payload.get("permissions") or []
    if not isinstance(raw_permissions, list):
        raise HTTPException(401, "Invalid Auth0 permissions claim")

    identity = _identity_payload(payload, settings)
    return Auth0Claims(
        subject=str(payload["sub"]),
        organization_id=organization_id,
        authorized_party=authorized_party,
        email=_clean_text(
            identity.get("email") or payload.get("email"),
            limit=255,
        ).lower(),
        email_verified=bool(
            identity.get("email_verified", payload.get("email_verified", False))
        ),
        first_name=_clean_text(
            identity.get("given_name") or payload.get("given_name"),
            limit=100,
        ),
        last_name=_clean_text(
            identity.get("family_name") or payload.get("family_name"),
            limit=100,
        ),
        display_name=_clean_text(
            identity.get("name") or payload.get("name"),
            limit=200,
        ),
        avatar_url=_clean_avatar_url(
            identity.get("picture") or payload.get("picture"),
        ),
        connection=_clean_text(
            identity.get("connection") or payload.get("connection"),
            limit=100,
        ),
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

    async def get(
        self,
        settings: Settings,
        *,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        domain = settings.auth0_domain.strip().removeprefix("https://").rstrip("/")
        now = time.monotonic()
        if (
            not force_refresh
            and self._jwks is not None
            and self._domain == domain
            and now < self._expires_at
        ):
            return self._jwks

        async with self._lock:
            now = time.monotonic()
            if (
                not force_refresh
                and self._jwks is not None
                and self._domain == domain
                and now < self._expires_at
            ):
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


def _profile_updates(
    user_profile: dict[str, Any],
    claims: Auth0Claims,
) -> dict[str, Any]:
    """Apply Auth0-managed profile fields without overwriting user edits."""
    profile = dict(user_profile or {})
    managed = {
        field for field in profile.get("identity_managed_fields", [])
        if field in _PROFILE_FIELDS
    }
    claim_values = {
        "first_name": claims.first_name,
        "last_name": claims.last_name,
        "display_name": claims.display_name,
        "avatar_url": claims.avatar_url,
    }
    for field, value in claim_values.items():
        if value and (not profile.get(field) or field in managed):
            profile[field] = value
            managed.add(field)

    profile["identity_provider"] = "auth0"
    if claims.connection:
        profile["identity_connection"] = claims.connection
    profile["identity_managed_fields"] = sorted(managed)
    return profile


async def resolve_auth0_identity(
    session: AsyncSession,
    claims: Auth0Claims,
    *,
    settings: Settings | None = None,
) -> tuple[Any, Any, tuple[str, ...]]:
    """Resolve a linked identity or claim a valid pending firm invitation."""
    from cyrenza.models import (
        InvitationRow,
        TenantRow,
        UserRow,
        WorkspaceMemberRow,
        WorkspaceRow,
    )

    tenant = (await session.execute(
        select(TenantRow).where(TenantRow.auth0_org_id == claims.organization_id)
    )).scalar_one_or_none()
    if tenant is None:
        raise HTTPException(403, "Auth0 organization is not registered in Cyrenza")
    if not tenant.is_active:
        raise HTTPException(403, "Cyrenza firm is inactive")

    from cyrenza.auth.platform import is_platform_workforce

    settings = settings or get_settings()
    expected_workforce = (
        bool(settings.auth0_platform_org_id)
        and claims.organization_id == settings.auth0_platform_org_id
    )
    if is_platform_workforce(tenant) != expected_workforce:
        raise HTTPException(403, "Auth0 Organization identity boundary mismatch")

    # A Cyrenza identity belongs to exactly one firm. Auth0 can represent one
    # subject in several Organizations, so the application must enforce the
    # stricter Cyrenza account boundary before tenant-scoped RLS is bound.
    existing_identity = (await session.execute(
        select(UserRow).where(
            UserRow.external_id == claims.subject,
            UserRow.identity_provider == "auth0",
        )
    )).scalar_one_or_none()
    if existing_identity is not None and existing_identity.tenant_id != tenant.id:
        raise HTTPException(409, "This Cyrenza account already belongs to another firm")
    if claims.email and claims.email_verified:
        existing_email = (await session.execute(
            select(UserRow).where(func.lower(UserRow.email) == claims.email)
        )).scalar_one_or_none()
        if existing_email is not None and existing_email.tenant_id != tenant.id:
            raise HTTPException(409, "This Cyrenza account already belongs to another firm")

    # The Organization lookup is deliberately unscoped so it can establish
    # the tenant boundary. Bind that boundary to this already-open identity
    # transaction before reading RLS-protected users or invitations.
    from cyrenza.db import set_current_tenant

    set_current_tenant(tenant.id)
    bind = session.get_bind()
    if bind.dialect.name == "postgresql":
        await session.execute(
            text("SELECT set_config('app.current_tenant_id', :tenant_id, true)"),
            {"tenant_id": tenant.id},
        )

    user = (await session.execute(
        select(UserRow).where(
            UserRow.tenant_id == tenant.id,
            UserRow.external_id == claims.subject,
            UserRow.identity_provider == "auth0",
        )
    )).scalar_one_or_none()
    events: list[str] = []
    accepted_invitation = None

    if user is None:
        if not claims.email or not claims.email_verified:
            raise HTTPException(403, "A verified invited email is required")
        now = datetime.now(UTC)
        invitation = (await session.execute(
            select(InvitationRow)
            .where(
                InvitationRow.tenant_id == tenant.id,
                func.lower(InvitationRow.email) == claims.email,
                InvitationRow.status == "pending",
                InvitationRow.expires_at >= now,
            )
            .order_by(InvitationRow.created_at.desc())
            .limit(1)
        )).scalar_one_or_none()
        if invitation is None:
            raise HTTPException(403, "Auth0 identity is not invited to this firm")

        user = (await session.execute(
            select(UserRow).where(
                UserRow.tenant_id == tenant.id,
                func.lower(UserRow.email) == claims.email,
            )
        )).scalar_one_or_none()
        if user is not None and (
            user.external_id not in (None, claims.subject)
            or user.identity_provider not in (None, "auth0")
        ):
            raise HTTPException(409, "Invited email is linked to another identity")

        if user is None:
            user = UserRow(
                tenant_id=tenant.id,
                email=claims.email,
                username=claims.email.split("@", 1)[0],
                external_id=claims.subject,
                identity_provider="auth0",
                status="active",
                role="admin" if invitation.role == "admin" else "user",
                email_verified=True,
                profile={},
            )
            session.add(user)
        else:
            if user.status not in ("pending", "active"):
                raise HTTPException(403, "Cyrenza identity is inactive")
            user.external_id = claims.subject
            user.identity_provider = "auth0"
            user.status = "active"
            user.email_verified = True

        invitation.status = "accepted"
        invitation.accepted_at = now
        accepted_invitation = invitation
        events.append("identity.provisioned")

        await session.flush()

    if user.status != "active":
        raise HTTPException(403, "Cyrenza identity is inactive")

    from cyrenza.workspaces.lifecycle import (
        apply_invitation_workspace_assignments,
        ensure_personal_workspace,
    )

    _personal_workspace, personal_workspace_created = await ensure_personal_workspace(
        session,
        user=user,
    )
    if personal_workspace_created:
        events.append("identity.personal_workspace_provisioned")

    if accepted_invitation is not None:
        applied_workspaces, skipped_workspaces = (
            await apply_invitation_workspace_assignments(
                session,
                invitation=accepted_invitation,
                user=user,
            )
        )
        if applied_workspaces:
            events.append("identity.shared_workspace_membership_provisioned")
        if skipped_workspaces:
            events.append("identity.shared_workspace_assignment_unavailable")

    # The first firm owner is deliberately attached to the system-managed firm
    # workspace created during firm provisioning. Regular users receive no
    # shared access until a workspace administrator grants it explicitly.
    if user.role == "owner":
        firm_workspaces = (await session.execute(
            select(WorkspaceRow).where(
                WorkspaceRow.tenant_id == tenant.id,
                WorkspaceRow.is_active.is_(True),
                WorkspaceRow.is_personal.is_(False),
            )
        )).scalars().all()
        for workspace in firm_workspaces:
            existing_membership = (await session.execute(
                select(WorkspaceMemberRow.id).where(
                    WorkspaceMemberRow.tenant_id == tenant.id,
                    WorkspaceMemberRow.workspace_id == workspace.id,
                    WorkspaceMemberRow.user_id == user.id,
                )
            )).scalar_one_or_none()
            if existing_membership is None:
                session.add(WorkspaceMemberRow(
                    tenant_id=tenant.id,
                    workspace_id=workspace.id,
                    user_id=user.id,
                    role="owner",
                ))
                events.append("identity.shared_workspace_membership_provisioned")

    updated_profile = _profile_updates(user.profile or {}, claims)
    if updated_profile != (user.profile or {}):
        user.profile = updated_profile
        events.append("identity.profile_synced")

    if claims.email_verified and claims.email:
        if user.email.lower() != claims.email:
            collision = (await session.execute(
                select(UserRow.id).where(
                    UserRow.tenant_id == tenant.id,
                    func.lower(UserRow.email) == claims.email,
                    UserRow.id != user.id,
                )
            )).scalar_one_or_none()
            if collision is not None:
                raise HTTPException(409, "Verified email belongs to another user")
            user.email = claims.email
            events.append("identity.email_synced")
        user.email_verified = True

    now = datetime.now(UTC)
    if (
        user.last_login_at is None
        or now - user.last_login_at >= _LOGIN_TOUCH_INTERVAL
    ):
        user.last_login_at = now
    await session.commit()
    return user, tenant, tuple(events)


async def authenticate_auth0_request(token: str, request: Request) -> AuthContext:
    """Authenticate Auth0 and resolve its subject to an active Cyrenza user."""
    from cyrenza.db import get_identity_session_factory, set_current_tenant
    settings = get_settings()
    jwks = await _jwks_cache.get(settings)
    try:
        claims = validate_auth0_token(token, settings=settings, jwks=jwks)
    except HTTPException as exc:
        # Auth0 can rotate signing keys before the bounded cache expires. Retry
        # exactly once only when the presented kid is absent from the cache;
        # malformed tokens and known-key signature failures remain immediate
        # authentication failures.
        try:
            token_kid = jwt.get_unverified_header(token).get("kid")
        except jwt.PyJWTError:
            token_kid = None
        known_kids = {
            key.get("kid") for key in jwks.get("keys", [])
            if isinstance(key, dict)
        }
        if exc.status_code != 401 or not token_kid or token_kid in known_kids:
            raise
        claims = validate_auth0_token(
            token,
            settings=settings,
            jwks=await _jwks_cache.get(settings, force_refresh=True),
        )
    async with get_identity_session_factory()() as session:
        user, tenant, identity_events = await resolve_auth0_identity(
            session,
            claims,
            settings=settings,
        )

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
        if identity_events:
            from cyrenza.db import get_session_factory
            from cyrenza.security.audit import log_security_event

            async with get_session_factory()() as audit_session:
                for event_type in identity_events:
                    await log_security_event(
                        event_type,
                        tenant.id,
                        user.id,
                        actor_email=user.email,
                        principal_type=principal_type,
                        credential_id=claims.token_id or None,
                        resource_type="user",
                        resource_id=user.id,
                        request_id=auth.request_id or None,
                        details={
                            "auth0_org_id": claims.organization_id,
                            "connection": claims.connection,
                        },
                        db=audit_session,
                    )
                await audit_session.commit()
        return auth


__all__ = [
    "Auth0Claims",
    "Auth0JWKSCache",
    "PLATFORM_PERMISSION",
    "authenticate_auth0_request",
    "resolve_auth0_identity",
    "validate_auth0_token",
]
