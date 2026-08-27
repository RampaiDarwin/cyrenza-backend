"""Firm discovery and invitation presentation for Auth0 onboarding."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_work_email(value: str) -> str:
    email = value.strip().lower()
    return email if len(email) <= 255 and _EMAIL_RE.fullmatch(email) else ""


def _firm_identity(tenant: Any) -> dict[str, Any]:
    branding = (tenant.settings or {}).get("branding") or {}
    return {
        "organization_id": tenant.auth0_org_id,
        "firm_name": tenant.name,
        "firm_slug": tenant.slug,
        "logo_url": branding.get("logo_url"),
    }


async def _has_cross_tenant_identity_access(session: AsyncSession) -> bool:
    bind = session.get_bind()
    if bind.dialect.name != "postgresql":
        return True
    role = (await session.execute(text("SELECT current_user"))).scalar_one()
    return role == "cyrenza_identity"


async def _bind_tenant(session: AsyncSession, tenant_id: str) -> None:
    from cyrenza.db import set_current_tenant

    set_current_tenant(tenant_id)
    if session.get_bind().dialect.name == "postgresql":
        await session.execute(
            text("SELECT set_config('app.current_tenant_id', :tenant_id, true)"),
            {"tenant_id": tenant_id},
        )


async def get_firm_invitation(
    session: AsyncSession,
    token: str,
) -> dict[str, Any] | None:
    """Resolve a capability-bearing invitation link to its onboarding summary."""
    from cyrenza.models import InvitationRow, TenantRow, UserRow, WorkspaceRow

    clean_token = token.strip()
    if not clean_token or len(clean_token) > 100:
        return None

    tenants = (await session.execute(
        select(TenantRow).where(TenantRow.auth0_org_id.is_not(None))
    )).scalars().all()
    tenants_by_id = {tenant.id: tenant for tenant in tenants}

    invitation = None
    if await _has_cross_tenant_identity_access(session):
        invitation = (await session.execute(
            select(InvitationRow).where(InvitationRow.token == clean_token)
        )).scalar_one_or_none()
    else:
        for tenant in tenants:
            await _bind_tenant(session, tenant.id)
            invitation = (await session.execute(
                select(InvitationRow).where(
                    InvitationRow.tenant_id == tenant.id,
                    InvitationRow.token == clean_token,
                )
            )).scalar_one_or_none()
            if invitation is not None:
                break

    if invitation is None:
        return None
    invited_tenant = tenants_by_id.get(invitation.tenant_id)
    if invited_tenant is None or not invited_tenant.is_active:
        return None
    await _bind_tenant(session, invited_tenant.id)
    status = invitation.status
    invitation_expiry = invitation.expires_at
    if invitation_expiry.tzinfo is None:
        invitation_expiry = invitation_expiry.replace(tzinfo=UTC)
    if status == "pending" and invitation_expiry < datetime.now(UTC):
        status = "expired"

    inviter = await session.get(UserRow, invitation.invited_by)
    inviter_profile = (inviter.profile or {}) if inviter else {}
    inviter_name = (
        inviter_profile.get("display_name")
        or " ".join(filter(None, (
            inviter_profile.get("first_name"),
            inviter_profile.get("last_name"),
        )))
        or (inviter.email if inviter else "")
    )
    workspace_assignments: list[dict[str, str]] = []
    for assignment in invitation.workspace_assignments or []:
        if not isinstance(assignment, dict):
            continue
        workspace_id = str(assignment.get("workspace_id") or "").strip()
        role = str(assignment.get("role") or "viewer").strip().lower()
        if not workspace_id:
            continue
        workspace = await session.get(WorkspaceRow, workspace_id)
        available = (
            workspace is not None
            and workspace.tenant_id == invitation.tenant_id
            and not workspace.is_personal
            and workspace.is_active
        )
        workspace_name = (
            workspace.name
            if workspace is not None and available
            else "Unavailable workspace"
        )
        workspace_assignments.append({
            "workspace_id": workspace_id,
            "workspace_name": workspace_name,
            "role": role,
            "status": "available" if available else "unavailable",
        })
    return {
        **_firm_identity(invited_tenant),
        "invited_email": invitation.email,
        "inviter_name": inviter_name,
        "role": invitation.role,
        "workspace_assignments": workspace_assignments,
        "status": status,
        "expires_at": invitation.expires_at,
    }


__all__ = [
    "get_firm_invitation",
    "normalize_work_email",
]
