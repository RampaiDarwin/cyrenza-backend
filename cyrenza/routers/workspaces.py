"""Read the current account's private storage boundary.

Workspace creation, sharing, membership and lifecycle management are not
product capabilities. Identity provisioning owns the private boundary.
"""

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_workspace_member
from cyrenza.models import WorkspaceRow

router = APIRouter(tags=["workspaces"])


class WorkspaceResponse(BaseModel):
    workspace_id: str
    name: str
    slug: str
    description: str | None = None
    is_personal: bool
    owner_id: str
    is_archived: bool
    user_role: Literal["owner"]
    settings: dict[str, Any]
    created_at: datetime
    updated_at: datetime


def _private_response(row: WorkspaceRow) -> dict[str, Any]:
    return {
        "workspace_id": row.id, "name": row.name, "slug": row.slug,
        "description": row.description, "is_personal": True,
        "owner_id": row.owner_id, "is_archived": not row.is_active,
        "user_role": "owner", "settings": row.settings or {},
        "created_at": row.created_at, "updated_at": row.updated_at,
    }


@router.get("/workspaces", response_model=list[WorkspaceResponse])
async def list_workspaces(
    after: str | None = Query(None, max_length=36),
    limit: int = Query(100, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from sqlalchemy import select

    rows = (await session.scalars(select(WorkspaceRow).where(
        WorkspaceRow.tenant_id == auth.tenant_id,
        WorkspaceRow.owner_id == auth.user_id,
        WorkspaceRow.is_personal.is_(True),
        WorkspaceRow.is_active.is_(True),
        *([WorkspaceRow.id > after] if after else []),
    ).order_by(WorkspaceRow.id).limit(limit))).all()
    return [_private_response(row) for row in rows]


@router.get("/workspaces/{workspace_id}", response_model=WorkspaceResponse)
async def get_workspace(
    workspace_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    row = await session.get(WorkspaceRow, workspace_id)
    if row is None or row.tenant_id != auth.tenant_id or not row.is_personal or row.owner_id != auth.user_id:
        raise HTTPException(404, "Account space not found")
    await require_workspace_member(workspace_id, auth, session)
    return _private_response(row)
