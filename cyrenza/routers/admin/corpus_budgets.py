"""Admin endpoints for corpus-budget approvals (Tier E5).

A corpus-scale ``vault_analyze_corpus`` run projects thousands of
dollars of LLM spend. The default per-tenant daily cap rejects it;
this endpoint is the admin's targeted "yes, this run may spend up
to $X" override.

Endpoints:

* ``POST /v1/admin/corpus-budgets`` — create a new active approval.
* ``GET /v1/admin/corpus-budgets`` — list active approvals for the
  caller's tenant.
* ``DELETE /v1/admin/corpus-budgets/{approval_id}`` — revoke
  (flips ``status='revoked'``, keeps the audit row).

Same auth gate as the other admin sub-routers: admin or owner role,
tenant-scoped (admins cannot cross-approve for other tenants).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.routers.admin._common import require_admin_role

router = APIRouter(prefix="/admin/corpus-budgets", tags=["admin"])


# Default approval lifetime. 7 days balances "enough time for ops to
# land the corpus run" against "not indefinitely sitting as a loaded
# gun in the tenant's quota table".
_DEFAULT_EXPIRES_HOURS = 24 * 7
# Hard cap — an admin can't approve more than $100K per run without
# a code change. Keeps a careless zero-too-many from blowing past
# monthly plan commits. Raise deliberately if dogfooded runs need more.
_MAX_BUDGET_USD = 100_000.0


@router.post("")
async def create_corpus_budget_approval(
    payload: dict,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Create a new active corpus-budget approval.

    Body:
        ``{"tenant_id": "...", "budget_usd": 500.0,
           "corpus_run_id": "..." | null, "expires_hours": 168}``

    * ``tenant_id`` must equal the caller's tenant — cross-tenant
      approvals require the operator role on a different endpoint.
    * ``budget_usd`` — required, 0 < x ≤ 100000.
    * ``corpus_run_id`` — optional. When set, the approval is tied to
      that specific run; when NULL, the next corpus run from this
      tenant consumes it.
    * ``expires_hours`` — optional, default 168 (7 days).
    """
    require_admin_role(auth)

    tenant_id = payload.get("tenant_id") or auth.tenant_id
    if tenant_id != auth.tenant_id:
        raise HTTPException(
            403, "Admins can only approve budgets for their own tenant",
        )

    raw_budget = payload.get("budget_usd")
    if raw_budget is None:
        raise HTTPException(400, "Missing required field: budget_usd")
    try:
        budget = float(raw_budget)
    except (TypeError, ValueError):
        raise HTTPException(400, "budget_usd must be a number")
    if budget <= 0 or budget > _MAX_BUDGET_USD:
        raise HTTPException(
            400,
            f"budget_usd must be between 0 and {_MAX_BUDGET_USD}",
        )

    expires_hours = payload.get("expires_hours")
    try:
        hours = int(expires_hours) if expires_hours is not None else _DEFAULT_EXPIRES_HOURS
    except (TypeError, ValueError):
        hours = _DEFAULT_EXPIRES_HOURS
    hours = max(1, min(hours, 24 * 30))  # clamp to [1h, 30d]
    expires_at = datetime.now(timezone.utc) + timedelta(hours=hours)

    from cyrenza.models import CorpusBudgetApprovalRow

    row = CorpusBudgetApprovalRow(
        tenant_id=tenant_id,
        corpus_run_id=payload.get("corpus_run_id"),
        budget_usd=budget,
        approved_by_user_id=auth.user_id,
        status="active",
        expires_at=expires_at,
    )
    session.add(row)
    await session.flush()
    await session.commit()

    return {
        "id": row.id,
        "tenant_id": row.tenant_id,
        "corpus_run_id": row.corpus_run_id,
        "budget_usd": row.budget_usd,
        "status": row.status,
        "expires_at": row.expires_at.isoformat(),
        "approved_by_user_id": row.approved_by_user_id,
    }


@router.get("")
async def list_corpus_budget_approvals(
    status: str | None = Query(None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List corpus-budget approvals for the caller's tenant.

    ``status`` filters to one of (active | consumed | expired |
    revoked); omit for all."""
    require_admin_role(auth)
    from cyrenza.models import CorpusBudgetApprovalRow

    stmt = select(CorpusBudgetApprovalRow).where(
        CorpusBudgetApprovalRow.tenant_id == auth.tenant_id,
    )
    if status:
        stmt = stmt.where(CorpusBudgetApprovalRow.status == status)
    stmt = stmt.order_by(CorpusBudgetApprovalRow.created_at.desc()).limit(100)
    rows = (await session.execute(stmt)).scalars().all()
    return [
        {
            "id": r.id,
            "tenant_id": r.tenant_id,
            "corpus_run_id": r.corpus_run_id,
            "budget_usd": r.budget_usd,
            "status": r.status,
            "expires_at": r.expires_at.isoformat() if r.expires_at else None,
            "consumed_at": r.consumed_at.isoformat() if r.consumed_at else None,
            "approved_by_user_id": r.approved_by_user_id,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.delete("/{approval_id}")
async def revoke_corpus_budget_approval(
    approval_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Revoke an approval that hasn't been consumed. Flips
    ``status='revoked'`` so the admission gate no longer picks it
    up. Does not hard-delete — audit trail stays."""
    require_admin_role(auth)
    from cyrenza.models import CorpusBudgetApprovalRow

    row = await session.get(CorpusBudgetApprovalRow, approval_id)
    if row is None or row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Approval not found")
    if row.status not in ("active",):
        return {"id": row.id, "status": row.status, "revoked": False}
    row.status = "revoked"
    await session.commit()
    return {"id": row.id, "status": "revoked", "revoked": True}


__all__ = [
    "create_corpus_budget_approval",
    "list_corpus_budget_approvals",
    "revoke_corpus_budget_approval",
    "router",
]
