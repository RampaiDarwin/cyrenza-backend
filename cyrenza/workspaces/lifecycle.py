"""Authoritative workspace lifecycle operations.

Every Cyrenza user belongs to one firm and owns exactly one personal workspace
inside that firm. Shared-space grants are retired; firm onboarding never
provides access to another person\'s private account. Historical non-personal
records remain subject to their retained authorization and retention checks.
"""

from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import UserRow, WorkspaceRow


def _personal_workspace_name(user: UserRow) -> str:
    profile = user.profile or {}
    first_name = str(profile.get("first_name") or "").strip()
    display_name = str(profile.get("display_name") or "").strip()
    person = first_name or display_name or (user.username or "").strip()
    return f"{person}'s Workspace" if person else "Personal Workspace"


async def _personal_workspace_slug(
    session: AsyncSession,
    *,
    tenant_id: str,
    user_id: str,
) -> str:
    base = f"personal-{re.sub(r'[^a-z0-9]', '', user_id.lower())[:12]}"
    base = base if base != "personal-" else "personal"
    candidate = base
    suffix = 1
    while (await session.execute(
        select(WorkspaceRow.id).where(
            WorkspaceRow.tenant_id == tenant_id,
            WorkspaceRow.slug == candidate,
        )
    )).scalar_one_or_none() is not None:
        suffix += 1
        candidate = f"{base}-{suffix}"
    return candidate


async def ensure_personal_workspace(
    session: AsyncSession,
    *,
    user: UserRow,
) -> tuple[WorkspaceRow, bool]:
    """Return the user's one personal workspace, creating it if required.

    The operation is idempotent within the surrounding identity transaction.
    Personal workspaces intentionally have no ``WorkspaceMemberRow`` records:
    their owner is the only permitted user and is authorized by ownership.
    """

    workspace = (await session.execute(
        select(WorkspaceRow).where(
            WorkspaceRow.tenant_id == user.tenant_id,
            WorkspaceRow.owner_id == user.id,
            WorkspaceRow.is_personal.is_(True),
        )
    )).scalar_one_or_none()
    if workspace is not None:
        if not workspace.is_active:
            workspace.is_active = True
        return workspace, False

    workspace = WorkspaceRow(
        tenant_id=user.tenant_id,
        name=_personal_workspace_name(user),
        slug=await _personal_workspace_slug(
            session,
            tenant_id=user.tenant_id,
            user_id=user.id,
        ),
        owner_id=user.id,
        is_personal=True,
        is_active=True,
        settings={"system_managed": True},
    )
    session.add(workspace)
    await session.flush()
    return workspace, True


async def archive_personal_workspace(
    session: AsyncSession,
    *,
    tenant_id: str,
    user_id: str,
) -> WorkspaceRow | None:
    """Archive, but never delete, the deprovisioned user's private work."""

    workspace = (await session.execute(select(WorkspaceRow).where(
        WorkspaceRow.tenant_id == tenant_id,
        WorkspaceRow.owner_id == user_id,
        WorkspaceRow.is_personal.is_(True),
    ))).scalar_one_or_none()
    if workspace is not None:
        workspace.is_active = False
    return workspace


async def reassign_owned_shared_workspaces(
    session: AsyncSession,
    *,
    tenant_id: str,
    previous_owner_id: str,
    new_owner_id: str,
) -> list[str]:
    """Keep shared workspaces operable when a firm member is removed."""

    workspaces = list((await session.scalars(select(WorkspaceRow).where(
        WorkspaceRow.tenant_id == tenant_id,
        WorkspaceRow.owner_id == previous_owner_id,
        WorkspaceRow.is_personal.is_(False),
    ))).all())
    for workspace in workspaces:
        workspace.owner_id = new_owner_id
    return [workspace.id for workspace in workspaces]


__all__ = [
    "archive_personal_workspace",
    "ensure_personal_workspace",
    "reassign_owned_shared_workspaces",
]
