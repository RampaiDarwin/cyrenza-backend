"""``/v1/platform/audit/logs`` — system-wide activity log read.

Wraps :class:`cyrenza.models.ActivityLogRow` with platform-admin scope
(every tenant's rows visible) + paging + simple filters.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, or_, select, text

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.models import ActivityLogRow
from cyrenza.routers.platform._common import require_platform_admin

router = APIRouter(tags=["platform"])


class AuditLog(BaseModel):
    log_id: str
    timestamp: str
    tenant_id: str
    actor_id: str
    action: str
    resource_type: str
    resource_id: str
    details: dict[str, Any]


class AuditLogsResponse(BaseModel):
    logs: list[AuditLog]
    total: int
    page: int
    page_size: int


@router.get("/platform/audit/logs", response_model=AuditLogsResponse)
async def audit_logs(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    action: str | None = Query(None),
    actor_id: str | None = Query(None),
    tenant_id: str | None = Query(None),
    resource_type: str | None = Query(None),
    since: str | None = Query(None),
    q: str | None = Query(None),
) -> AuditLogsResponse:
    require_platform_admin(auth)
    await session.execute(text("SET LOCAL app.is_admin = 'true'"))

    stmt = select(ActivityLogRow)
    if action:
        stmt = stmt.where(ActivityLogRow.action.like(f"{action}%"))
    if actor_id:
        stmt = stmt.where(ActivityLogRow.actor_id == actor_id)
    if tenant_id:
        stmt = stmt.where(ActivityLogRow.tenant_id == tenant_id)
    if resource_type:
        stmt = stmt.where(ActivityLogRow.resource_type == resource_type)
    if since:
        try:
            stmt = stmt.where(
                ActivityLogRow.created_at >= datetime.fromisoformat(since)
            )
        except ValueError:
            pass  # rationale: ignore malformed since; surface no rows instead of 500
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(or_(
            func.lower(ActivityLogRow.action).like(like),
            func.lower(ActivityLogRow.resource_type).like(like),
            func.lower(ActivityLogRow.resource_id).like(like),
        ))

    total = (await session.execute(
        select(func.count()).select_from(stmt.subquery())
    )).scalar_one()
    rows = (await session.execute(
        stmt.order_by(ActivityLogRow.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )).scalars().all()

    logs = [
        AuditLog(
            log_id=r.id,
            timestamp=r.created_at.isoformat() if r.created_at else "",
            tenant_id=r.tenant_id or "",
            actor_id=r.actor_id or "",
            action=r.action or "",
            resource_type=r.resource_type or "",
            resource_id=r.resource_id or "",
            details=r.details or {},
        )
        for r in rows
    ]
    return AuditLogsResponse(
        logs=logs, total=int(total), page=page, page_size=page_size,
    )


__all__ = ["router"]
