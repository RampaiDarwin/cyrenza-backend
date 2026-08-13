"""Workspace CRUD + member management."""

import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_workspace_member
from cyrenza.workspaces.queries import (
    active_tenant_user_by_email,
    available_workspace_slug,
    get_workspace_read_model,
    list_workspace_member_read_models,
    list_workspace_read_models,
    workspace_membership_exists,
)

router = APIRouter(tags=["workspaces"])


WorkspaceRoleValue = Literal["owner", "admin", "editor", "viewer"]


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    settings: dict[str, Any] | None = None


class WorkspaceResponse(BaseModel):
    workspace_id: str
    name: str
    slug: str
    description: str | None = None
    shared: bool
    is_personal: bool
    owner_id: str
    owner_email: str
    member_count: int
    document_count: int
    artifact_count: int
    is_archived: bool
    user_role: WorkspaceRoleValue
    settings: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class WorkspaceSettingsUpdateResponse(BaseModel):
    status: Literal["updated"]
    settings: dict[str, Any]


class WorkspaceMemberCreate(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    role: Literal["admin", "editor", "viewer"] = "viewer"


class WorkspaceMemberResponse(BaseModel):
    user_id: str
    email: str
    name: str
    role: WorkspaceRoleValue
    status: Literal["active"] = "active"
    is_active: bool
    joined_at: datetime


async def _get_workspace_response(
    workspace_id: str,
    auth: AuthContext,
    session,
) -> dict[str, Any]:
    response = await get_workspace_read_model(session, auth, workspace_id)
    if response is None:
        raise HTTPException(404, "Workspace not found")
    return response


@router.get("/workspaces", response_model=list[WorkspaceResponse])
async def list_workspaces(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    return await list_workspace_read_models(session, auth)


@router.post("/workspaces", status_code=201, response_model=WorkspaceResponse)
async def create_workspace(
    body: WorkspaceCreate,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.models import WorkspaceMemberRow, WorkspaceRow

    name = body.name.strip()
    if not name:
        raise HTTPException(400, "Workspace name is required")

    workspace_id = str(uuid.uuid4())
    slug = await available_workspace_slug(session, auth.tenant_id, name)

    workspace = WorkspaceRow(
        id=workspace_id,
        tenant_id=auth.tenant_id,
        name=name,
        slug=slug,
        description=body.description,
        owner_id=auth.user_id,
        settings=body.settings or {},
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
    return await _get_workspace_response(workspace_id, auth, session)


@router.get("/workspaces/{workspace_id}", response_model=WorkspaceResponse)
async def get_workspace(
    workspace_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    # Membership enforcement (read-only — VIEWER suffices to see metadata).
    await require_workspace_member(workspace_id, auth, session, min_role="viewer")
    return await _get_workspace_response(workspace_id, auth, session)


@router.get("/workspaces/{workspace_id}/settings", response_model=dict[str, Any])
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


@router.put(
    "/workspaces/{workspace_id}/settings",
    response_model=WorkspaceSettingsUpdateResponse,
)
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


@router.get(
    "/workspaces/{workspace_id}/members",
    response_model=list[WorkspaceMemberResponse],
)
async def list_workspace_members(
    workspace_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.models import WorkspaceRow

    # Membership enforcement — VIEWER+ can see who else is in the workspace.
    await require_workspace_member(workspace_id, auth, session, min_role="viewer")

    ws = await session.get(WorkspaceRow, workspace_id)
    if not ws or ws.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workspace not found")

    return await list_workspace_member_read_models(session, auth.tenant_id, ws)


@router.post(
    "/workspaces/{workspace_id}/members",
    status_code=201,
    response_model=WorkspaceMemberResponse,
)
async def add_workspace_member(
    workspace_id: str,
    body: WorkspaceMemberCreate,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.models import WorkspaceMemberRow, WorkspaceRow

    # Membership enforcement — adding a member requires ADMIN role on
    # the workspace (or tenant admin via bypass).
    await require_workspace_member(workspace_id, auth, session, min_role="admin")

    ws = await session.get(WorkspaceRow, workspace_id)
    if not ws or ws.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workspace not found")

    user_email = body.email.strip().lower()
    role = body.role

    user = await active_tenant_user_by_email(session, auth.tenant_id, user_email)
    if not user:
        raise HTTPException(404, "User not found in this organization")
    if user.status != "active":
        raise HTTPException(409, "User is not active")

    if await workspace_membership_exists(
        session, auth.tenant_id, workspace_id, user.id,
    ):
        raise HTTPException(409, "User is already a member")

    member = WorkspaceMemberRow(
        tenant_id=auth.tenant_id,
        workspace_id=workspace_id,
        user_id=user.id,
        role=role,
    )
    session.add(member)
    await session.commit()
    await session.refresh(member)
    return {
        "user_id": user.id,
        "email": user.email,
        "name": user.username or user.email.split("@", maxsplit=1)[0],
        "role": role,
        "status": "active",
        "is_active": True,
        "joined_at": member.joined_at,
    }
