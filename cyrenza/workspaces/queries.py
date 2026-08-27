"""Typed workspace read models and membership queries."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from cyrenza.auth.middleware import AuthContext
from cyrenza.models import (
    ArtifactRow,
    ConversationRow,
    UserRole,
    UserRow,
    VaultFileRow,
    WorkspaceMemberRow,
    WorkspaceRow,
)


def _workspace_projection(auth: AuthContext):
    membership = aliased(WorkspaceMemberRow)
    owner = aliased(UserRow)
    member_count = (
        select(func.count(WorkspaceMemberRow.id))
        .where(WorkspaceMemberRow.workspace_id == WorkspaceRow.id)
        .correlate(WorkspaceRow)
        .scalar_subquery()
    )
    owner_membership_count = (
        select(func.count(WorkspaceMemberRow.id))
        .where(
            WorkspaceMemberRow.workspace_id == WorkspaceRow.id,
            WorkspaceMemberRow.user_id == WorkspaceRow.owner_id,
        )
        .correlate(WorkspaceRow)
        .scalar_subquery()
    )
    document_count = (
        select(func.count(VaultFileRow.id))
        .where(
            VaultFileRow.workspace_id == WorkspaceRow.id,
            VaultFileRow.deleted_at.is_(None),
            VaultFileRow.is_latest.is_(True),
        )
        .correlate(WorkspaceRow)
        .scalar_subquery()
    )
    artifact_count = (
        select(func.count(ArtifactRow.id))
        .where(
            or_(
                ArtifactRow.workspace_id == WorkspaceRow.id,
                ArtifactRow.conversation_id.in_(
                    select(ConversationRow.id).where(
                        ConversationRow.workspace_id == WorkspaceRow.id,
                    )
                ),
            ),
            ArtifactRow.deleted_at.is_(None),
            ArtifactRow.is_latest.is_(True),
        )
        .correlate(WorkspaceRow)
        .scalar_subquery()
    )
    statement = (
        select(
            WorkspaceRow,
            membership.role.label("membership_role"),
            owner.email.label("owner_email"),
            member_count.label("member_count"),
            owner_membership_count.label("owner_membership_count"),
            document_count.label("document_count"),
            artifact_count.label("artifact_count"),
        )
        .join(owner, owner.id == WorkspaceRow.owner_id)
        .outerjoin(
            membership,
            and_(
                membership.tenant_id == auth.tenant_id,
                membership.workspace_id == WorkspaceRow.id,
                membership.user_id == auth.user_id,
            ),
        )
        .where(WorkspaceRow.tenant_id == auth.tenant_id)
    )
    if auth.role in (UserRole.ADMIN.value, UserRole.SUPER_ADMIN.value):
        # Firm administrators can administer every shared workspace, but a
        # personal workspace remains visible only to its owner.
        statement = statement.where(
            or_(
                WorkspaceRow.is_personal.is_(False),
                WorkspaceRow.owner_id == auth.user_id,
            )
        )
    else:
        statement = statement.where(
            or_(
                WorkspaceRow.owner_id == auth.user_id,
                membership.id.is_not(None),
            )
        )
    return statement


def _serialize_workspace(row: Any, auth: AuthContext) -> dict[str, Any]:
    (
        workspace,
        membership_role,
        owner_email,
        members,
        owner_memberships,
        documents,
        artifacts,
    ) = row
    if workspace.owner_id == auth.user_id:
        user_role = "owner"
    elif auth.role in (UserRole.ADMIN.value, UserRole.SUPER_ADMIN.value):
        user_role = "admin"
    elif membership_role in {"admin", "editor", "viewer"}:
        user_role = membership_role
    else:
        user_role = "viewer"
    return {
        "workspace_id": workspace.id,
        "name": workspace.name,
        "slug": workspace.slug,
        "description": workspace.description,
        "shared": not workspace.is_personal,
        "is_personal": workspace.is_personal,
        "owner_id": workspace.owner_id,
        "owner_email": owner_email,
        "member_count": int(members or 0) + (0 if owner_memberships else 1),
        "document_count": documents,
        "artifact_count": artifacts,
        "is_archived": not workspace.is_active,
        "user_role": user_role,
        "settings": workspace.settings or {},
        "created_at": workspace.created_at,
        "updated_at": workspace.updated_at,
    }


async def list_workspace_read_models(
    db: AsyncSession,
    auth: AuthContext,
    *,
    include_archived: bool = False,
) -> list[dict[str, Any]]:
    statement = _workspace_projection(auth)
    if not include_archived:
        statement = statement.where(WorkspaceRow.is_active.is_(True))
    statement = statement.order_by(
        WorkspaceRow.is_active.desc(),
        WorkspaceRow.created_at.desc(),
    )
    rows = (await db.execute(statement)).all()
    return [_serialize_workspace(row, auth) for row in rows]


async def get_workspace_read_model(
    db: AsyncSession,
    auth: AuthContext,
    workspace_id: str,
) -> dict[str, Any] | None:
    row = (
        await db.execute(
            _workspace_projection(auth).where(WorkspaceRow.id == workspace_id)
        )
    ).one_or_none()
    return _serialize_workspace(row, auth) if row is not None else None


async def available_workspace_slug(
    db: AsyncSession,
    tenant_id: str,
    name: str,
) -> str:
    base = re.sub(r"[^\w\s-]", "", name.lower())
    base = re.sub(r"[-\s]+", "-", base).strip("-")[:50] or "workspace"
    slug = base
    suffix = 1
    while (
        await db.execute(
            select(WorkspaceRow.id).where(
                WorkspaceRow.tenant_id == tenant_id,
                WorkspaceRow.slug == slug,
            )
        )
    ).scalar_one_or_none() is not None:
        suffix += 1
        ending = f"-{suffix}"
        slug = f"{base[:50 - len(ending)]}{ending}"
    return slug


async def list_workspace_member_read_models(
    db: AsyncSession,
    tenant_id: str,
    workspace: WorkspaceRow,
) -> list[dict[str, Any]]:
    statement = (
        select(WorkspaceMemberRow, UserRow)
        .join(UserRow, WorkspaceMemberRow.user_id == UserRow.id)
        .where(
            WorkspaceMemberRow.workspace_id == workspace.id,
            WorkspaceMemberRow.tenant_id == tenant_id,
        )
    )
    rows = (await db.execute(statement)).all()
    members = [
        {
            "user_id": member.user_id,
            "role": "owner" if member.user_id == workspace.owner_id else member.role,
            "email": user.email,
            "name": user.username or user.email.split("@", maxsplit=1)[0],
            "status": "active",
            "is_active": user.status == "active",
            "joined_at": member.joined_at,
        }
        for member, user in rows
    ]
    if not any(member["user_id"] == workspace.owner_id for member in members):
        owner = await db.get(UserRow, workspace.owner_id)
        if owner is not None:
            members.insert(
                0,
                {
                    "user_id": owner.id,
                    "role": "owner",
                    "email": owner.email,
                    "name": owner.username or owner.email.split("@", maxsplit=1)[0],
                    "status": "active",
                    "is_active": owner.status == "active",
                    "joined_at": workspace.created_at,
                },
            )
    return members


async def list_workspace_artifact_rows(
    db: AsyncSession,
    *,
    tenant_id: str,
    workspace_id: str,
    artifact_type: str | None = None,
    audience: str | None = None,
    format: str | None = None,
    created_after: datetime | None = None,
    created_before: datetime | None = None,
    limit: int,
    offset: int,
) -> tuple[list[ArtifactRow], int]:
    """Return the paginated, authoritative workspace artifact catalog."""
    conditions = [
        or_(
            ArtifactRow.workspace_id == workspace_id,
            ConversationRow.workspace_id == workspace_id,
        ),
        ArtifactRow.tenant_id == tenant_id,
        ArtifactRow.deleted_at.is_(None),
        ArtifactRow.is_latest.is_(True),
    ]
    if artifact_type is not None:
        conditions.append(ArtifactRow.artifact_type == artifact_type)
    if audience is not None:
        conditions.append(ArtifactRow.audience == audience)
    if format is not None:
        conditions.append(ArtifactRow.format == format)
    if created_after is not None:
        conditions.append(ArtifactRow.created_at >= created_after)
    if created_before is not None:
        conditions.append(ArtifactRow.created_at <= created_before)

    catalog = (
        select(ArtifactRow)
        .outerjoin(ConversationRow, ArtifactRow.conversation_id == ConversationRow.id)
        .where(*conditions)
        .order_by(ArtifactRow.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    count = (
        select(func.count(ArtifactRow.id))
        .outerjoin(ConversationRow, ArtifactRow.conversation_id == ConversationRow.id)
        .where(*conditions)
    )
    rows = (await db.execute(catalog)).scalars().all()
    total = int((await db.execute(count)).scalar_one())
    return list(rows), total


async def active_tenant_user_by_email(
    db: AsyncSession,
    tenant_id: str,
    email: str,
) -> UserRow | None:
    return (
        await db.execute(
            select(UserRow).where(
                UserRow.tenant_id == tenant_id,
                func.lower(UserRow.email) == email.lower(),
            )
        )
    ).scalar_one_or_none()


async def workspace_membership_exists(
    db: AsyncSession,
    tenant_id: str,
    workspace_id: str,
    user_id: str,
) -> bool:
    member_id = (
        await db.execute(
            select(WorkspaceMemberRow.id).where(
                WorkspaceMemberRow.tenant_id == tenant_id,
                WorkspaceMemberRow.workspace_id == workspace_id,
                WorkspaceMemberRow.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    return member_id is not None


__all__ = [
    "active_tenant_user_by_email",
    "available_workspace_slug",
    "get_workspace_read_model",
    "list_workspace_artifact_rows",
    "list_workspace_member_read_models",
    "list_workspace_read_models",
    "workspace_membership_exists",
]
