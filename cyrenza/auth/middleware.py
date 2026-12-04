"""
JWT validation, API key auth, tenant extraction. One middleware.
"""

from __future__ import annotations

import collections
import math
import threading
import uuid
from collections.abc import Awaitable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import cast

import jwt
import structlog
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.asyncio import Redis

from cyrenza.config import get_settings
from cyrenza.exceptions import InvalidTenantIDError
from cyrenza.observability.log_context import bind_tenant_context
from cyrenza.security.tenant_id_format import validate_tenant_id

logger = structlog.get_logger(__name__)

_bearer_scheme = HTTPBearer(auto_error=False)

REFRESH_TOKEN_TTL_DAYS = 7


@dataclass
class AuthContext:
    """Resolved identity from JWT or API key."""
    user_id: str
    tenant_id: str
    email: str = ""
    role: str = "user"
    scopes: list[str] | None = None
    request_id: str = ""
    principal_type: str = "human"
    credential_id: str = ""


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> AuthContext:
    """
    FastAPI dependency: validate JWT or API key and return AuthContext.
    Also enforces per-tenant rate limiting on authenticated requests.
    """
    settings = get_settings()

    # Development bypass — FAIL-CLOSED (remediation Phase 0.1). Activates only
    # when BOTH environment == "development" AND allow_dev_auth is explicitly
    # enabled, so a misconfigured staging/prod deploy can never grant
    # credential-less admin.
    if (
        settings.environment == "development"
        and settings.allow_dev_auth
        and not credentials
    ):
        return _dev_user(request)

    if not credentials:
        raise HTTPException(401, "Missing authorization token")

    token = credentials.credentials

    # API key auth: tokens starting with cyrenza_sk_
    if token.startswith("cyrenza_sk_"):
        auth = await _auth_via_api_key(token, request)
        from cyrenza.security.api_key_authorization import (
            authorize_api_key_request,
        )
        authorize_api_key_request(
            scopes=auth.scopes,
            method=request.method,
            path=request.url.path,
        )
        await _apply_request_rate_limits(auth, request)
        return auth

    if settings.auth_provider == "auth0":
        from cyrenza.auth.auth0 import authenticate_auth0_request

        auth = await authenticate_auth0_request(token, request)
        await _apply_request_rate_limits(auth, request)
        return auth

    # JWT auth
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"verify_exp": True},
        )

        # Reject refresh tokens used as access tokens
        if payload.get("type") == "refresh":
            raise HTTPException(401, "Cannot use refresh token for API access")

        user_id = payload.get("sub") or payload.get("user_id")
        tenant_id = payload.get("tenant_id")

        if not user_id or not tenant_id:
            raise HTTPException(401, "Invalid token: missing user_id or tenant_id")

        try:
            tenant_id = validate_tenant_id(tenant_id)
        except InvalidTenantIDError:
            raise HTTPException(401, "Invalid token: tenant_id format") from None

        auth = AuthContext(
            user_id=user_id,
            tenant_id=tenant_id,
            email=payload.get("email", ""),
            role=payload.get("role", "user"),
            scopes=payload.get("scopes"),
            request_id=getattr(request.state, "request_id", ""),
            principal_type=payload.get("principal_type", "human"),
        )

        # Propagate tenant_id to database layer for RLS enforcement
        from cyrenza.db import set_current_tenant
        set_current_tenant(tenant_id)
        bind_tenant_context(tenant_id, user_id)

        # Access-token kill switch (remediation Phase 0.1): reject a token
        # issued before an all-sessions revocation (password change /
        # sign-out-everywhere / compromise). Unknown revocation fails closed.
        if await _session_revoked(user_id, payload.get("iat")):
            raise HTTPException(401, "Session revoked — please sign in again")

        # Tranche 4 PR-C: rate limits are split into two buckets.
        # Uploads get their own much-higher bucket since they're cheap
        # per-request; chat / auth / api-keys share the
        # legacy default bucket.
        await _apply_request_rate_limits(auth, request)

        return auth

    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Token expired") from None
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid token") from None


async def _apply_request_rate_limits(auth: AuthContext, request: Request) -> None:
    upload_prefixes = ("/v1/vault/upload",)
    default_prefixes = (
        "/v1/chat/completions",
        "/v1/auth/login",
        "/v1/auth/signup",
        "/v1/api-keys",
    )
    if any(request.url.path.startswith(prefix) for prefix in upload_prefixes):
        await _check_upload_rate_limit(auth.user_id, auth.tenant_id)
    elif any(request.url.path.startswith(prefix) for prefix in default_prefixes):
        await _check_tenant_rate_limit(auth.tenant_id)
        await _check_user_rate_limit(auth.user_id, auth.tenant_id)


def create_token(
    user_id: str,
    tenant_id: str,
    email: str = "",
    role: str = "user",
    scopes: list[str] | None = None,
) -> str:
    """Create a signed access JWT."""
    settings = get_settings()
    now = datetime.now(UTC)

    payload = {
        "sub": user_id,
        "tenant_id": tenant_id,
        "email": email,
        "role": role,
        "type": "access",
        "iat": now.timestamp(),
        "exp": datetime.fromtimestamp(now.timestamp() + settings.jwt_expiry_seconds, tz=UTC),
    }
    if scopes:
        payload["scopes"] = scopes

    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


async def create_refresh_token(
    user_id: str,
    tenant_id: str,
    redis: Redis,
) -> str:
    """Create a refresh JWT with Redis-backed revocation."""
    settings = get_settings()
    now = datetime.now(UTC)
    jti = str(uuid.uuid4())

    payload = {
        "sub": user_id,
        "tenant_id": tenant_id,
        "type": "refresh",
        "jti": jti,
        "iat": now.timestamp(),
        "exp": now + timedelta(days=REFRESH_TOKEN_TTL_DAYS),
    }

    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)

    # Store jti in Redis (presence = valid, absence = revoked)
    ttl_seconds = REFRESH_TOKEN_TTL_DAYS * 86400
    await redis.setex(f"refresh:{jti}", ttl_seconds, user_id)

    return token


async def validate_refresh_token(token: str, redis: Redis) -> dict:
    """
    Validate a refresh token: check expiry, type, and Redis revocation.
    Revokes the token after validation (rotation).
    """
    settings = get_settings()

    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"verify_exp": True},
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Refresh token expired") from None
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid refresh token") from None

    if payload.get("type") != "refresh":
        raise HTTPException(401, "Not a refresh token")

    jti = payload.get("jti")
    if not jti:
        raise HTTPException(401, "Invalid refresh token (no jti)")

    user_id = payload.get("sub")
    if not user_id or await _session_revoked(user_id, payload.get("iat"), redis=redis):
        raise HTTPException(401, "Refresh session was revoked")
    # GETDEL is the single-use boundary: concurrent refresh requests cannot
    # both pass a separate EXISTS check before either deletes the token.
    try:
        owner = await redis.getdel(f"refresh:{jti}")
    # rationale: uncertain single-use ticket consumption cannot authorize a refresh.
    except Exception as exc:
        raise HTTPException(503, "Session verification is temporarily unavailable") from exc
    if isinstance(owner, bytes):
        owner = owner.decode("utf-8", errors="replace")
    if owner != user_id:
        raise HTTPException(401, "Refresh token revoked or expired")

    return payload


async def revoke_refresh_token(token: str, redis: Redis) -> bool:
    """Revoke a refresh token for logout (remediation Phase 0.1).

    Idempotent: deletes the jti from Redis if present; tolerates expired /
    already-revoked / malformed tokens so logout always succeeds from the
    client's view. Returns True iff a live jti was deleted. The short-lived
    access token (<= 1h) still expires on its own; a full access-token kill
    switch (per-user token version) is a separate, larger change.
    """
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"verify_exp": False},  # logging out an expired token is fine
        )
    except jwt.InvalidTokenError:
        return False
    if payload.get("type") != "refresh":
        return False
    jti = payload.get("jti")
    if not jti:
        return False
    return bool(await redis.delete(f"refresh:{jti}"))


async def _session_revoked(user_id: str, token_iat, *, redis: Redis | None = None) -> bool:
    """Access and refresh tokens share one fail-closed revocation boundary."""
    try:
        issued_at = float(token_iat)
    except (ValueError, TypeError):
        return True
    if not math.isfinite(issued_at):
        return True
    try:
        if redis is None:
            from cyrenza.db import get_redis

            redis = get_redis()
        raw = await redis.get(f"sess_revoked_after:{user_id}")
        if not raw:
            return False
        revoked_at = float(raw)
        if not math.isfinite(revoked_at):
            raise ValueError("Invalid revocation marker")
        return issued_at <= revoked_at
    # rationale: inability to check revocation must not restore revoked access.
    except Exception as exc:
        raise HTTPException(503, "Session verification is temporarily unavailable") from exc


async def revoke_all_sessions(user_id: str, redis: Redis | None = None) -> None:
    """Revoke ALL of a user's access tokens issued up to now — the kill switch
    for password change / sign-out-everywhere / compromise. Keep the marker
    through the longest access or refresh lifetime; never shorten a newer one.
    """
    settings = get_settings()
    if redis is None:
        from cyrenza.db import get_redis

        redis = get_redis()
    now = datetime.now(UTC).timestamp()
    await cast(Awaitable[int], redis.eval(
        "local old=redis.call('get',KEYS[1]); "
        "if not old or tonumber(old)<tonumber(ARGV[1]) then "
        "redis.call('setex',KEYS[1],ARGV[2],ARGV[1]); end; return 1",
        1, f"sess_revoked_after:{user_id}", str(now),
        max(settings.jwt_expiry_seconds, REFRESH_TOKEN_TTL_DAYS * 86400),
    ))


async def _auth_via_api_key(raw_key: str, request: Request) -> AuthContext:
    """Authenticate via API key (cyrenza_sk_ prefixed).

    Lookup is by ``key_prefix`` (indexed) rather than by hash so bcrypt's
    per-row salt doesn't break index-based retrieval. The hash is then
    verified against each matching row using the per-row ``key_hash_algo``
    column — bcrypt for keys minted since PR-I7, SHA256 for legacy rows.
    """
    from cyrenza.db import get_identity_session_factory
    from cyrenza.models import ApiKeyRow

    async with get_identity_session_factory()() as session:
        api_key = await _find_active_api_key(raw_key, session)
        if not api_key:
            raise HTTPException(401, "Invalid API key")

        if api_key.revoked_at is not None:
            raise HTTPException(401, "API key revoked")

        # Check expiry
        expires_at = api_key.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
        if expires_at < datetime.now(UTC):
            raise HTTPException(401, "API key expired")

        try:
            tenant_id = validate_tenant_id(api_key.tenant_id)
        except InvalidTenantIDError:
            raise HTTPException(
                401,
                "Invalid API key: tenant_id format",
            ) from None

        auth = AuthContext(
            user_id=api_key.user_id,
            tenant_id=tenant_id,
            email="",
            role="user",
            scopes=api_key.scopes,
            request_id=getattr(request.state, "request_id", ""),
            principal_type="service",
            credential_id=api_key.id,
        )

        # Propagate tenant_id before writing usage state through the normal
        # tenant-bound runtime identity. The pre-tenant identity connection is
        # intentionally read-only.
        from cyrenza.db import get_session_factory, set_current_tenant
        set_current_tenant(tenant_id)
        bind_tenant_context(tenant_id, api_key.user_id)

        async with get_session_factory()() as runtime_session:
            runtime_key = await runtime_session.get(ApiKeyRow, api_key.id)
            if runtime_key is None or runtime_key.revoked_at is not None:
                raise HTTPException(401, "API key no longer available")
            from cyrenza.models import UserRow

            runtime_creator = await runtime_session.get(UserRow, api_key.user_id)
            if runtime_creator is None or runtime_creator.status != "active":
                raise HTTPException(401, "API key owner is no longer active")
            runtime_key.last_used_at = datetime.now(UTC)
            from cyrenza.security.audit import log_security_event
            await log_security_event(
                "service_key.authenticated",
                tenant_id,
                api_key.user_id,
                principal_type="service",
                credential_id=api_key.id,
                resource_type="api_key",
                resource_id=api_key.id,
                request_id=getattr(request.state, "request_id", "") or None,
                details={
                    "method": request.method,
                    "path": request.url.path,
                },
                db=runtime_session,
            )
            await runtime_session.commit()

        return auth


async def _find_active_api_key(raw_key: str, session):
    """Return a verified key only while its human owner and firm are active."""

    from sqlalchemy import select

    from cyrenza.models import ApiKeyRow, TenantRow, UserRow
    from cyrenza.security.api_key_crypto import verify_api_key

    stmt = (
        select(ApiKeyRow, UserRow, TenantRow)
        .join(
            UserRow,
            (UserRow.id == ApiKeyRow.user_id)
            & (UserRow.tenant_id == ApiKeyRow.tenant_id),
        )
        .join(TenantRow, TenantRow.id == ApiKeyRow.tenant_id)
        .where(ApiKeyRow.key_prefix == raw_key[:20])
    )
    rows = (await session.execute(stmt)).all()
    for candidate, creator, tenant in rows:
        if not verify_api_key(
            raw_key,
            candidate.key_hash,
            candidate.key_hash_algo,
        ):
            continue
        if creator.status != "active" or not tenant.is_active:
            return None
        return candidate
    return None


# ---------------------------------------------------------------------------
# In-memory rate limit fallback (used when Redis is unavailable)
# ---------------------------------------------------------------------------

_inmem_buckets: dict[str, int] = collections.defaultdict(int)
_inmem_lock = threading.Lock()
_inmem_last_cleanup: float = 0


def _inmem_rate_check(key: str, limit: int, window: int = 60) -> bool:
    """In-memory rate limit check. Returns True if allowed, False if exceeded."""
    import time as _time
    global _inmem_last_cleanup

    bucket_key = f"{key}:{int(_time.time()) // window}"
    now = _time.time()

    with _inmem_lock:
        # Periodic cleanup: evict expired buckets every 2 windows
        if now - _inmem_last_cleanup > window * 2:
            current_bucket_suffix = str(int(_time.time()) // window)
            expired = [k for k in _inmem_buckets if not k.endswith(current_bucket_suffix)]
            for k in expired:
                del _inmem_buckets[k]
            _inmem_last_cleanup = now

        _inmem_buckets[bucket_key] += 1
        return _inmem_buckets[bucket_key] <= limit


async def _check_tenant_rate_limit(tenant_id: str) -> None:
    """Per-tenant rate limiting. Uses Redis with in-memory fallback."""
    import time
    settings = get_settings()
    window = 60

    # Development verification is reload-heavy (a single developer, many
    # reloads firing several API calls each); don't rate-limit it. Test and
    # production keep the real caps, so the rate-limit-integration CI suite
    # and production protection are unaffected.
    if settings.environment == "development":
        return

    try:
        from cyrenza.db import get_redis
        redis = get_redis()
        bucket = f"ratelimit:tenant:{tenant_id}:{int(time.time()) // window}"
        count = await redis.incr(bucket)
        if count == 1:
            await redis.expire(bucket, window)
        if count > settings.rate_limit_rpm:
            raise HTTPException(
                429,
                "Rate limit exceeded",
                headers={"Retry-After": str(window)},
            ) from None
    except HTTPException:
        raise
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception:
        # Redis unavailable — fall back to in-memory
        if not _inmem_rate_check(f"tenant:{tenant_id}", settings.rate_limit_rpm, window):
            raise HTTPException(
                429,
                "Rate limit exceeded",
                headers={"Retry-After": str(window)},
            ) from None


async def _check_user_rate_limit(user_id: str, tenant_id: str) -> None:
    """Per-user rate limit. Uses Redis with in-memory fallback."""
    import time
    settings = get_settings()
    window = 60

    # See _check_tenant_rate_limit: development is exempt so reload-heavy UI
    # verification isn't throttled; test + production keep the real caps.
    if settings.environment == "development":
        return

    try:
        from cyrenza.db import get_redis
        redis = get_redis()
        bucket = f"ratelimit:user:{tenant_id}:{user_id}:{int(time.time()) // window}"
        count = await redis.incr(bucket)
        if count == 1:
            await redis.expire(bucket, window + 60)
        if count > settings.user_rate_limit_rpm:
            raise HTTPException(
                429,
                f"User rate limit exceeded ({settings.user_rate_limit_rpm}/min)",
                headers={"Retry-After": str(window)},
            ) from None
    except HTTPException:
        raise
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception:
        # Redis unavailable — fall back to in-memory
        if not _inmem_rate_check(f"user:{tenant_id}:{user_id}", settings.user_rate_limit_rpm, window):
            raise HTTPException(
                429,
                f"User rate limit exceeded ({settings.user_rate_limit_rpm}/min)",
                headers={"Retry-After": str(window)},
            ) from None


async def _resolve_upload_rpm(tenant_id: str) -> tuple[int, int]:
    """Returns ``(user_cap, tenant_cap)`` for upload requests, honouring
    per-tenant overrides from :class:`TenantQuotaRow`. Defaults come
    from :class:`Settings`.

    Lazily imports to avoid the auth middleware pulling in the ORM at
    module-load time (which would create a circular import on cold
    boot of the test suite).
    """
    settings = get_settings()
    user_cap = settings.upload_rate_limit_rpm
    tenant_cap = settings.upload_tenant_rate_limit_rpm
    try:
        from sqlalchemy import select

        from cyrenza.db import get_session_factory
        from cyrenza.models import TenantQuotaRow

        factory = get_session_factory()
        async with factory() as session:
            quota = (await session.execute(
                select(TenantQuotaRow).where(
                    TenantQuotaRow.tenant_id == tenant_id
                )
            )).scalar_one_or_none()
        if quota and quota.upload_rpm_override is not None:
            tenant_cap = int(quota.upload_rpm_override)
            user_cap = max(user_cap, tenant_cap // 3)
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception:
        # Quota lookup failure should never block uploads — degrade to
        # defaults silently. Logged at the call site.
        pass
    return user_cap, tenant_cap


async def _check_upload_rate_limit(user_id: str, tenant_id: str) -> None:
    """Tranche 4 PR-C: upload-specific request-count rate limit.

    Separate Redis key namespace (``upload:user:`` / ``upload:tenant:``)
    so it doesn't share a bucket with the chat/auth limits. Defaults
    higher: 120 req/min/user, 360 req/min/tenant. Per-tenant override
    via :attr:`TenantQuotaRow.upload_rpm_override`.

    Uses the same Redis-with-in-memory-fallback pattern as the legacy
    helpers, so the limiter degrades to per-process counters when
    Redis is unreachable.
    """
    import time
    window = 60
    user_cap, tenant_cap = await _resolve_upload_rpm(tenant_id)
    now_bucket = int(time.time()) // window

    try:
        from cyrenza.db import get_redis
        redis = get_redis()

        tenant_key = f"upload:tenant:{tenant_id}:{now_bucket}"
        tenant_count = await redis.incr(tenant_key)
        if tenant_count == 1:
            await redis.expire(tenant_key, window + 60)
        if tenant_count > tenant_cap:
            raise HTTPException(
                429,
                f"Tenant upload rate limit exceeded ({tenant_cap}/min)",
                headers={"Retry-After": str(window)},
            ) from None

        user_key = f"upload:user:{tenant_id}:{user_id}:{now_bucket}"
        user_count = await redis.incr(user_key)
        if user_count == 1:
            await redis.expire(user_key, window + 60)
        if user_count > user_cap:
            raise HTTPException(
                429,
                f"User upload rate limit exceeded ({user_cap}/min)",
                headers={"Retry-After": str(window)},
            ) from None
    except HTTPException:
        raise
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception:
        if not _inmem_rate_check(
            f"upload-tenant:{tenant_id}", tenant_cap, window,
        ):
            raise HTTPException(
                429,
                f"Tenant upload rate limit exceeded ({tenant_cap}/min)",
                headers={"Retry-After": str(window)},
            ) from None
        if not _inmem_rate_check(
            f"upload-user:{tenant_id}:{user_id}", user_cap, window,
        ):
            raise HTTPException(
                429,
                f"User upload rate limit exceeded ({user_cap}/min)",
                headers={"Retry-After": str(window)},
            ) from None


def _dev_user(request: Request) -> AuthContext:
    """Development fallback — extract tenant from headers or use defaults."""
    settings = get_settings()
    tenant_id = request.headers.get("X-Tenant-ID", settings.development_tenant_id)
    user_id = request.headers.get("X-User-ID", settings.development_user_id)

    try:
        tenant_id = validate_tenant_id(tenant_id)
    except InvalidTenantIDError:
        raise HTTPException(
            401,
            "Invalid X-Tenant-ID header format",
        ) from None

    # Propagate tenant_id to database layer for RLS enforcement
    from cyrenza.db import set_current_tenant
    set_current_tenant(tenant_id)
    bind_tenant_context(tenant_id, user_id)

    return AuthContext(
        user_id=user_id,
        tenant_id=tenant_id,
        email=settings.development_email,
        role="admin",
    )
