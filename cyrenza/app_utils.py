"""
Shared helpers used across multiple routers.
Extracted from app.py to avoid circular imports.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Any

import structlog
from fastapi import HTTPException
from fastapi.responses import Response

from cyrenza.auth.middleware import AuthContext
from cyrenza.config import get_settings
from cyrenza.db import get_redis

logger = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# SSE Response (bypasses FastAPI buffering for token-by-token delivery)
# ---------------------------------------------------------------------------

class SSEResponse(Response):
    """Streaming SSE response that flushes every event immediately via raw ASGI send().

    Unlike StreamingResponse which can coalesce small chunks, this sends each
    yielded bytes object as its own ``http.response.body`` frame with
    ``more_body=True``, guaranteeing the client receives every SSE event the
    instant it's produced — true token-by-token delivery.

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
        await send({
            "type": "http.response.start",
            "status": self.status_code,
            "headers": headers,
        })
        async for chunk in self.generator:
            if chunk:
                await send({
                    "type": "http.response.body",
                    "body": chunk if isinstance(chunk, bytes) else chunk.encode(),
                    "more_body": True,
                })
        await send({"type": "http.response.body", "body": b"", "more_body": False})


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
    if auth.role not in ("admin", "super_admin"):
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

async def validate_workspace_access(workspace_id: str, tenant_id: str, session) -> None:
    """Verify workspace belongs to tenant. Raises 403 on mismatch."""
    if not workspace_id:
        return
    from cyrenza.models import WorkspaceRow
    ws = await session.get(WorkspaceRow, workspace_id)
    if not ws or ws.tenant_id != tenant_id:
        raise HTTPException(403, "Access denied to workspace")


# ---------------------------------------------------------------------------
# Storage quota check
# ---------------------------------------------------------------------------

async def check_storage_quota(tenant_id: str, session) -> None:
    """Check if tenant has exceeded their storage quota."""
    from sqlalchemy import func as sqlfunc
    from cyrenza.models import TenantRow, VaultFileRow
    import sqlalchemy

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
    """Fire-and-forget activity logging. Never blocks the request."""
    try:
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
        if db:
            db.add(entry)
            await db.flush()
        else:
            from cyrenza.db import _session_factory
            if _session_factory:
                async with _session_factory() as session:
                    session.add(entry)
                    await session.commit()
    # rationale: utility guard; fall back to default on any lookup failure
    except Exception as e:
        logger.debug("activity_log_failed", action=action, error=str(e))
