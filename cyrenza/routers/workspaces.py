"""Workspace CRUD + member management."""

import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import log_activity, require_workspace_member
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


class WorkspaceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=4000)


class WorkspaceLifecycleResponse(BaseModel):
    status: Literal["archived", "restored"]
    workspace_id: str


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


class WorkspaceMemberUpdate(BaseModel):
    role: Literal["admin", "editor", "viewer"]


class WorkspaceOwnershipTransfer(BaseModel):
    user_id: str = Field(min_length=1, max_length=36)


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
    include_archived: bool = Query(False),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    return await list_workspace_read_models(
        session, auth, include_archived=include_archived,
    )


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
    # The workspace is the authoritative parent of its owner membership.
    # Flush it first explicitly: the production PostgreSQL path must never
    # depend on ORM insert ordering for two independently mapped rows.
    await session.flush()

    member = WorkspaceMemberRow(
        tenant_id=auth.tenant_id,
        workspace_id=workspace_id,
        user_id=auth.user_id,
        role="owner",
    )
    session.add(member)

    await log_activity(
        auth,
        "workspace.created",
        "workspace",
        workspace_id,
        {"name": name, "kind": "shared"},
        session,
    )
    await session.commit()
    return await _get_workspace_response(workspace_id, auth, session)


@router.patch("/workspaces/{workspace_id}", response_model=WorkspaceResponse)
async def update_workspace(
    workspace_id: str,
    body: WorkspaceUpdate,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.models import WorkspaceRow

    await require_workspace_member(workspace_id, auth, session, min_role="admin")
    workspace = await session.get(WorkspaceRow, workspace_id)
    if workspace is None or workspace.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workspace not found")
    if not workspace.is_active:
        raise HTTPException(409, "Archived workspace must be restored before editing")
    changes = body.model_dump(exclude_unset=True)
    if workspace.is_personal and "name" in changes:
        raise HTTPException(409, "Personal workspace identity is system managed")
    if "name" in changes:
        name = str(changes["name"] or "").strip()
        if not name:
            raise HTTPException(400, "Workspace name is required")
        workspace.name = name
        workspace.slug = await available_workspace_slug(
            session, auth.tenant_id, name,
        )
    if "description" in changes:
        workspace.description = changes["description"]
    await log_activity(
        auth, "workspace.updated", "workspace", workspace.id, changes, session,
    )
    await session.commit()
    return await _get_workspace_response(workspace.id, auth, session)


@router.post(
    "/workspaces/{workspace_id}/archive",
    response_model=WorkspaceLifecycleResponse,
)
async def archive_workspace(
    workspace_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.models import WorkspaceRow

    await require_workspace_member(workspace_id, auth, session, min_role="admin")
    workspace = await session.get(WorkspaceRow, workspace_id)
    if workspace is None or workspace.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workspace not found")
    if workspace.is_personal:
        raise HTTPException(409, "A personal workspace cannot be archived manually")
    workspace.is_active = False
    await log_activity(
        auth, "workspace.archived", "workspace", workspace.id, db=session,
    )
    await session.commit()
    return {"status": "archived", "workspace_id": workspace.id}


@router.post(
    "/workspaces/{workspace_id}/restore",
    response_model=WorkspaceLifecycleResponse,
)
async def restore_workspace(
    workspace_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.models import WorkspaceRow

    await require_workspace_member(workspace_id, auth, session, min_role="admin")
    workspace = await session.get(WorkspaceRow, workspace_id)
    if workspace is None or workspace.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workspace not found")
    if workspace.is_personal:
        raise HTTPException(409, "A personal workspace is restored with its user")
    workspace.is_active = True
    await log_activity(
        auth, "workspace.restored", "workspace", workspace.id, db=session,
    )
    await session.commit()
    return {"status": "restored", "workspace_id": workspace.id}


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
    if not ws.is_active:
        raise HTTPException(409, "Archived workspace must be restored before changing settings")
    if ws.is_personal and ws.owner_id != auth.user_id:
        raise HTTPException(403, "Cannot modify another user's personal workspace settings")

    body = await request.json()
    current = ws.settings or {}

    allowed_keys = {"default_agent_id", "default_currency"}
    for key in allowed_keys:
        if key in body:
            value = body[key]
            if key == "default_currency":
                value = str(value or "").strip().upper()
                if len(value) != 3 or not value.isalpha():
                    raise HTTPException(422, "default_currency must be a three-letter ISO currency code")
            current[key] = value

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
    if ws.is_personal:
        raise HTTPException(409, "A personal workspace cannot have members")
    if not ws.is_active:
        raise HTTPException(409, "Archived workspace must be restored before adding members")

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
    await log_activity(
        auth,
        "workspace.member_added",
        "workspace",
        workspace_id,
        {"user_id": user.id, "role": role},
        session,
    )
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


@router.patch(
    "/workspaces/{workspace_id}/members/{user_id}",
    response_model=WorkspaceMemberResponse,
)
async def update_workspace_member(
    workspace_id: str,
    user_id: str,
    body: WorkspaceMemberUpdate,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from sqlalchemy import select

    from cyrenza.models import UserRow, WorkspaceMemberRow, WorkspaceRow

    await require_workspace_member(workspace_id, auth, session, min_role="admin")
    workspace = await session.get(WorkspaceRow, workspace_id)
    if workspace is None or workspace.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workspace not found")
    if workspace.is_personal:
        raise HTTPException(409, "A personal workspace cannot have members")
    if not workspace.is_active:
        raise HTTPException(409, "Archived workspace must be restored before changing members")
    if workspace.owner_id == user_id:
        raise HTTPException(409, "Transfer workspace ownership before changing the owner")
    member = await session.scalar(select(WorkspaceMemberRow).where(
        WorkspaceMemberRow.tenant_id == auth.tenant_id,
        WorkspaceMemberRow.workspace_id == workspace_id,
        WorkspaceMemberRow.user_id == user_id,
    ))
    user = await session.get(UserRow, user_id)
    if member is None or user is None or user.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workspace member not found")
    previous_role = member.role
    member.role = body.role
    await log_activity(
        auth,
        "workspace.member_role_changed",
        "workspace",
        workspace_id,
        {"user_id": user_id, "old_role": previous_role, "new_role": body.role},
        session,
    )
    await session.commit()
    return {
        "user_id": user.id,
        "email": user.email,
        "name": user.username or user.email.split("@", maxsplit=1)[0],
        "role": member.role,
        "status": "active",
        "is_active": user.status == "active",
        "joined_at": member.joined_at,
    }


@router.delete(
    "/workspaces/{workspace_id}/members/{user_id}",
    status_code=204,
)
async def remove_workspace_member(
    workspace_id: str,
    user_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from sqlalchemy import select

    from cyrenza.models import WorkspaceMemberRow, WorkspaceRow

    await require_workspace_member(workspace_id, auth, session, min_role="admin")
    workspace = await session.get(WorkspaceRow, workspace_id)
    if workspace is None or workspace.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workspace not found")
    if workspace.is_personal:
        raise HTTPException(409, "A personal workspace cannot have members")
    if workspace.owner_id == user_id:
        raise HTTPException(409, "Transfer workspace ownership before removing the owner")
    member = await session.scalar(select(WorkspaceMemberRow).where(
        WorkspaceMemberRow.tenant_id == auth.tenant_id,
        WorkspaceMemberRow.workspace_id == workspace_id,
        WorkspaceMemberRow.user_id == user_id,
    ))
    if member is None:
        raise HTTPException(404, "Workspace member not found")
    await session.delete(member)
    await log_activity(
        auth,
        "workspace.member_removed",
        "workspace",
        workspace_id,
        {"user_id": user_id},
        session,
    )
    await session.commit()


@router.post(
    "/workspaces/{workspace_id}/transfer-ownership",
    response_model=WorkspaceResponse,
)
async def transfer_workspace_ownership(
    workspace_id: str,
    body: WorkspaceOwnershipTransfer,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from sqlalchemy import select

    from cyrenza.models import UserRow, WorkspaceMemberRow, WorkspaceRow

    if auth.role not in {"admin", "owner", "super_admin"}:
        await require_workspace_member(
            workspace_id, auth, session, min_role="admin",
        )

    workspace = await session.get(WorkspaceRow, workspace_id)
    if workspace is None or workspace.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Workspace not found")
    if workspace.is_personal:
        raise HTTPException(409, "Personal workspace ownership follows its user")
    if workspace.owner_id != auth.user_id and auth.role not in {"admin", "owner", "super_admin"}:
        raise HTTPException(403, "Workspace owner or firm administrator access required")
    target = await session.get(UserRow, body.user_id)
    if target is None or target.tenant_id != auth.tenant_id or target.status != "active":
        raise HTTPException(404, "Active firm member not found")
    if target.id == workspace.owner_id:
        return await _get_workspace_response(workspace.id, auth, session)
    previous_owner_id = workspace.owner_id
    target_membership = await session.scalar(select(WorkspaceMemberRow).where(
        WorkspaceMemberRow.tenant_id == auth.tenant_id,
        WorkspaceMemberRow.workspace_id == workspace.id,
        WorkspaceMemberRow.user_id == target.id,
    ))
    if target_membership is None:
        target_membership = WorkspaceMemberRow(
            tenant_id=auth.tenant_id,
            workspace_id=workspace.id,
            user_id=target.id,
            role="admin",
        )
        session.add(target_membership)
    else:
        target_membership.role = "admin"
    previous_membership = await session.scalar(select(WorkspaceMemberRow).where(
        WorkspaceMemberRow.tenant_id == auth.tenant_id,
        WorkspaceMemberRow.workspace_id == workspace.id,
        WorkspaceMemberRow.user_id == previous_owner_id,
    ))
    if previous_membership is not None:
        previous_membership.role = "admin"
    workspace.owner_id = target.id
    await log_activity(
        auth,
        "workspace.ownership_transferred",
        "workspace",
        workspace.id,
        {"previous_owner_id": previous_owner_id, "owner_id": target.id},
        session,
    )
    await session.commit()
    return await _get_workspace_response(workspace.id, auth, session)
