"""Canonical user-facing authorization for Deal-scoped records.

Workspace membership alone is not sufficient for a Deal: an active ethical
wall can exclude an otherwise valid workspace member from the transaction.
Every user-facing Deal loader should pass through this module so that Deal
identity and all derived production share the same fail-closed boundary.
"""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from cyrenza.app_utils import require_workspace_member
from cyrenza.models import DealRow
from cyrenza.security.walls import excluded_entity_ids_for_user


async def require_deal_actor(*, deal, user_id, session):
    """Resolve the current human authority for service-level Deal production."""
    from cyrenza.auth.middleware import AuthContext
    from cyrenza.models import UserRow
    from cyrenza.security.purge_lock import require_account_write_access

    await require_account_write_access(session, user_id, tenant_id=deal.tenant_id)
    actor = await session.get(UserRow, user_id)
    auth = AuthContext(tenant_id=deal.tenant_id, user_id=user_id, role=actor.role)
    await require_deal_access(deal_id=deal.id, auth=auth, session=session,
        min_role="editor", expected_workspace_id=deal.workspace_id)
    return auth


async def excluded_deal_ids_for_user(
    *,
    auth: Any,
    session: Any,
) -> frozenset[str]:
    """Return Deal identifiers hidden from the authenticated user."""
    return await excluded_entity_ids_for_user(
        user_id=auth.user_id,
        tenant_id=auth.tenant_id,
        entity_type="deal",
        db=session,
    )


async def require_deal_access(
    *,
    deal_id: str,
    auth: Any,
    session: Any,
    min_role: str = "viewer",
    allow_archived: bool = True,
    expected_workspace_id: str | None = None,
    allow_shared_read: bool = False,
) -> DealRow:
    """Load one Deal and enforce tenant, workspace, and ethical-wall access.

    Walled Deals deliberately return 404, matching cross-tenant and missing
    records so the authorization boundary does not disclose their existence.
    Wall-registry failures propagate and therefore fail closed.
    """
    deal = await session.get(DealRow, deal_id, populate_existing=True)
    if (
        deal is None
        or deal.tenant_id != auth.tenant_id
        or (expected_workspace_id is not None and deal.workspace_id != expected_workspace_id)
        or (not allow_archived and deal.status == "archived")
    ):
        raise HTTPException(404, "Deal not found")

    excluded = await excluded_deal_ids_for_user(auth=auth, session=session)
    if deal.id in excluded:
        raise HTTPException(404, "Deal not found")
    try:
        await require_workspace_member(deal.workspace_id, auth, session, min_role=min_role)
    except HTTPException as exc:
        if exc.status_code not in {403, 404} or not allow_shared_read:
            raise
        from cyrenza.security.deal_sharing import current_deal_share

        share = await current_deal_share(session=session, tenant_id=auth.tenant_id, user_id=auth.user_id, deal_id=deal.id)
        if share is None:
            raise exc
        if min_role != "viewer":
            raise HTTPException(403, "This Deal is shared for reading, not changing or approving work") from exc
    return deal
