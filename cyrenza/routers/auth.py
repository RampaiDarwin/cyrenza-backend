"""Authentication and firm-onboarding endpoints."""

import hashlib
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException

from cyrenza.app_deps import get_identity_session, get_redis, get_session, settings
from cyrenza.app_utils import check_rate_limit
from cyrenza.auth.models import (
    LoginRequest,
    RefreshRequest,
    SignupRequest,
    TokenResponse,
)
from cyrenza.auth.onboarding import get_firm_invitation

router = APIRouter(tags=["auth"])


def _require_local_auth() -> None:
    if (
        settings.auth_provider != "local"
        or settings.environment not in ("development", "test")
    ):
        raise HTTPException(404, "Not found")


@router.get("/auth/invitations/{token}")
async def inspect_auth0_invitation(
    token: str,
    session=Depends(get_identity_session),
):
    """Present the firm identity attached to a capability-bearing invite link."""
    token_key = hashlib.sha256(token.encode()).hexdigest()
    await check_rate_limit(
        f"auth-invitation:{token_key}",
        max_requests=30,
        window_seconds=60,
    )
    invitation = await get_firm_invitation(session, token)
    if invitation is None:
        raise HTTPException(404, "Invitation not found")
    return invitation


@router.get("/auth/dev-token", response_model=TokenResponse)
async def dev_token(session=Depends(get_identity_session)):
    """Issue a short-lived dev token for the seeded `dev@cyrenza.com` user.

    Refuses outside `environment=development` so production never exposes a
    password-less login. Consumed by the admin app's auto-login on first
    page load and by the workspace app's dev preview routes.
    """
    if (
        settings.environment != "development"
        or settings.auth_provider != "local"
        or not settings.allow_dev_auth
    ):
        raise HTTPException(404, "Not found")

    from sqlalchemy import select

    from cyrenza.auth.middleware import create_refresh_token, create_token
    from cyrenza.db import set_current_tenant
    from cyrenza.exceptions import InvalidTenantIDError
    from cyrenza.models import UserRow
    from cyrenza.security.tenant_id_format import validate_tenant_id

    stmt = select(UserRow).where(UserRow.email == "dev@cyrenza.com")
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(503, "dev user not seeded — restart backend")

    try:
        login_tenant_id = validate_tenant_id(user.tenant_id)
    except InvalidTenantIDError:
        raise HTTPException(500, "dev user has invalid tenant binding") from None

    set_current_tenant(login_tenant_id)
    token = create_token(
        user_id=user.id,
        tenant_id=login_tenant_id,
        email=user.email,
        role=user.role,
    )
    refresh = await create_refresh_token(
        user_id=user.id,
        tenant_id=login_tenant_id,
        redis=get_redis(),
    )
    return TokenResponse(
        access_token=token,
        refresh_token=refresh,
        expires_in=settings.jwt_expiry_seconds,
        user_id=user.id,
        tenant_id=login_tenant_id,
    )


@router.post("/auth/login", response_model=TokenResponse)
async def login(body: LoginRequest, session=Depends(get_identity_session)):
    _require_local_auth()
    import bcrypt
    from sqlalchemy import select

    from cyrenza.auth.middleware import create_refresh_token, create_token
    from cyrenza.db import set_current_tenant
    from cyrenza.exceptions import InvalidTenantIDError
    from cyrenza.models import UserRow
    from cyrenza.security.tenant_id_format import validate_tenant_id

    # Brute-force guard. Kept tight in production; relaxed elsewhere so that
    # reload-heavy local/dev verification (the workspace app's dev auto-login)
    # doesn't trip the limiter during UI testing.
    _login_max_per_min = 200 if settings.environment == "development" else 5
    await check_rate_limit(
        f"login:{body.email}", max_requests=_login_max_per_min, window_seconds=60
    )

    stmt = select(UserRow).where(UserRow.email == body.email)
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(401, "Invalid email or password")

    if not user.password_hash or not bcrypt.checkpw(
        body.password.encode(),
        user.password_hash.encode(),
    ):
        raise HTTPException(401, "Invalid email or password")

    if user.status != "active":
        raise HTTPException(403, "Account is not active")

    try:
        login_tenant_id = validate_tenant_id(user.tenant_id)
    except InvalidTenantIDError:
        raise HTTPException(401, "Account has invalid tenant binding") from None

    set_current_tenant(login_tenant_id)

    user.last_login_at = datetime.now(UTC)
    await session.commit()

    token = create_token(
        user_id=user.id,
        tenant_id=login_tenant_id,
        email=user.email,
        role=user.role,
    )
    refresh = await create_refresh_token(
        user_id=user.id,
        tenant_id=login_tenant_id,
        redis=get_redis(),
    )
    return TokenResponse(
        access_token=token,
        refresh_token=refresh,
        expires_in=settings.jwt_expiry_seconds,
        user_id=user.id,
        tenant_id=login_tenant_id,
    )


@router.post("/auth/signup", response_model=TokenResponse, status_code=201)
async def signup(body: SignupRequest, session=Depends(get_identity_session)):
    _require_local_auth()
    import bcrypt
    from sqlalchemy.exc import IntegrityError

    from cyrenza.auth.middleware import create_refresh_token, create_token
    from cyrenza.db import set_current_tenant
    from cyrenza.models import TenantRow, UserRow, WorkspaceRow

    await check_rate_limit(f"signup:{body.email}", max_requests=3, window_seconds=60)

    try:
        tenant_id = str(uuid.uuid4())
        set_current_tenant(tenant_id)
        tenant = TenantRow(
            id=tenant_id,
            name=body.tenant_name or f"{body.first_name or body.email.split('@')[0]}'s Organization",
            slug=f"org-{tenant_id[:8]}",
        )
        session.add(tenant)

        user_id = str(uuid.uuid4())
        password_hash = bcrypt.hashpw(body.password.encode(), bcrypt.gensalt()).decode()
        user = UserRow(
            id=user_id,
            tenant_id=tenant_id,
            email=body.email,
            username=body.email.split("@")[0],
            password_hash=password_hash,
            role="admin",
            status="active",
            email_verified=False,
            profile={"first_name": body.first_name, "last_name": body.last_name},
        )
        session.add(user)

        workspace_id = str(uuid.uuid4())
        workspace = WorkspaceRow(
            id=workspace_id,
            tenant_id=tenant_id,
            name="Default Workspace",
            slug="default",
            owner_id=user_id,
            is_personal=True,
        )
        session.add(workspace)
        await session.flush()

        # Install the CRE house style without making signup depend on it.
        try:
            from cyrenza.knowledge.house_style_defaults import (
                install_house_style_for_tenant,
            )

            await install_house_style_for_tenant(
                tenant_id=tenant_id,
                session=session,
            )
        # rationale: bootstrap best-effort; failures must not block signup
        except Exception as bootstrap_exc:
            import structlog
            structlog.get_logger(__name__).warning(
                "signup_bootstrap_failed",
                tenant_id=tenant_id,
                error=str(bootstrap_exc),
            )

        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(
            400,
            "Unable to create account. Please check your details and try again.",
        ) from None

    token = create_token(
        user_id=user_id,
        tenant_id=tenant_id,
        email=body.email,
        role="admin",
    )
    refresh = await create_refresh_token(
        user_id=user_id,
        tenant_id=tenant_id,
        redis=get_redis(),
    )
    return TokenResponse(
        access_token=token,
        refresh_token=refresh,
        expires_in=settings.jwt_expiry_seconds,
        user_id=user_id,
        tenant_id=tenant_id,
    )


@router.post("/auth/refresh", response_model=TokenResponse)
async def refresh_token(
    body: RefreshRequest,
    session=Depends(get_session),
):
    _require_local_auth()
    from cyrenza.auth.middleware import create_refresh_token, create_token, validate_refresh_token
    from cyrenza.db import set_current_tenant
    from cyrenza.exceptions import InvalidTenantIDError
    from cyrenza.security.tenant_id_format import validate_tenant_id

    payload = await validate_refresh_token(body.refresh_token, get_redis())

    user_id = payload.get("sub")
    raw_tenant_id = payload.get("tenant_id")
    if not user_id or not raw_tenant_id:
        raise HTTPException(401, "Invalid refresh token")

    try:
        tenant_id = validate_tenant_id(raw_tenant_id)
    except InvalidTenantIDError:
        raise HTTPException(
            401,
            "Invalid refresh token: tenant_id format",
        ) from None

    set_current_tenant(tenant_id)

    from cyrenza.models import UserRow
    user = await session.get(UserRow, user_id)
    if not user or user.status != "active":
        raise HTTPException(401, "User not found or inactive")
    if user.tenant_id != tenant_id:
        raise HTTPException(401, "Token-user tenant mismatch")

    token = create_token(
        user_id=user.id,
        tenant_id=user.tenant_id,
        email=user.email,
        role=user.role,
    )
    refresh = await create_refresh_token(
        user_id=user.id,
        tenant_id=user.tenant_id,
        redis=get_redis(),
    )
    return TokenResponse(
        access_token=token,
        refresh_token=refresh,
        expires_in=settings.jwt_expiry_seconds,
        user_id=user.id,
        tenant_id=user.tenant_id,
    )


@router.post("/auth/logout", status_code=200)
async def logout(body: RefreshRequest, all_sessions: bool = False):
    """Revoke the presented refresh token (remediation Phase 0.1).

    Possession of the refresh token authorizes its own revocation, so no
    access token is required (logout must work even after the access token
    expires). Idempotent — always 200 so the client can clear local state.
    ``all_sessions=true`` additionally fires the access-token kill switch for
    the token's user (sign out everywhere).
    """
    _require_local_auth()
    from cyrenza.auth.middleware import revoke_all_sessions, revoke_refresh_token

    revoked = await revoke_refresh_token(body.refresh_token, get_redis())
    if all_sessions:
        import jwt as _jwt

        try:
            payload = _jwt.decode(
                body.refresh_token,
                settings.jwt_secret,
                algorithms=[settings.jwt_algorithm],
                options={"verify_exp": False},
            )
            uid = payload.get("sub")
            if uid:
                await revoke_all_sessions(uid, get_redis())
        # rationale: best-effort sign-out-everywhere; per-session logout already done
        except Exception:
            pass
    return {"revoked": revoked, "all_sessions": all_sessions}


@router.post("/auth/accept-invite", status_code=201)
async def accept_invite(
    body: __import__("cyrenza.auth.models", fromlist=["AcceptInviteRequest"]).AcceptInviteRequest,
    session=Depends(get_identity_session),
):
    _require_local_auth()
    import bcrypt
    from sqlalchemy import select

    from cyrenza.auth.middleware import create_refresh_token, create_token
    from cyrenza.db import set_current_tenant
    from cyrenza.exceptions import InvalidTenantIDError
    from cyrenza.models import InvitationRow, UserRow, WorkspaceRow
    from cyrenza.security.tenant_id_format import validate_tenant_id

    stmt = select(InvitationRow).where(InvitationRow.token == body.token, InvitationRow.status == "pending")
    result = await session.execute(stmt)
    inv = result.scalar_one_or_none()
    if not inv:
        raise HTTPException(400, "Invalid or expired invitation")
    if inv.expires_at < datetime.now(UTC):
        inv.status = "expired"
        await session.commit()
        raise HTTPException(400, "Invitation has expired")

    try:
        invite_tenant_id = validate_tenant_id(inv.tenant_id)
    except InvalidTenantIDError:
        raise HTTPException(400, "Invitation has invalid tenant binding") from None

    set_current_tenant(invite_tenant_id)

    user_id = str(uuid.uuid4())
    password_hash = bcrypt.hashpw(body.password.encode(), bcrypt.gensalt()).decode()
    user = UserRow(
        id=user_id, tenant_id=invite_tenant_id, email=inv.email,
        username=inv.email.split("@")[0], password_hash=password_hash,
        role=inv.role, status="active",
        profile={"first_name": body.first_name, "last_name": body.last_name},
    )
    session.add(user)

    ws = WorkspaceRow(
        tenant_id=invite_tenant_id, name=f"{body.first_name or inv.email.split('@')[0]}'s Workspace",
        slug=f"personal-{user_id[:8]}", owner_id=user_id, is_personal=True,
    )
    session.add(ws)

    inv.status = "accepted"
    inv.accepted_at = datetime.now(UTC)
    await session.commit()

    token = create_token(user_id=user_id, tenant_id=invite_tenant_id, email=inv.email, role=inv.role)
    refresh = await create_refresh_token(user_id=user_id, tenant_id=invite_tenant_id, redis=get_redis())
    return TokenResponse(access_token=token, refresh_token=refresh, expires_in=settings.jwt_expiry_seconds,
                         user_id=user_id, tenant_id=invite_tenant_id)
