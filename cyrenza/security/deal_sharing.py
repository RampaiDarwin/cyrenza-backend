"""One explicit matter grant. Never a private workspace membership."""

from __future__ import annotations

import hashlib
import json

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from cyrenza.models import DealRow, DealShareRow, UserRow, WorkspaceRow


def active_deal_shares(*, tenant_id: str, user_id: str):
    """Current actor/granter status and ownership are part of every grant read."""
    recipient, granter = aliased(UserRow), aliased(UserRow)
    return (
        select(DealShareRow)
        .join(DealRow, DealRow.id == DealShareRow.deal_id)
        .join(WorkspaceRow, WorkspaceRow.id == DealRow.workspace_id)
        .join(recipient, recipient.id == DealShareRow.user_id)
        .join(granter, granter.id == DealShareRow.granted_by_user_id)
        .where(
            DealShareRow.tenant_id == tenant_id,
            DealRow.tenant_id == tenant_id,
            WorkspaceRow.tenant_id == tenant_id,
            WorkspaceRow.is_active.is_(True),
            WorkspaceRow.owner_id == DealShareRow.granted_by_user_id,
            recipient.tenant_id == tenant_id,
            recipient.id == user_id,
            recipient.status == "active",
            recipient.deletion_started_at.is_(None),
            granter.tenant_id == tenant_id,
            granter.status == "active",
            granter.deletion_started_at.is_(None),
            DealShareRow.is_active.is_(True),
        )
    )


async def current_deal_share(*, session, tenant_id: str, user_id: str, deal_id: str):
    return await session.scalar(
        active_deal_shares(tenant_id=tenant_id, user_id=user_id)
        .where(DealShareRow.deal_id == deal_id)
        .execution_options(populate_existing=True)
    )


async def deal_shares_with_recipients(
    *, session: AsyncSession, tenant_id: str, deal_id: str
) -> list[tuple[DealShareRow, UserRow]]:
    rows = await session.execute(
        select(DealShareRow, UserRow)
        .join(UserRow, UserRow.id == DealShareRow.user_id)
        .where(DealShareRow.tenant_id == tenant_id, UserRow.tenant_id == tenant_id, DealShareRow.deal_id == deal_id)
        .order_by(DealShareRow.id)
    )
    return [(share, user) for share, user in rows]


def file_share_basis(file) -> dict:
    return {
        "file_id": file.id,
        "version": file.version,
        "content_hash": file.content_hash,
        "acl_hash": hashlib.sha256(
            json.dumps(
                {"level": file.access_level, "users": file.allowed_users or [], "owner": file.owner_id}, sort_keys=True
            ).encode()
        ).hexdigest(),
    }


def file_share_confirmation(file) -> str:
    """Bind the owner's confirmation to the previewed source and access rules."""
    return hashlib.sha256(json.dumps(file_share_basis(file), sort_keys=True).encode()).hexdigest()


async def require_deal_share_manager(*, session, auth, deal_id: str):
    from cyrenza.security.deal_access import require_deal_access
    from cyrenza.security.purge_lock import require_account_write_access

    if getattr(auth, "principal_type", "human") != "human":
        raise HTTPException(403, "A professional must authorize sharing")
    await require_account_write_access(session, auth.user_id, tenant_id=auth.tenant_id)
    deal = await require_deal_access(deal_id=deal_id, auth=auth, session=session)
    workspace = await session.get(WorkspaceRow, deal.workspace_id)
    if workspace is None or workspace.owner_id != auth.user_id:
        raise HTTPException(403, "Only the Deal's account owner can change sharing")
    return deal
