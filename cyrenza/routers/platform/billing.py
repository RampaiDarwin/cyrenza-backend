"""``/v1/platform/billing/overview`` — month-to-date revenue + usage rollup."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select, text

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.models import TenantRow, UsageEventRow
from cyrenza.routers.platform._common import require_platform_admin

router = APIRouter(tags=["platform"])


class TopCustomerUsage(BaseModel):
    tenant_id: str
    name: str
    plan: str
    runs: int
    tokens: int


class RevenueOverviewResponse(BaseModel):
    total_customers: int
    paying_customers: int
    tier_breakdown: dict[str, int]
    total_runs_this_month: int
    total_tokens_this_month: int
    top_customers_by_usage: list[TopCustomerUsage]
    generated_at: str


@router.get(
    "/platform/billing/overview", response_model=RevenueOverviewResponse,
)
async def billing_overview(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> RevenueOverviewResponse:
    require_platform_admin(auth)
    await session.execute(text("SET LOCAL app.is_admin = 'true'"))

    now = datetime.now(UTC)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    total_customers = (await session.execute(
        select(func.count(TenantRow.id))
    )).scalar_one()
    paying_customers = (await session.execute(
        select(func.count(TenantRow.id)).where(
            TenantRow.is_active.is_(True),
            TenantRow.plan != "starter",
        )
    )).scalar_one()

    tier_rows = (await session.execute(
        select(TenantRow.plan, func.count(TenantRow.id))
        .where(TenantRow.is_active.is_(True))
        .group_by(TenantRow.plan)
    )).all()
    tier_breakdown = {row[0] or "unknown": int(row[1]) for row in tier_rows}

    usage_row = (await session.execute(
        select(
            func.coalesce(func.count(UsageEventRow.id), 0),
            func.coalesce(func.sum(UsageEventRow.total_tokens), 0),
        ).where(UsageEventRow.created_at >= month_start)
    )).one()
    runs, tokens = int(usage_row[0] or 0), int(usage_row[1] or 0)

    top_rows = (await session.execute(
        select(
            UsageEventRow.tenant_id,
            func.count(UsageEventRow.id),
            func.coalesce(func.sum(UsageEventRow.total_tokens), 0),
        )
        .where(UsageEventRow.created_at >= month_start)
        .group_by(UsageEventRow.tenant_id)
        .order_by(func.sum(UsageEventRow.total_tokens).desc())
        .limit(10)
    )).all()

    tenant_lookup = {}
    if top_rows:
        tids = [r[0] for r in top_rows]
        ts = (await session.execute(
            select(TenantRow).where(TenantRow.id.in_(tids))
        )).scalars().all()
        tenant_lookup = {t.id: t for t in ts}

    top_customers = []
    for tid, run_count, token_sum in top_rows:
        t = tenant_lookup.get(tid)
        top_customers.append(TopCustomerUsage(
            tenant_id=tid,
            name=(t.name if t else tid),
            plan=(t.plan if t else "unknown"),
            runs=int(run_count or 0),
            tokens=int(token_sum or 0),
        ))

    return RevenueOverviewResponse(
        total_customers=int(total_customers),
        paying_customers=int(paying_customers),
        tier_breakdown=tier_breakdown,
        total_runs_this_month=runs,
        total_tokens_this_month=tokens,
        top_customers_by_usage=top_customers,
        generated_at=now.isoformat(),
    )


__all__ = ["router"]
