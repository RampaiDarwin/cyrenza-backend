"""Workspace CRUD + member management."""

import re
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_workspace_member

router = APIRouter(tags=["workspaces"])


@router.get("/workspaces")
async def list_workspaces(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.models import WorkspaceRow

    stmt = (
        select(WorkspaceRow)
        .where(
            WorkspaceRow.tenant_id == auth.tenant_id,
            WorkspaceRow.is_active.is_(True),
        )
        .order_by(WorkspaceRow.created_at.desc())
    )
    result = await session.execute(stmt)
    return [
        {
            "workspace_id": w.id,
            "name": w.name,
            "slug": w.slug,
            "description": w.description,
            "is_personal": w.is_personal,
            "owner_id": w.owner_id,
            "created_at": w.created_at,
        }
        for w in result.scalars().all()
    ]


@router.post("/workspaces", status_code=201)
async def create_workspace(
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.models import WorkspaceMemberRow, WorkspaceRow

    body = await request.json()
    name = body.get("name")
    if not name:
        raise HTTPException(400, "Workspace name is required")

    workspace_id = str(uuid.uuid4())
    slug = re.sub(r'[^\w\s-]', '', name.lower())
    slug = re.sub(r'[-\s]+', '-', slug)[:50]

    workspace = WorkspaceRow(
        id=workspace_id,
        tenant_id=auth.tenant_id,
        name=name,
        slug=slug,
        description=body.get("description"),
        owner_id=auth.user_id,
    )
    session.add(workspace)

    member = WorkspaceMemberRow(
        tenant_id=auth.tenant_id,
        workspace_id=workspace_id,
        user_id=auth.user_id,
        role="owner",
    )
    session.add(member)

    await session.commit()
    return {
        "workspace_id": workspace_id,
        "name": name,
        "slug": slug,
    }


@router.get("/workspaces/{workspace_id}")
async def get_workspace(
    workspace_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.models import WorkspaceRow
    # Membership enforcement (read-only — VIEWER suffices to see metadata).
    await require_workspace_member(workspace_id, auth, session, min_role="viewer")
    ws = await session.get(WorkspaceRow, workspace_id)
    if not ws or ws.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workspace not found")
    return {
        "workspace_id": ws.id,
        "name": ws.name,
        "slug": ws.slug,
        "description": ws.description,
        "is_personal": ws.is_personal,
        "owner_id": ws.owner_id,
        "settings": ws.settings,
        "created_at": ws.created_at,
    }


@router.get("/workspaces/{workspace_id}/settings")
async def get_workspace_settings(
    workspace_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.models import WorkspaceRow
    # Membership enforcement — settings visible to VIEWER+.
    await require_workspace_member(workspace_id, auth, session, min_role="viewer")
    ws = await session.get(WorkspaceRow, workspace_id)
    if not ws or ws.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workspace not found")
    if ws.is_personal and ws.owner_id != auth.user_id:
        raise HTTPException(403, "Cannot access another user's personal workspace settings")
    return ws.settings or {}


@router.put("/workspaces/{workspace_id}/settings")
async def update_workspace_settings(
    workspace_id: str,
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.models import WorkspaceRow
    # Membership enforcement — settings mutation requires ADMIN.
    await require_workspace_member(workspace_id, auth, session, min_role="admin")
    ws = await session.get(WorkspaceRow, workspace_id)
    if not ws or ws.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workspace not found")
    if ws.is_personal and ws.owner_id != auth.user_id:
        raise HTTPException(403, "Cannot modify another user's personal workspace settings")

    body = await request.json()
    current = ws.settings or {}

    allowed_keys = {"default_agent_id"}
    for key in allowed_keys:
        if key in body:
            current[key] = body[key]

    ws.settings = current
    await session.commit()
    return {"status": "updated", "settings": current}


@router.get("/workspaces/{workspace_id}/members")
async def list_workspace_members(
    workspace_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.models import UserRow, WorkspaceMemberRow, WorkspaceRow

    # Membership enforcement — VIEWER+ can see who else is in the workspace.
    await require_workspace_member(workspace_id, auth, session, min_role="viewer")

    ws = await session.get(WorkspaceRow, workspace_id)
    if not ws or ws.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workspace not found")

    stmt = (
        select(WorkspaceMemberRow, UserRow)
        .join(UserRow, WorkspaceMemberRow.user_id == UserRow.id)
        .where(WorkspaceMemberRow.workspace_id == workspace_id)
        .where(WorkspaceMemberRow.tenant_id == auth.tenant_id)
    )
    result = await session.execute(stmt)
    return [
        {
            "user_id": member.user_id,
            "role": member.role,
            "email": user.email,
            "username": user.username,
            "joined_at": member.joined_at,
        }
        for member, user in result.all()
    ]


@router.post("/workspaces/{workspace_id}/members", status_code=201)
async def add_workspace_member(
    workspace_id: str,
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.models import UserRow, WorkspaceMemberRow, WorkspaceRow

    # Membership enforcement — adding a member requires ADMIN role on
    # the workspace (or tenant admin via bypass).
    await require_workspace_member(workspace_id, auth, session, min_role="admin")

    ws = await session.get(WorkspaceRow, workspace_id)
    if not ws or ws.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workspace not found")

    body = await request.json()
    user_email = body.get("email")
    role = body.get("role", "viewer")

    if not user_email:
        raise HTTPException(400, "Email is required")

    stmt = select(UserRow).where(
        UserRow.email == user_email,
        UserRow.tenant_id == auth.tenant_id,
    )
    result = await session.execute(stmt)
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(404, "User not found in this organization")

    member_stmt = select(WorkspaceMemberRow).where(
        WorkspaceMemberRow.tenant_id == auth.tenant_id,
        WorkspaceMemberRow.workspace_id == workspace_id,
        WorkspaceMemberRow.user_id == user.id,
    )
    result = await session.execute(member_stmt)
    if result.scalar_one_or_none():
        raise HTTPException(409, "User is already a member")

    member = WorkspaceMemberRow(
        tenant_id=auth.tenant_id,
        workspace_id=workspace_id,
        user_id=user.id,
        role=role,
    )
    session.add(member)
    await session.commit()
    return {"status": "added", "user_id": user.id, "role": role}
