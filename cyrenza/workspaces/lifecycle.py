"""Authoritative workspace lifecycle operations.

Every Cyrenza user belongs to one firm and owns exactly one personal workspace
inside that firm. Shared workspaces are separate collaboration boundaries and
require deliberate membership; onboarding must never grant a new user access
to every shared workspace automatically.
"""

from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.models import UserRow, WorkspaceMemberRow, WorkspaceRow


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


async def apply_invitation_workspace_assignments(
    session: AsyncSession,
    *,
    invitation,
    user: UserRow,
) -> tuple[list[str], list[str]]:
    """Apply only the shared-workspace access carried by an invitation.

    Firm membership and workspace membership are deliberately different. A
    newly invited person always receives their own personal workspace; this
    operation adds only the active shared workspaces explicitly named by the
    inviter. Assignments that became unavailable after the invitation was
    issued are returned as skipped rather than granting broader access or
    preventing the person from joining the firm.
    """

    assignments = invitation.workspace_assignments or []
    applied: list[str] = []
    skipped: list[str] = []
    for assignment in assignments:
        if not isinstance(assignment, dict):
            continue
        workspace_id = str(assignment.get("workspace_id") or "").strip()
        role = str(assignment.get("role") or "viewer").strip().lower()
        if not workspace_id or role not in {"admin", "editor", "viewer"}:
            if workspace_id:
                skipped.append(workspace_id)
            continue
        workspace = await session.get(WorkspaceRow, workspace_id)
        if (
            workspace is None
            or workspace.tenant_id != user.tenant_id
            or workspace.is_personal
            or not workspace.is_active
        ):
            skipped.append(workspace_id)
            continue
        existing = (await session.execute(select(WorkspaceMemberRow).where(
            WorkspaceMemberRow.tenant_id == user.tenant_id,
            WorkspaceMemberRow.workspace_id == workspace.id,
            WorkspaceMemberRow.user_id == user.id,
        ))).scalar_one_or_none()
        if existing is None:
            session.add(WorkspaceMemberRow(
                tenant_id=user.tenant_id,
                workspace_id=workspace.id,
                user_id=user.id,
                role=role,
            ))
        else:
            existing.role = role
        applied.append(workspace.id)
    if applied:
        await session.flush()
    return applied, skipped


__all__ = [
    "apply_invitation_workspace_assignments",
    "archive_personal_workspace",
    "ensure_personal_workspace",
    "reassign_owned_shared_workspaces",
]
