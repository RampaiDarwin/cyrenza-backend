"""Typed database operations for firm identity lifecycle."""

from __future__ import annotations

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession


async def firm_identity_exists(
    session: AsyncSession,
    *,
    tenant_id: str,
    email: str,
) -> bool:
    from cyrenza.models import UserRow

    identity_id = (await session.execute(
        select(UserRow.id).where(
            UserRow.tenant_id == tenant_id,
            func.lower(UserRow.email) == email,
        )
    )).scalar_one_or_none()
    return identity_id is not None


async def tenant_slug_exists(session: AsyncSession, *, slug: str) -> bool:
    from cyrenza.models import TenantRow

    tenant_id = (await session.execute(
        select(TenantRow.id).where(TenantRow.slug == slug)
    )).scalar_one_or_none()
    return tenant_id is not None


async def transfer_firm_workspace_ownership(
    session: AsyncSession,
    *,
    tenant_id: str,
    previous_owner_id: str,
    new_owner_id: str,
) -> None:
    from cyrenza.models import WorkspaceMemberRow, WorkspaceRow

    workspaces = (await session.execute(
        select(WorkspaceRow).where(
            WorkspaceRow.tenant_id == tenant_id,
            WorkspaceRow.owner_id == previous_owner_id,
            WorkspaceRow.is_personal.is_(False),
        )
    )).scalars().all()
    for workspace in workspaces:
        workspace.owner_id = new_owner_id

    memberships = (await session.execute(
        select(WorkspaceMemberRow).where(
            WorkspaceMemberRow.tenant_id == tenant_id,
            WorkspaceMemberRow.user_id == new_owner_id,
            WorkspaceMemberRow.workspace_id.in_(
                select(WorkspaceRow.id).where(
                    WorkspaceRow.tenant_id == tenant_id,
                )
            ),
        )
    )).scalars().all()
    for membership in memberships:
        membership.role = "admin"


async def remove_firm_workspace_memberships(
    session: AsyncSession,
    *,
    tenant_id: str,
    user_id: str,
) -> None:
    from cyrenza.models import WorkspaceMemberRow, WorkspaceRow

    tenant_workspaces = select(WorkspaceRow.id).where(
        WorkspaceRow.tenant_id == tenant_id,
    )
    await session.execute(
        delete(WorkspaceMemberRow).where(
            WorkspaceMemberRow.tenant_id == tenant_id,
            WorkspaceMemberRow.user_id == user_id,
            WorkspaceMemberRow.workspace_id.in_(tenant_workspaces),
        )
    )


__all__ = [
    "firm_identity_exists",
    "remove_firm_workspace_memberships",
    "tenant_slug_exists",
    "transfer_firm_workspace_ownership",
]
