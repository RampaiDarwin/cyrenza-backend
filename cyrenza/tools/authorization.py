"""Authoritative workspace authorization for Assistant tool execution.

The HTTP routers and Home must enforce the same ownership model.  Tools do not
receive permission merely because a model selected their name: every production
invocation resolves the human actor's tenant/workspace authority before the
tool runs.  Deal-specific assignment checks (for example an approval checkpoint
assigned to one investment-committee member) remain in the owning CRE service.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy import select

from cyrenza.models import DealRow, UserRole, WorkspaceMemberRow, WorkspaceRow

if TYPE_CHECKING:
    from cyrenza.tools.base import ToolContext


ROLE_RANK: dict[str, int] = {
    "viewer": 1,
    "editor": 2,
    "admin": 3,
    "owner": 4,
}


ROLE_CAPABILITIES: dict[str, frozenset[str]] = {
    "viewer": frozenset({"read"}),
    "editor": frozenset({
        "read",
        "edit",
        "manage_evidence",
        "review",
        "run_analysis",
        "prepare_decision",
        "record_outcome",
        "produce_deliverable",
        "record_property_performance",
    }),
    "admin": frozenset({
        "read",
        "edit",
        "manage_evidence",
        "review",
        "run_analysis",
        "prepare_decision",
        "record_outcome",
        "produce_deliverable",
        "finalize_decision",
        "accept_deliverable",
        "manage_firm_policy",
        "manage_firm_templates",
        "approve_property_performance",
    }),
    "owner": frozenset({
        "read",
        "edit",
        "manage_evidence",
        "review",
        "run_analysis",
        "prepare_decision",
        "record_outcome",
        "produce_deliverable",
        "finalize_decision",
        "accept_deliverable",
        "manage_firm_policy",
        "manage_firm_templates",
        "approve_property_performance",
    }),
}


@dataclass(frozen=True)
class ToolAuthorizationRequirement:
    """Minimum general authority for one tool action."""

    minimum_workspace_role: str = "viewer"
    capability: str = "read"


@dataclass(frozen=True)
class ToolAuthority:
    tenant_role: str
    workspace_role: str
    capabilities: frozenset[str]


async def resolve_tool_authority(ctx: ToolContext) -> ToolAuthority:
    """Resolve and cache the actor's effective authority for this invocation."""

    tenant_role = str(ctx.tenant_role or "user").lower()
    cached_role = str(ctx.workspace_role or "").lower()
    if cached_role in ROLE_RANK:
        role = cached_role
    else:
        role = await resolve_actor_workspace_role(
            ctx.db,
            tenant_id=ctx.tenant_id,
            workspace_id=ctx.workspace_id,
            user_id=ctx.user_id,
            tenant_role=tenant_role,
        )

    capabilities = ROLE_CAPABILITIES[role]
    ctx.workspace_role = role
    ctx.capabilities = capabilities
    return ToolAuthority(
        tenant_role=tenant_role,
        workspace_role=role,
        capabilities=capabilities,
    )


async def resolve_actor_workspace_role(
    session,
    *,
    tenant_id: str,
    workspace_id: str,
    user_id: str,
    tenant_role: str = "user",
) -> str:
    """Resolve one human's effective role without an HTTP dependency."""

    if str(tenant_role or "user").lower() in {
        UserRole.ADMIN.value,
        UserRole.SUPER_ADMIN.value,
    }:
        return "owner"
    workspace = await session.get(WorkspaceRow, workspace_id)
    if workspace is None or workspace.tenant_id != tenant_id:
        raise PermissionError("Workspace not found or access denied.")
    if workspace.owner_id == user_id:
        return "owner"
    member = await session.scalar(
        select(WorkspaceMemberRow).where(
            WorkspaceMemberRow.tenant_id == tenant_id,
            WorkspaceMemberRow.workspace_id == workspace_id,
            WorkspaceMemberRow.user_id == user_id,
        )
    )
    if member is None:
        raise PermissionError("Not a member of this workspace.")
    role = str(member.role or "viewer").lower()
    return role if role in ROLE_RANK else "viewer"


async def require_tool_authority(
    ctx: ToolContext,
    requirement: ToolAuthorizationRequirement,
) -> ToolAuthority:
    """Fail closed when the current human lacks the required authority."""

    minimum_role = str(requirement.minimum_workspace_role or "viewer").lower()
    if minimum_role not in ROLE_RANK:
        raise PermissionError(f"Unknown workspace-role requirement: {minimum_role}")
    authority = await resolve_tool_authority(ctx)
    if ctx.deal_id:
        deal = await ctx.db.get(DealRow, ctx.deal_id)
        if (
            deal is None
            or deal.tenant_id != ctx.tenant_id
            or deal.workspace_id != ctx.workspace_id
        ):
            raise PermissionError("Active Deal not found or access denied.")
        from cyrenza.security.walls import excluded_entity_ids_for_user

        excluded = await excluded_entity_ids_for_user(
            user_id=ctx.user_id,
            tenant_id=ctx.tenant_id,
            entity_type="deal",
            db=ctx.db,
        )
        if deal.id in excluded:
            raise PermissionError("Active Deal not found or access denied.")
    if ROLE_RANK[authority.workspace_role] < ROLE_RANK[minimum_role]:
        raise PermissionError(
            "Insufficient workspace authority: "
            f"have {authority.workspace_role}, need {minimum_role}."
        )
    capability = str(requirement.capability or "read")
    if capability not in authority.capabilities:
        raise PermissionError(
            f"The current user cannot perform Assistant action '{capability}'."
        )
    return authority


__all__ = [
    "ROLE_CAPABILITIES",
    "ROLE_RANK",
    "ToolAuthority",
    "ToolAuthorizationRequirement",
    "require_tool_authority",
    "resolve_actor_workspace_role",
    "resolve_tool_authority",
]
