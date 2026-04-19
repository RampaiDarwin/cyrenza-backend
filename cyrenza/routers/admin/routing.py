"""Admin endpoints for the routing tuner (PR7).

Endpoints:
  * ``GET    /v1/admin/routing/proposals``                        — list pending proposals for the caller's tenant
  * ``GET    /v1/admin/routing/thresholds``                       — current per-tenant override (or NULL columns)
  * ``POST   /v1/admin/routing/proposals/{id}/approve``           — apply proposal
  * ``POST   /v1/admin/routing/proposals/{id}/reject``            — reject proposal

All endpoints are tenant-scoped: an admin can only view/act on
proposals + thresholds for their own tenant.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.learning import routing_tuner
from cyrenza.models import (
    RoutingThresholdProposalRow,
    TenantRoutingThresholdRow,
)
from cyrenza.routers.admin._common import require_admin_role

router = APIRouter(prefix="/admin/routing", tags=["admin"])


@router.get("/thresholds")
async def get_routing_thresholds(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Return the per-tenant override row (if any). NULL columns
    fall through to the global ``settings.routing_*_threshold``
    values; the response surfaces both so the admin sees what's
    actually in effect."""
    require_admin_role(auth)
    from cyrenza.config import get_settings
    settings = get_settings()
    row = await session.get(TenantRoutingThresholdRow, auth.tenant_id)
    return {
        "tenant_id": auth.tenant_id,
        "overrides": {
            "high_threshold": row.high_threshold if row else None,
            "medium_threshold": row.medium_threshold if row else None,
            "noisy_threshold": row.noisy_threshold if row else None,
            "relative_margin": row.relative_margin if row else None,
        },
        "effective": {
            "high_threshold": (
                row.high_threshold if row and row.high_threshold is not None
                else settings.routing_high_threshold
            ),
            "medium_threshold": (
                row.medium_threshold if row and row.medium_threshold is not None
                else settings.routing_medium_threshold
            ),
            "noisy_threshold": (
                row.noisy_threshold if row and row.noisy_threshold is not None
                else settings.routing_noisy_threshold
            ),
            "relative_margin": (
                row.relative_margin if row and row.relative_margin is not None
                else settings.routing_relative_margin
            ),
        },
        "updated_at": row.updated_at.isoformat() if row and row.updated_at else None,
        "updated_by_user_id": row.updated_by_user_id if row else None,
    }


@router.get("/proposals")
async def list_routing_proposals(
    status: str | None = Query("pending"),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List proposals for the caller's tenant. Defaults to
    ``status='pending'``."""
    require_admin_role(auth)
    stmt = select(RoutingThresholdProposalRow).where(
        RoutingThresholdProposalRow.tenant_id == auth.tenant_id
    )
    if status:
        stmt = stmt.where(RoutingThresholdProposalRow.status == status)
    rows = list((await session.execute(stmt.order_by(
        RoutingThresholdProposalRow.created_at.desc(),
    ))).scalars().all())
    return {
        "proposals": [_serialise(r) for r in rows],
    }


@router.post("/proposals/{proposal_id}/approve")
async def approve_routing_proposal(
    proposal_id: str,
    payload: dict[str, Any] | None = None,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Apply a pending proposal to the tenant's threshold row.
    Rejects if the proposal belongs to a different tenant."""
    require_admin_role(auth)
    proposal = await _load_owned(session, proposal_id, auth.tenant_id)
    reason = ((payload or {}).get("reason") or "").strip() or "approved"
    proposal = await routing_tuner.apply_proposal(
        proposal_id=proposal.id, admin_user_id=auth.user_id,
        decision_reason=reason, db=session,
    )
    routing_tuner.clear_threshold_cache()
    return _serialise(proposal)


@router.post("/proposals/{proposal_id}/reject")
async def reject_routing_proposal(
    proposal_id: str,
    payload: dict[str, Any] | None = None,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_admin_role(auth)
    proposal = await _load_owned(session, proposal_id, auth.tenant_id)
    reason = ((payload or {}).get("reason") or "").strip() or "rejected"
    proposal = await routing_tuner.reject_proposal(
        proposal_id=proposal.id, admin_user_id=auth.user_id,
        decision_reason=reason, db=session,
    )
    return _serialise(proposal)


async def _load_owned(
    session, proposal_id: str, tenant_id: str,
) -> RoutingThresholdProposalRow:
    proposal = await session.get(RoutingThresholdProposalRow, proposal_id)
    if proposal is None or proposal.tenant_id != tenant_id:
        raise HTTPException(404, f"Proposal '{proposal_id}' not found")
    return proposal


def _serialise(p: RoutingThresholdProposalRow) -> dict[str, Any]:
    return {
        "id": p.id,
        "tenant_id": p.tenant_id,
        "proposed_deltas": dict(p.proposed_deltas or {}),
        "evidence": dict(p.evidence or {}),
        "status": p.status,
        "created_at": p.created_at.isoformat() if p.created_at else None,
        "decided_by": p.decided_by,
        "decided_at": p.decided_at.isoformat() if p.decided_at else None,
        "decision_reason": p.decision_reason,
    }
