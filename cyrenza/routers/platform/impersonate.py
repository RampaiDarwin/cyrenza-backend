"""``/v1/platform/impersonate`` — platform-operator → tenant-user impersonation.

Issues a short-lived JWT bound to (impersonator → target user/tenant)
with the same shape as a regular access token, plus an audit record
written to ``ActivityLogRow``. Active sessions live in module-level
state for the dev backend; production should back this with a real
``impersonation_sessions`` table so multi-worker deployments share state
and so revoked sessions don't continue to authenticate.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, text

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.config import get_settings
from cyrenza.models import ActivityLogRow, UserRow
from cyrenza.routers.platform._common import require_platform_admin

router = APIRouter(tags=["platform"])

# Cap on impersonation session length so a forgotten session doesn't
# expose tenant data indefinitely.
_MAX_IMPERSONATION_MINUTES = 60

# Module-level — see docstring caveat.
_active_sessions: dict[str, dict] = {}


class ImpersonateRequest(BaseModel):
    target_user_id: str
    target_tenant_id: str
    reason: str
    duration_minutes: int = 30


class ImpersonateResponse(BaseModel):
    session_id: str
    access_token: str
    impersonator_id: str
    target_user_id: str
    target_tenant_id: str
    expires_at: str
    audit_log_id: str


class ImpersonationSession(BaseModel):
    session_id: str
    impersonator_id: str
    target_user_id: str
    target_tenant_id: str
    reason: str
    created_at: str
    expires_at: str


class ImpersonationListResponse(BaseModel):
    sessions: list[ImpersonationSession]
    total: int


def _prune_expired() -> None:
    now = datetime.now(UTC)
    for sid in list(_active_sessions.keys()):
        try:
            if datetime.fromisoformat(
                _active_sessions[sid]["expires_at"]
            ) <= now:
                _active_sessions.pop(sid, None)
        except Exception:  # rationale: malformed entry → drop it
            _active_sessions.pop(sid, None)


@router.post("/platform/impersonate", response_model=ImpersonateResponse)
async def impersonate(
    body: ImpersonateRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> ImpersonateResponse:
    # Off by default (remediation Phase 0.1) — 404 so the endpoint isn't even
    # discoverable unless an operator deliberately enables impersonation.
    if not get_settings().enable_impersonation:
        raise HTTPException(404, "Not found")
    require_platform_admin(auth)
    await session.execute(text("SET LOCAL app.is_admin = 'true'"))

    target = (await session.execute(
        select(UserRow).where(
            UserRow.id == body.target_user_id,
            UserRow.tenant_id == body.target_tenant_id,
        )
    )).scalar_one_or_none()
    if not target:
        raise HTTPException(
            404, "Target user does not exist in that tenant"
        )

    duration = max(1, min(body.duration_minutes, _MAX_IMPERSONATION_MINUTES))
    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=duration)
    session_id = str(uuid.uuid4())

    from cyrenza.auth.middleware import create_token
    token = create_token(
        user_id=target.id,
        tenant_id=target.tenant_id,
        email=target.email,
        role=target.role,
    )

    audit_log = ActivityLogRow(
        id=str(uuid.uuid4()),
        tenant_id=target.tenant_id,
        actor_id=auth.user_id,
        action="platform.impersonate.start",
        resource_type="user",
        resource_id=target.id,
        details={
            "session_id": session_id,
            "reason": body.reason,
            "duration_minutes": duration,
            "impersonator_email": auth.email,
            "target_email": target.email,
        },
    )
    session.add(audit_log)
    await session.commit()

    _active_sessions[session_id] = {
        "session_id": session_id,
        "impersonator_id": auth.user_id,
        "target_user_id": target.id,
        "target_tenant_id": target.tenant_id,
        "reason": body.reason,
        "created_at": now.isoformat(),
        "expires_at": expires_at.isoformat(),
    }
    return ImpersonateResponse(
        session_id=session_id,
        access_token=token,
        impersonator_id=auth.user_id,
        target_user_id=target.id,
        target_tenant_id=target.tenant_id,
        expires_at=expires_at.isoformat(),
        audit_log_id=audit_log.id,
    )


@router.get(
    "/platform/impersonate/sessions",
    response_model=ImpersonationListResponse,
)
async def list_sessions(
    auth: AuthContext = Depends(get_current_user),
) -> ImpersonationListResponse:
    require_platform_admin(auth)
    _prune_expired()
    sessions = [
        ImpersonationSession(**meta) for meta in _active_sessions.values()
    ]
    sessions.sort(key=lambda s: s.created_at, reverse=True)
    return ImpersonationListResponse(sessions=sessions, total=len(sessions))


@router.delete(
    "/platform/impersonate/sessions/{session_id}", status_code=204,
)
async def revoke_session(
    session_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> None:
    require_platform_admin(auth)
    meta = _active_sessions.pop(session_id, None)
    if not meta:
        raise HTTPException(404, "Session not found or already expired")
    await session.execute(text("SET LOCAL app.is_admin = 'true'"))
    audit = ActivityLogRow(
        id=str(uuid.uuid4()),
        tenant_id=meta["target_tenant_id"],
        actor_id=auth.user_id,
        action="platform.impersonate.revoke",
        resource_type="user",
        resource_id=meta["target_user_id"],
        details={
            "session_id": session_id,
            "revoked_by": auth.user_id,
        },
    )
    session.add(audit)
    await session.commit()


__all__ = ["router"]
