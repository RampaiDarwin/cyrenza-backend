"""Phase I (B) — matter-share endpoints.

Two surfaces:

  * Authenticated (via the matters router):
      ``POST   /v1/matters/{id}/shares``       — create a share
      ``GET    /v1/matters/{id}/shares``       — list shares for a matter
      ``DELETE /v1/matters/{id}/shares/{sid}`` — revoke a share
  * Public (this router; UNAUTHENTICATED but token-gated):
      ``GET    /shared/matter/{token}``       — external viewer reads a
                                                  redacted matter

The public route is the only place a non-tenant-member can hit a
matter-shaped resource. The token gates the view; everything else
(RLS, audit, redaction) flows from there.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.matters.sharing import (
    create_share,
    render_external_matter_view,
    resolve_share_by_token,
    revoke_share,
)
from cyrenza.models import (
    MatterRow,
    MatterShareRow,
)


# Authenticated router — mounted at /v1.
authenticated_router = APIRouter(tags=["matter-shares"])

# Public, unauthenticated router — mounted at /shared.
public_router = APIRouter(tags=["matter-shares-public"])


# =============================================================================
# Authenticated — create / list / revoke
# =============================================================================


class CreateShareRequest(BaseModel):
    audience_label: str = Field(
        ...,
        min_length=1, max_length=40,
        description=(
            "client | opposing_counsel | regulator | partner_firm | other"
        ),
    )
    expires_in_days: int = Field(
        7, ge=1, le=365,
        description="Share auto-expires after this many days.",
    )
    invited_label: str | None = Field(
        None, max_length=200,
        description="Optional human-readable label of the recipient.",
    )
    permissions: dict[str, bool] | None = Field(
        None,
        description=(
            "Permissions JSONB. Defaults: workplan_summary + artifacts."
            " Opt INTO: open_items, blockers, decisions, deadlines, "
            "memories, recent_activity."
        ),
    )


@authenticated_router.post("/matters/{matter_id}/shares")
async def create_matter_share(
    matter_id: str = Path(...),
    body: CreateShareRequest = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Phase I (B) — create a time-bounded external share for a matter.

    Returns the raw token EXACTLY ONCE. The caller is responsible for
    delivering the token to the recipient (email, paper letter,
    secure channel — out of scope for the API). After this response
    the database stores only the hash; the raw token is unrecoverable.
    """
    matter = await _load_owned_matter_or_404(matter_id, auth, session)
    expires_at = datetime.now(timezone.utc) + timedelta(
        days=body.expires_in_days,
    )
    share = await create_share(
        matter=matter,
        audience_label=body.audience_label,
        expires_at=expires_at,
        created_by_user_id=auth.user_id,
        db=session,
        invited_label=body.invited_label,
        permissions=body.permissions,
    )
    await session.commit()
    return {
        "share_id": share.share_id,
        "raw_token": share.raw_token,
        "expires_at": share.expires_at.isoformat(),
        "audience_label": share.audience_label,
        "invited_label": share.invited_label,
        "permissions": share.permissions,
        "external_url_template": "/shared/matter/{token}",
        "info": (
            "Show the raw_token to the recipient out-of-band. The "
            "server never returns it again."
        ),
    }


@authenticated_router.get("/matters/{matter_id}/shares")
async def list_matter_shares(
    matter_id: str = Path(...),
    include_revoked: bool = Query(False),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """List active (and optionally revoked) shares for a matter."""
    matter = await _load_owned_matter_or_404(matter_id, auth, session)
    stmt = (
        select(MatterShareRow)
        .where(MatterShareRow.tenant_id == auth.tenant_id)
        .where(MatterShareRow.matter_id == matter.id)
        .order_by(MatterShareRow.created_at.desc())
    )
    if not include_revoked:
        stmt = stmt.where(MatterShareRow.revoked_at.is_(None))
    rows = (await session.execute(stmt)).scalars().all()
    return {
        "matter_id": matter.id,
        "count": len(rows),
        "shares": [
            {
                "share_id": r.id,
                "audience_label": r.audience_label,
                "invited_label": r.invited_label,
                "permissions": r.permissions or {},
                "created_at": r.created_at.isoformat(),
                "created_by_user_id": r.created_by_user_id,
                "expires_at": r.expires_at.isoformat(),
                "revoked_at": (
                    r.revoked_at.isoformat() if r.revoked_at else None
                ),
                "view_count": r.view_count,
                "last_viewed_at": (
                    r.last_viewed_at.isoformat()
                    if r.last_viewed_at else None
                ),
            }
            for r in rows
        ],
    }


@authenticated_router.delete("/matters/{matter_id}/shares/{share_id}")
async def revoke_matter_share(
    matter_id: str = Path(...),
    share_id: str = Path(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Revoke a share immediately. Idempotent."""
    matter = await _load_owned_matter_or_404(matter_id, auth, session)
    revoked = await revoke_share(
        share_id=share_id,
        tenant_id=auth.tenant_id,
        revoked_by_user_id=auth.user_id,
        db=session,
    )
    await session.commit()
    return {
        "share_id": share_id,
        "matter_id": matter.id,
        "revoked": revoked,
    }


# =============================================================================
# Public — token-gated external view
# =============================================================================


@public_router.get("/shared/matter/{token}")
async def external_matter_view(
    token: str = Path(..., min_length=16, max_length=200),
    session=Depends(get_session),
) -> dict[str, Any]:
    """Phase I (B) — public, token-gated external matter view.

    The token is the raw value returned by ``POST /matters/{id}/shares``.
    The view is redacted per the share's permissions; expired or
    revoked shares return 404.

    No authentication required (the token IS the auth). Audit-logged
    via the view-counter on :class:`MatterShareRow`.
    """
    share = await resolve_share_by_token(raw_token=token, db=session)
    if share is None:
        raise HTTPException(404, "Share not found, expired, or revoked")
    payload = await render_external_matter_view(share=share, db=session)
    await session.commit()
    return payload


# =============================================================================
# Helpers
# =============================================================================


async def _load_owned_matter_or_404(
    matter_id: str, auth: AuthContext, session,
) -> MatterRow:
    stmt = (
        select(MatterRow)
        .where(MatterRow.id == matter_id)
        .where(MatterRow.tenant_id == auth.tenant_id)
    )
    matter = (await session.execute(stmt)).scalar_one_or_none()
    if matter is None:
        raise HTTPException(404, "Matter not found")
    # Workspace-membership check — only members of the matter's
    # workspace can create / list / revoke shares for it.
    if matter.workspace_id:
        from cyrenza.app_utils import require_workspace_member
        await require_workspace_member(
            matter.workspace_id, auth, session, min_role="member",
        )
    return matter
