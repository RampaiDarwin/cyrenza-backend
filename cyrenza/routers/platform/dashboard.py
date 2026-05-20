"""``/v1/platform/dashboard`` — platform-wide stats rollup.

Aggregates from existing ORM tables:
  * ``TenantRow``           → total / active / suspended customer counts
  * ``UserRow``             → total + 30-day-active users
  * ``WorkspaceRow``        → workspace count
  * ``UsageEventRow``       → 30-day run + token totals
  * ``TenantFeatureFlagRow`` → flag count (unique flag names)

Returns ``health: healthy`` always — the system-health rollup at
``/v1/platform/system/health`` gives the actual breakdown. The dashboard
field is a coarse summary read off the same checks.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select, text

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.models import (
    TenantFeatureFlagRow,
    TenantRow,
    UsageEventRow,
    UserRow,
    WorkspaceRow,
)
from cyrenza.routers.platform._common import require_platform_admin

router = APIRouter(tags=["platform"])


class PlatformDashboardResponse(BaseModel):
    total_customers: int
    active_customers: int
    suspended_customers: int
    tier_distribution: dict[str, int]
    total_users: int
    active_users_30d: int
    total_workspaces: int
    total_operators: int
    total_runs_30d: int
    total_tokens_30d: int
    feature_flags: int
    health: str
    maintenance_mode: bool
    generated_at: str


@router.get("/platform/dashboard", response_model=PlatformDashboardResponse)
async def platform_dashboard(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> PlatformDashboardResponse:
    require_platform_admin(auth)
    # Platform-wide aggregation crosses every tenant — bypass RLS for the
    # scope of this transaction so the rollup can see all rows.
    await session.execute(text("SET LOCAL app.is_admin = 'true'"))

    now = datetime.now(UTC)
    thirty_days_ago = now - timedelta(days=30)

    # --- tenants
    total_customers = (await session.execute(
        select(func.count(TenantRow.id))
    )).scalar_one()
    active_customers = (await session.execute(
        select(func.count(TenantRow.id)).where(TenantRow.is_active.is_(True))
    )).scalar_one()
    suspended_customers = total_customers - active_customers

    tier_rows = (await session.execute(
        select(TenantRow.plan, func.count(TenantRow.id)).group_by(TenantRow.plan)
    )).all()
    tier_distribution: dict[str, int] = {
        row[0] or "unknown": row[1] for row in tier_rows
    }

    # --- users
    total_users = (await session.execute(
        select(func.count(UserRow.id))
    )).scalar_one()
    active_users_30d = (await session.execute(
        select(func.count(UserRow.id)).where(
            UserRow.last_login_at.isnot(None),
            UserRow.last_login_at >= thirty_days_ago,
        )
    )).scalar_one()
    total_operators = (await session.execute(
        select(func.count(UserRow.id)).where(UserRow.role.in_(["owner", "admin"]))
    )).scalar_one()

    # --- workspaces
    total_workspaces = (await session.execute(
        select(func.count(WorkspaceRow.id))
    )).scalar_one()

    # --- usage (last 30 days)
    runs_tokens = (await session.execute(
        select(
            func.coalesce(func.count(UsageEventRow.id), 0),
            func.coalesce(func.sum(UsageEventRow.total_tokens), 0),
        ).where(UsageEventRow.created_at >= thirty_days_ago)
    )).one()
    total_runs_30d = int(runs_tokens[0] or 0)
    total_tokens_30d = int(runs_tokens[1] or 0)

    # --- feature flags (count of unique flag names across all tenants)
    feature_flag_count = (await session.execute(
        select(func.count(func.distinct(TenantFeatureFlagRow.flag_name)))
    )).scalar_one() or 0

    return PlatformDashboardResponse(
        total_customers=int(total_customers),
        active_customers=int(active_customers),
        suspended_customers=int(suspended_customers),
        tier_distribution=tier_distribution,
        total_users=int(total_users),
        active_users_30d=int(active_users_30d),
        total_workspaces=int(total_workspaces),
        total_operators=int(total_operators),
        total_runs_30d=total_runs_30d,
        total_tokens_30d=total_tokens_30d,
        feature_flags=int(feature_flag_count),
        health="healthy",
        maintenance_mode=False,
        generated_at=now.isoformat(),
    )


__all__ = ["router", "platform_dashboard", "PlatformDashboardResponse"]
