"""Scheduled agent run endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_org_role, require_workspace_member

router = APIRouter(tags=["schedules"])


@router.post("/schedules", status_code=201)
async def create_schedule(
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_org_role(auth, ["admin", "owner"])
    from cyrenza.models import ScheduledRunRow
    from cyrenza.scheduler.runner import _compute_next_run

    body = await request.json()
    agent_id = body.get("agent_id")
    message = body.get("message")
    cron_expression = body.get("cron_expression")
    workspace_id = body.get("workspace_id", "")

    if not all([agent_id, message, cron_expression]):
        raise HTTPException(400, "agent_id, message, and cron_expression are required")

    # Schedules create messages + artifacts; require EDITOR.
    await require_workspace_member(workspace_id, auth, session, min_role="editor")

    schedule = ScheduledRunRow(
        tenant_id=auth.tenant_id,
        workspace_id=workspace_id,
        agent_id=agent_id,
        message=message,
        cron_expression=cron_expression,
        next_run_at=_compute_next_run(cron_expression),
        created_by=auth.user_id,
    )
    session.add(schedule)
    await session.commit()
    return {"schedule_id": schedule.id, "next_run_at": schedule.next_run_at.isoformat()}


@router.get("/schedules")
async def list_schedules(
    workspace_id: str = Query(None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from sqlalchemy import select

    from cyrenza.models import ScheduledRunRow

    # Workspace membership enforcement (read-only). Only checked when
    # ``workspace_id`` is provided — listing across the entire tenant
    # remains tenant-admin-bypassed via the existing app-layer scope.
    if workspace_id:
        await require_workspace_member(
            workspace_id, auth, session, min_role="viewer",
        )

    stmt = select(ScheduledRunRow).where(ScheduledRunRow.tenant_id == auth.tenant_id)
    if workspace_id:
        stmt = stmt.where(ScheduledRunRow.workspace_id == workspace_id)
    result = await session.execute(stmt)
    return [
        {"id": s.id, "agent_id": s.agent_id, "message": s.message[:100],
         "cron_expression": s.cron_expression, "is_active": s.is_active,
         "last_run_at": s.last_run_at, "next_run_at": s.next_run_at}
        for s in result.scalars().all()
    ]


@router.delete("/schedules/{schedule_id}", status_code=204)
async def delete_schedule(
    schedule_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.models import ScheduledRunRow
    schedule = await session.get(ScheduledRunRow, schedule_id)
    if not schedule or schedule.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Schedule not found")
    # Workspace membership enforcement — delete is destructive; require EDITOR.
    if schedule.workspace_id:
        await require_workspace_member(
            schedule.workspace_id, auth, session, min_role="editor",
        )
    await session.delete(schedule)
    await session.commit()
