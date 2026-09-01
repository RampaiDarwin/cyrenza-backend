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
) -> DealRow:
    """Load one Deal and enforce tenant, workspace, and ethical-wall access.

    Walled Deals deliberately return 404, matching cross-tenant and missing
    records so the authorization boundary does not disclose their existence.
    Wall-registry failures propagate and therefore fail closed.
    """
    deal = await session.get(DealRow, deal_id)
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
    await require_workspace_member(
        deal.workspace_id,
        auth,
        session,
        min_role=min_role,
    )
    return deal
