"""Cross-tenant operations reserved for Cyrenza platform workforce."""

from __future__ import annotations

from datetime import UTC, datetime

import sqlalchemy
import structlog
from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select

from cyrenza.app_deps import AuthContext, get_platform_session
from cyrenza.auth.platform import get_platform_operator

router = APIRouter(prefix="/tenants")
logger = structlog.get_logger(__name__)


@router.get("")
async def list_tenants(
    operator: AuthContext = Depends(get_platform_operator),
    session=Depends(get_platform_session),
):
    from cyrenza.models import TenantRow, UsageEventRow, UserRow

    stmt = select(TenantRow).order_by(TenantRow.created_at.desc()).limit(100)
    result = await session.execute(stmt)
    tenants = []
    month_start = datetime.now(UTC).replace(
        day=1, hour=0, minute=0, second=0, microsecond=0,
    )

    for tenant in result.scalars().all():
        user_count = (await session.execute(
            select(func.count(UserRow.id)).where(UserRow.tenant_id == tenant.id)
        )).scalar() or 0
        token_sum = (await session.execute(
            select(func.coalesce(func.sum(UsageEventRow.total_tokens), 0))
            .where(
                UsageEventRow.tenant_id == tenant.id,
                UsageEventRow.created_at >= month_start,
            )
        )).scalar() or 0
        tenants.append({
            "tenant_id": tenant.id,
            "name": tenant.name,
            "plan": tenant.plan,
            "is_active": tenant.is_active,
            "user_count": user_count,
            "tokens_this_month": token_sum,
            "created_at": tenant.created_at,
        })

    logger.info(
        "platform_tenants_listed",
        operator_id=operator.user_id,
        result_count=len(tenants),
    )
    return tenants


@router.get("/{tenant_id}/usage")
async def tenant_usage(
    tenant_id: str,
    operator: AuthContext = Depends(get_platform_operator),
    session=Depends(get_platform_session),
):
    from cyrenza.billing.usage import get_usage_summary

    result = await get_usage_summary(
        tenant_id=tenant_id,
        workspace_id=None,
        db=session,
    )
    logger.info(
        "platform_tenant_usage_read",
        operator_id=operator.user_id,
        target_tenant_id=tenant_id,
    )
    return result


@router.post("/{tenant_id}/quota")
async def set_tenant_quota(
    tenant_id: str,
    request: Request,
    operator: AuthContext = Depends(get_platform_operator),
    session=Depends(get_platform_session),
):
    from cyrenza.models import TenantQuotaRow

    body = await request.json()
    monthly_limit = body.get("monthly_token_limit", 10_000_000)
    existing = (await session.execute(
        sqlalchemy.select(TenantQuotaRow).where(
            TenantQuotaRow.tenant_id == tenant_id,
        )
    )).scalar_one_or_none()

    values = {
        "monthly_token_limit": monthly_limit,
        "upload_rpm_override": body.get("upload_rpm_override"),
        "bulk_max_override": body.get("bulk_max_override"),
        "upload_bytes_per_min_override": body.get(
            "upload_bytes_per_min_override",
        ),
    }
    if existing:
        for field, value in values.items():
            if field == "monthly_token_limit" or field in body:
                setattr(existing, field, value)
    else:
        existing = TenantQuotaRow(tenant_id=tenant_id, **values)
        session.add(existing)

    await session.commit()
    logger.warning(
        "platform_tenant_quota_changed",
        operator_id=operator.user_id,
        target_tenant_id=tenant_id,
        changed_fields=sorted(body),
    )
    return {"status": "updated", **values}
