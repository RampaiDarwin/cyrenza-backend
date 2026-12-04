"""
Shared helpers used across multiple routers.
Extracted from app.py to avoid circular imports.
"""

from __future__ import annotations

import asyncio
import re
from contextlib import aclosing
from typing import Any

import structlog
from fastapi import HTTPException
from fastapi.responses import Response

from cyrenza.auth.middleware import AuthContext
from cyrenza.db import get_redis

logger = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# SSE Response (bypasses FastAPI buffering for token-by-token delivery)
# ---------------------------------------------------------------------------

class SSEResponse(Response):
    """SSE delivery that sends each yielded frame through raw ASGI send().

    Unlike StreamingResponse which can coalesce small chunks, this sends each
    yielded bytes object as its own ``http.response.body`` frame with
    ``more_body=True``. Transport loss closes this reader deterministically;
    the Assistant producer has a separate supervised lifetime.

    ``extra_headers`` (Phase A1): optional list of ``(name, value)`` byte
    tuples appended to the response. Used to surface ``X-Stream-ID`` so
    the client knows the id it passes back to the resume endpoint.
    """
    media_type = "text/event-stream"

    def __init__(
        self,
        generator,
        status_code: int = 200,
        extra_headers: list[tuple[bytes, bytes]] | None = None,
    ):
        self.generator = generator
        self._extra_headers = list(extra_headers or [])
        super().__init__(status_code=status_code)

    async def __call__(self, scope, receive, send):
        headers: list[tuple[bytes, bytes]] = [
            (b"content-type", b"text/event-stream; charset=utf-8"),
            (b"cache-control", b"no-cache, no-store, no-transform"),
            (b"connection", b"keep-alive"),
            (b"x-accel-buffering", b"no"),
        ]
        headers.extend(self._extra_headers)
        async def deliver():
            async with aclosing(self.generator):
                await send({"type": "http.response.start", "status": self.status_code, "headers": headers})
                async for chunk in self.generator:
                    if chunk:
                        await send({
                            "type": "http.response.body",
                            "body": chunk if isinstance(chunk, bytes) else chunk.encode(),
                            "more_body": True,
                        })
                await send({"type": "http.response.body", "body": b"", "more_body": False})

        async def disconnected():
            while True:
                if (await receive())["type"] == "http.disconnect":
                    return

        # supervised: request-owned tasks are cancelled and gathered below.
        delivery = asyncio.create_task(deliver())
        # supervised: request-owned tasks are cancelled and gathered below.
        listener = asyncio.create_task(disconnected())
        try:
            done, _ = await asyncio.wait({delivery, listener}, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                await task
        except OSError:
            # ASGI servers may report a disconnected socket through send().
            pass
        finally:
            for task in (delivery, listener):
                if not task.done():
                    task.cancel()
            await asyncio.gather(delivery, listener, return_exceptions=True)


# ---------------------------------------------------------------------------
# Storage limits by plan
# ---------------------------------------------------------------------------

STORAGE_LIMITS_GB = {
    "starter": 5_120,      # 5 TB
    "business": 25_600,    # 25 TB
    "enterprise": 102_400, # 100 TB (effectively unlimited)
}


# ---------------------------------------------------------------------------
# Role checks
# ---------------------------------------------------------------------------

def require_org_role(auth: AuthContext, roles: list[str]):
    if auth.role not in roles:
        raise HTTPException(403, "Insufficient permissions")


def require_admin(auth: AuthContext):
    # ``owner`` outranks ``admin`` (full firm-owner privileges) and must pass
    # every admin gate, including Firm Intelligence, quotas, and security.
    if auth.role not in ("owner", "admin", "super_admin"):
        raise HTTPException(403, "Admin access required")


# ---------------------------------------------------------------------------
# Rate limiting (Redis sliding window)
# ---------------------------------------------------------------------------

async def check_rate_limit(key: str, max_requests: int, window_seconds: int) -> None:
    """Check rate limit using Redis INCR + EXPIRE. Raises 429 if exceeded."""
    try:
        import time
        redis = get_redis()
        bucket = f"ratelimit:{key}:{int(time.time()) // window_seconds}"
        count = await redis.incr(bucket)
        if count == 1:
            await redis.expire(bucket, window_seconds)
        if count > max_requests:
            raise HTTPException(
                429,
                "Too many requests",
                headers={"Retry-After": str(window_seconds)},
            )
    except HTTPException:
        raise
    # rationale: utility guard; fall back to default on any lookup failure
    except Exception:
        pass  # If Redis is down, don't block the request


# ---------------------------------------------------------------------------
# Workspace access validation
# ---------------------------------------------------------------------------

# Role hierarchy used by ``require_workspace_member``. Higher rank = more
# authority. A member's role must rank >= the endpoint's required min_role.
_WORKSPACE_ROLE_RANK = {
    "viewer": 1,
    "editor": 2,
    "admin": 3,
    "owner": 4,
}


def _workspace_role_at_least(member_role: str, min_role: str) -> bool:
    """True if ``member_role`` is at or above ``min_role`` in the
    workspace role hierarchy. Unknown roles fail closed (False)."""
    actual = _WORKSPACE_ROLE_RANK.get((member_role or "").lower(), 0)
    required = _WORKSPACE_ROLE_RANK.get((min_role or "").lower(), 0)
    return actual >= required


async def validate_workspace_access(workspace_id: str, tenant_id: str, session) -> None:
    """Verify workspace belongs to tenant. Raises 403 on mismatch.

    DEPRECATED — this function checks tenant scope only. Cross-workspace
    access within the same tenant was wide open before
    ``require_workspace_member`` shipped. New callers should use
    :func:`require_workspace_member`. Existing callers are being
    migrated; the function is preserved during the transition so the
    audit can land file-by-file.
    """
    if not workspace_id:
        return
    from cyrenza.models import WorkspaceRow
    ws = await session.get(WorkspaceRow, workspace_id)
    if not ws or ws.tenant_id != tenant_id:
        raise HTTPException(403, "Access denied to workspace")


async def list_firm_workspace_ids(*, tenant_id: str, session) -> list[str]:
    """Return every workspace owned by one firm/tenant.

    Workspaces remain collaboration and source-access boundaries. This helper
    is intentionally reserved for information that has crossed a governed
    firm boundary, such as published Firm Standards, final Deal Precedent, and
    approved Performance Learning. Callers must not use it to bypass access to
    raw Deals, Vault evidence, conversations, or working material.
    """
    from sqlalchemy import select

    from cyrenza.models import WorkspaceRow

    return list((await session.scalars(
        select(WorkspaceRow.id).where(WorkspaceRow.tenant_id == tenant_id),
    )).all())


async def require_workspace_member(
    workspace_id: str | None,
    auth: AuthContext,
    session,
    *,
    min_role: str = "viewer",
    bypass_tenant_admin: bool = True,
) -> Any:
    """Enforce workspace-scoped access — verify caller is a member of the
    workspace at the required role, raising 403/404 on failure.

    Returns the matching ``WorkspaceMemberRow`` (or ``None`` for a permitted
    firm-admin bypass, workspace owner, or no-workspace request).

    Authority hierarchy:

      * Tenant ``UserRole.SUPER_ADMIN`` / ``UserRole.ADMIN`` — bypass for
        shared workspaces only. Personal workspaces remain private to their
        principal owner. Disable the shared-workspace bypass with
        ``bypass_tenant_admin=False`` for endpoints where even tenant
        admins must be explicit members (e.g. data exports of a single
        workspace's content).
      * ``WorkspaceRow.owner_id == auth.user_id`` — the principal owner
        always passes.
      * ``WorkspaceMemberRow`` row + role >= ``min_role``.

    Failure modes:

      * Falsy ``workspace_id`` → return ``None`` (caller using
        tenant-scoped access, no workspace gate to apply).
      * Workspace not found OR ``ws.tenant_id != auth.tenant_id`` → 404
        (hides cross-tenant existence; mirrors the G6 pattern).
      * Personal workspace AND not the owner → 403.
      * No member row + not owner + not tenant admin → 403.
      * Member exists but role < min_role → 403 with the actual role
        echoed (so the FE can show "you need EDITOR; you have VIEWER").

    The ``min_role`` argument accepts ``WorkspaceRole`` enum values
    or raw strings; comparison is case-insensitive.
    """
    if not workspace_id:
        return None

    from sqlalchemy import select

    from cyrenza.models import (
        UserRole,
        WorkspaceMemberRow,
        WorkspaceRow,
    )

    ws = await session.scalar(select(WorkspaceRow).where(
        WorkspaceRow.id == workspace_id, WorkspaceRow.tenant_id == auth.tenant_id,
    ).execution_options(populate_existing=True))
    if not ws:
        # 404 hides cross-tenant existence — same pattern as G6.
        raise HTTPException(404, "Workspace not found")

    if min_role.lower() != "viewer":
        from cyrenza.security.purge_lock import require_account_write_access

        try:
            await require_account_write_access(session, auth.user_id, tenant_id=auth.tenant_id)
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc

    # Workspace principal owner outranks the member-row role check —
    # they always have OWNER-level authority by definition.
    if ws.owner_id == auth.user_id:
        return None

    # A personal workspace is a single-user product boundary. Firm admins do
    # not silently enter it through the ordinary workspace-admin bypass.
    # Compliance access, if ever required, must use an explicitly privileged
    # and audited security operation rather than normal product APIs.
    if getattr(ws, "is_personal", False):
        raise HTTPException(403, "Cannot access another user's personal workspace")

    # Tenant-admin bypass applies to shared workspaces only.
    if bypass_tenant_admin and auth.role in (
        UserRole.OWNER.value, UserRole.ADMIN.value, UserRole.SUPER_ADMIN.value,
    ):
        return None

    # Look up the member row.
    member_stmt = (
        select(WorkspaceMemberRow)
        .where(
            WorkspaceMemberRow.tenant_id == auth.tenant_id,
            WorkspaceMemberRow.workspace_id == workspace_id,
            WorkspaceMemberRow.user_id == auth.user_id,
        )
        .limit(1)
        .execution_options(populate_existing=True)
    )
    member = (await session.execute(member_stmt)).scalar_one_or_none()
    if member is None:
        raise HTTPException(403, "Not a member of this workspace")

    # Role enforcement.
    if not _workspace_role_at_least(member.role, min_role):
        raise HTTPException(
            403,
            f"Insufficient workspace role: have {member.role!r}, need {min_role!r}",
        )

    return member


async def list_user_visible_workspace_ids(
    *, tenant_id: str, user_id: str, session,
) -> list[str]:
    """Return every workspace_id in ``tenant_id`` the user can
    see, by either owning it (covers the personal-workspace default
    case) or being a member of it (covers shared-workspace
    collaboration).

    This is the canonical "what's mine to see" filter for any
    user-scoped product query. Tenant-only
    filtering would leak across users in the same tenant; this
    function is the workspace-membership clause those queries
    should join through.

    Returns an empty list when the user owns/joins nothing — the
    caller's filter then matches no rows, which is the correct
    behaviour for a brand-new user without their personal workspace
    set up yet.
    """
    from sqlalchemy import and_, or_, select

    from cyrenza.models import WorkspaceMemberRow, WorkspaceRow

    stmt = (
        select(WorkspaceRow.id)
        .where(WorkspaceRow.tenant_id == tenant_id)
        .where(WorkspaceRow.is_active.is_(True))
        .where(
            or_(
                WorkspaceRow.owner_id == user_id,
                and_(
                    WorkspaceRow.is_personal.is_(False),
                    WorkspaceRow.id.in_(
                        select(WorkspaceMemberRow.workspace_id)
                        .where(
                            WorkspaceMemberRow.tenant_id == tenant_id,
                            WorkspaceMemberRow.user_id == user_id,
                        )
                    ),
                ),
            )
        )
    )
    rows = (await session.execute(stmt)).all()
    return [r[0] for r in rows]


# ---------------------------------------------------------------------------
# Storage quota check
# ---------------------------------------------------------------------------

async def check_storage_quota(tenant_id: str, session) -> None:
    """Check if tenant has exceeded their storage quota."""
    import sqlalchemy
    from sqlalchemy import func as sqlfunc

    from cyrenza.models import TenantRow, VaultFileRow

    tenant = await session.get(TenantRow, tenant_id)
    if not tenant:
        return

    limit_gb = STORAGE_LIMITS_GB.get(tenant.plan, 5_120)
    limit_bytes = limit_gb * 1024 * 1024 * 1024

    # Tranche 4: ``document_type='folder'`` rows are gone — folders
    # live in vault_folders now and don't count against storage. So
    # we can simplify to a straight tenant-scoped sum.
    used = (await session.execute(
        sqlalchemy.select(sqlfunc.coalesce(sqlfunc.sum(VaultFileRow.size_bytes), 0))
        .where(VaultFileRow.tenant_id == tenant_id)
    )).scalar() or 0

    if used >= limit_bytes:
        used_gb = round(used / (1024 ** 3), 1)
        raise HTTPException(
            413,
            f"Storage quota exceeded ({used_gb} GB used of {limit_gb} GB on {tenant.plan} plan)"
        )


# ---------------------------------------------------------------------------
# Vault folder helpers
# ---------------------------------------------------------------------------

def looks_like_id(value: str) -> bool:
    """Check if a string looks like a UUID or hex hash (not a human folder name)."""
    if re.match(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$', value, re.I):
        return True
    if re.match(r'^[0-9a-f]{32,}$', value, re.I):
        return True
    return False


# Common spellings clients use for the "which folder?" upload param.
# Order matters: the first non-empty value wins. The bug fix added
# ``folder_id`` and ``folderId`` after a frontend was found uploading
# without the ``folder`` field, causing files to silently land at root
# and look like they had "disappeared" on the next folder-scoped list.
_FOLDER_PARAM_ALIASES = (
    "folder",
    "folder_id",
    "folderId",
    "parent_folder",
    "parentFolder",
    "parent",
)


def extract_folder_param(folder_query: str | None, form: Any) -> str | None:
    """Return the folder identifier from an upload request, accepting a
    handful of common parameter spellings.

    Precedence:
      1. ``folder`` query string (canonical, unchanged)
      2. ``folder`` form field
      3. ``folder_id`` / ``folderId`` form field
      4. ``parent_folder`` / ``parentFolder`` / ``parent`` form field

    A value is considered present only if it's a non-empty string after
    ``str.strip()``. Returns ``None`` when nothing usable is found so
    the caller's fallback (file lands at root) is preserved.
    """
    if folder_query and isinstance(folder_query, str) and folder_query.strip():
        return folder_query.strip()
    if form is None:
        return None
    for key in _FOLDER_PARAM_ALIASES:
        try:
            val = form.get(key)
        # rationale: utility guard; fall back to default on any lookup failure
        except Exception:
            continue
        if val and isinstance(val, str) and val.strip():
            return val.strip()
    return None


async def resolve_folder_path(
    folder_id: str, tenant_id: str, workspace_id: str, session
) -> str | None:
    """Resolve a folder identifier to its display path.

    Tranche 4 rewrite: folders are first-class rows in ``vault_folders``.
    This function is a thin lookup against the new table — no hash
    machinery, no implicit-text-path scan, no triple-headed dispatch.

    Returns the materialised path of the folder (e.g. ``"Drafts/2026"``)
    or ``None`` if the id doesn't resolve in this workspace. Soft-
    deleted folders return ``None`` (treated as missing for routing
    purposes — restore-then-resolve is a separate flow).

    Kept around as a convenience for paths that need a display string;
    new code should use :func:`cyrenza.vault.folders.get_folder_or_404`
    when it needs the row, and :func:`folder_path_or_root` when it just
    needs the breadcrumb.
    """
    from cyrenza.models import VaultFolderRow

    if not folder_id:
        return None

    row = await session.get(VaultFolderRow, folder_id)
    if (row is None or row.tenant_id != tenant_id
            or row.workspace_id != workspace_id
            or row.deleted_at is not None):
        return None
    return row.path


# ---------------------------------------------------------------------------
# Activity logging (fire-and-forget)
# ---------------------------------------------------------------------------

async def log_activity(
    auth: AuthContext,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    details: dict | None = None,
    db: Any = None,
) -> None:
    """Persist an activity entry without creating a second business boundary.

    When the caller supplies its transaction, the audit row is part of that
    transaction: a flush failure propagates so the whole mutation rolls back
    cleanly. Swallowing that error would leave SQLAlchemy in a failed state and
    make later operations fail for an unrelated reason. Best-effort behaviour
    is reserved for the independent-session path.
    """
    from cyrenza.models import ActivityLogRow

    entry = ActivityLogRow(
        tenant_id=auth.tenant_id,
        actor_id=auth.user_id,
        actor_email=auth.email,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        details=details or {},
    )
    if db is not None:
        db.add(entry)
        await db.flush()
        return

    try:
        from cyrenza.db import _session_factory
        if _session_factory:
            async with _session_factory() as session:
                session.add(entry)
                await session.commit()
    # rationale: utility guard; fall back to default on any lookup failure
    except Exception as e:
        logger.debug("activity_log_failed", action=action, error=str(e))
