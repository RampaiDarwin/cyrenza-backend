"""Authoritative workspace authorization for Assistant tool execution.

The HTTP routers and Assistant must enforce the same ownership model. Tools do not
receive permission merely because a model selected their name: every production
invocation resolves the human actor's tenant/workspace authority before the
tool runs.  Deal-specific assignment checks (for example an approval checkpoint
assigned to one investment-committee member) remain in the owning CRE service.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy import select

from cyrenza.models import DealRow, UserRole, UserRow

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
    allow_shared_read: bool = False


@dataclass(frozen=True)
class ToolAuthority:
    tenant_role: str
    workspace_role: str
    capabilities: frozenset[str]


async def resolve_tool_authority(ctx: ToolContext) -> ToolAuthority:
    """Resolve and cache the actor's effective authority for this invocation."""

    tenant_role = str(ctx.tenant_role or "user").lower()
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

    from fastapi import HTTPException

    from cyrenza.app_utils import require_workspace_member
    from cyrenza.auth.middleware import AuthContext

    actor = await session.scalar(select(UserRow).where(
        UserRow.id == user_id, UserRow.tenant_id == tenant_id,
    ).execution_options(populate_existing=True))
    if actor is None or actor.status != "active" or actor.deletion_started_at is not None:
        raise PermissionError("Account is not available for Assistant work.")
    elevated = {UserRole.OWNER.value, UserRole.ADMIN.value, UserRole.SUPER_ADMIN.value}
    effective_role = actor.role if actor.role in elevated and tenant_role in elevated else "user"
    try:
        member = await require_workspace_member(workspace_id,
            AuthContext(tenant_id=tenant_id, user_id=user_id, role=effective_role), session,
            min_role="viewer")
    except HTTPException as exc:
        if exc.status_code not in {403, 404, 409}:
            raise
        raise PermissionError("Workspace not found or access denied.") from exc
    return str(member.role) if member is not None else "owner"


async def require_tool_authority(
    ctx: ToolContext,
    requirement: ToolAuthorizationRequirement,
) -> ToolAuthority:
    """Fail closed when the current human lacks the required authority."""

    minimum_role = str(requirement.minimum_workspace_role or "viewer").lower()
    if minimum_role not in ROLE_RANK:
        raise PermissionError(f"Unknown workspace-role requirement: {minimum_role}")
    if minimum_role != "viewer" or requirement.capability != "read":
        from cyrenza.security.purge_lock import require_account_write_access

        await require_account_write_access(ctx.db, ctx.user_id, tenant_id=ctx.tenant_id)
    authority = await resolve_tool_authority(ctx)
    if ctx.deal_id:
        deal = await ctx.db.get(DealRow, ctx.deal_id)
        if (
            deal is None
            or deal.tenant_id != ctx.tenant_id
        ):
            raise PermissionError("Active Deal not found or access denied.")
        from fastapi import HTTPException

        from cyrenza.auth.middleware import AuthContext
        from cyrenza.security.deal_access import require_deal_access

        try:
            await require_deal_access(deal_id=deal.id, auth=AuthContext(tenant_id=ctx.tenant_id, user_id=ctx.user_id,
                                                                       role=authority.tenant_role), session=ctx.db,
                                      min_role=minimum_role if requirement.capability == "read" else "editor",
                                      allow_shared_read=requirement.allow_shared_read)
        except HTTPException as exc:
            raise PermissionError("This Deal does not permit the requested action.") from exc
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
