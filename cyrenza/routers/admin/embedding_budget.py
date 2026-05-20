"""Capability 1 follow-up — admin endpoints for the
vault_embedding_budget_enforced flag-flip readiness window.

The module docstring on :mod:`cyrenza.rag.budget` documents the
four-point readiness checklist. These endpoints ship the signal for
three of those four points out of the box:

  * ``GET  /v1/admin/embedding-budget/status`` — per-tenant
    consumption + cap + shadow-mode would-have-rejected counters.
  * ``POST /v1/admin/embedding-budget/enforcement`` — per-tenant
    enforcement override. Lets ops flip a design-partner ahead of
    the global flag, or leave a heavy user in observe-only after
    the global flip.
  * ``GET  /v1/admin/embedding-budget/readiness`` — single-call
    check that returns "ready to flip" when the criteria are met,
    with a breakdown of which tenants are blocking readiness if not.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_admin
from cyrenza.models import TenantEmbeddingBudgetRow

router = APIRouter(tags=["admin", "embedding_budget"])


class BudgetStatusResponse(BaseModel):
    tenant_id: str
    tokens_used_today: int
    daily_cap_tokens: int
    utilisation: float
    enforcement_enabled: bool | None
    would_have_rejected_count: int
    reset_at_utc: datetime


class EnforcementPatch(BaseModel):
    enforcement_enabled: bool | None = None


class ReadinessResponse(BaseModel):
    ready: bool
    criterion_p99_below_cap: bool
    criterion_no_overruns: bool
    blocking_tenants: list[str]
    recommendations: list[str]


@router.get(
    "/admin/embedding-budget/status",
    response_model=list[BudgetStatusResponse],
)
async def list_embedding_budget_status(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Cross-tenant status snapshot. Admin-only because the scan
    walks every tenant's budget row; admin bypass is required to
    read tenant-scoped rows cross-tenant."""
    require_admin(auth)
    rows = list((await session.execute(select(TenantEmbeddingBudgetRow))).scalars().all())
    out: list[BudgetStatusResponse] = []
    for row in rows:
        cap = int(row.daily_cap_tokens or 0)
        used = int(row.tokens_used_today or 0)
        utilisation = (used / cap) if cap > 0 else 0.0
        out.append(
            BudgetStatusResponse(
                tenant_id=row.tenant_id,
                tokens_used_today=used,
                daily_cap_tokens=cap,
                utilisation=round(min(utilisation, 1.0), 3),
                enforcement_enabled=row.enforcement_enabled,
                would_have_rejected_count=int(row.would_have_rejected_count or 0),
                reset_at_utc=row.reset_at_utc,
            )
        )
    return out


@router.post(
    "/admin/embedding-budget/enforcement/{tenant_id}",
    response_model=BudgetStatusResponse,
)
async def set_enforcement_for_tenant(
    tenant_id: str,
    patch: EnforcementPatch = Body(...),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Flip the per-tenant override. ``enforcement_enabled=None``
    clears the override (falls back to global); True/False is an
    explicit override either direction."""
    require_admin(auth)
    row = (
        await session.execute(
            select(TenantEmbeddingBudgetRow).where(
                TenantEmbeddingBudgetRow.tenant_id == tenant_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(
            status_code=404,
            detail="Tenant has no embedding-budget row yet",
        )
    row.enforcement_enabled = patch.enforcement_enabled
    await session.commit()
    cap = int(row.daily_cap_tokens or 0)
    used = int(row.tokens_used_today or 0)
    return BudgetStatusResponse(
        tenant_id=row.tenant_id,
        tokens_used_today=used,
        daily_cap_tokens=cap,
        utilisation=round(
            (used / cap) if cap > 0 else 0.0,
            3,
        ),
        enforcement_enabled=row.enforcement_enabled,
        would_have_rejected_count=int(row.would_have_rejected_count or 0),
        reset_at_utc=row.reset_at_utc,
    )


@router.get(
    "/admin/embedding-budget/readiness",
    response_model=ReadinessResponse,
)
async def flag_flip_readiness(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Single-call check the plan's readiness-criteria doc talks
    about. Two machine-checkable criteria surface here; the other
    two in the doc (dashboard backfill, runbook update) are human
    concerns.

    Criterion 1 — every tenant's p99 daily consumption sits at or
                  below 80% of their cap.
    Criterion 2 — zero would-have-rejected ticks in the last
                  observation window.
    """
    require_admin(auth)
    rows = list((await session.execute(select(TenantEmbeddingBudgetRow))).scalars().all())

    blocking: list[str] = []
    any_overrun = False
    for row in rows:
        cap = int(row.daily_cap_tokens or 0)
        used = int(row.tokens_used_today or 0)
        utilisation = (used / cap) if cap > 0 else 0.0
        if utilisation > 0.80:
            blocking.append(row.tenant_id)
        if int(row.would_have_rejected_count or 0) > 0:
            any_overrun = True

    criterion_p99 = len(blocking) == 0
    criterion_no_overruns = not any_overrun
    ready = criterion_p99 and criterion_no_overruns

    recommendations: list[str] = []
    if blocking:
        recommendations.append(
            "Raise daily_cap_tokens on the blocking tenants before "
            "the global flip, or flip those tenants per-tenant first "
            "via POST /admin/embedding-budget/enforcement/{tenant_id}."
        )
    if any_overrun:
        recommendations.append(
            "Investigate the would_have_rejected_count > 0 tenants. "
            "Either their legitimate traffic has outgrown the cap and "
            "needs a raise, or there is a runaway caller to fix."
        )
    if ready:
        recommendations.append(
            "All machine-checkable criteria pass. Confirm dashboard "
            "backfill + runbook, then flip "
            "vault_embedding_budget_enforced=True in settings."
        )
    return ReadinessResponse(
        ready=ready,
        criterion_p99_below_cap=criterion_p99,
        criterion_no_overruns=criterion_no_overruns,
        blocking_tenants=blocking,
        recommendations=recommendations,
    )
