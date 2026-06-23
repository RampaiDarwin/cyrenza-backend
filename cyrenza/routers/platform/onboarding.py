"""``/v1/platform/onboarding/pipeline`` — signup-funnel conversion rollup."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select, text

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.models import (
    TenantRow,
    UsageEventRow,
    UserRow,
    WorkspaceRow,
)
from cyrenza.routers.platform._common import require_platform_admin

router = APIRouter(tags=["platform"])


class OnboardingPipelineResponse(BaseModel):
    signups_total: int
    signups_30d: int
    signups_7d: int
    verified_emails: int
    created_workspace: int
    ran_first_agent: int
    became_paying: int
    conversion_rate: float
    pending_activations: int
    generated_at: str


@router.get(
    "/platform/onboarding/pipeline", response_model=OnboardingPipelineResponse,
)
async def onboarding_pipeline(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> OnboardingPipelineResponse:
    require_platform_admin(auth)
    await session.execute(text("SET LOCAL app.is_admin = 'true'"))

    now = datetime.now(UTC)
    seven_days_ago = now - timedelta(days=7)
    thirty_days_ago = now - timedelta(days=30)

    signups_total = (await session.execute(
        select(func.count(UserRow.id))
    )).scalar_one()
    signups_30d = (await session.execute(
        select(func.count(UserRow.id))
        .where(UserRow.created_at >= thirty_days_ago)
    )).scalar_one()
    signups_7d = (await session.execute(
        select(func.count(UserRow.id))
        .where(UserRow.created_at >= seven_days_ago)
    )).scalar_one()
    verified_emails = (await session.execute(
        select(func.count(UserRow.id)).where(UserRow.email_verified.is_(True))
    )).scalar_one()
    pending_activations = (await session.execute(
        select(func.count(UserRow.id)).where(
            UserRow.status == "invited",
        )
    )).scalar_one()

    created_workspace = (await session.execute(
        select(func.count(func.distinct(WorkspaceRow.tenant_id)))
    )).scalar_one()
    ran_first_agent = (await session.execute(
        select(func.count(func.distinct(UsageEventRow.tenant_id)))
    )).scalar_one()
    became_paying = (await session.execute(
        select(func.count(TenantRow.id)).where(
            TenantRow.is_active.is_(True),
            TenantRow.plan != "starter",
        )
    )).scalar_one()

    conversion_rate = (
        float(became_paying) / float(signups_total) if signups_total else 0.0
    )

    return OnboardingPipelineResponse(
        signups_total=int(signups_total),
        signups_30d=int(signups_30d),
        signups_7d=int(signups_7d),
        verified_emails=int(verified_emails),
        created_workspace=int(created_workspace),
        ran_first_agent=int(ran_first_agent),
        became_paying=int(became_paying),
        conversion_rate=round(conversion_rate, 4),
        pending_activations=int(pending_activations),
        generated_at=now.isoformat(),
    )


__all__ = ["router"]
