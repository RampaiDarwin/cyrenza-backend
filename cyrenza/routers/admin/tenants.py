"""Tenant CRUD, quotas, and daily-spend limit endpoints."""

from __future__ import annotations

from datetime import datetime, timezone

import sqlalchemy
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_admin
from cyrenza.routers.admin._common import require_admin_role


router = APIRouter()


@router.get("/admin/tenants")
async def admin_list_tenants(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_admin(auth)
    from cyrenza.models import TenantRow, UserRow, UsageEventRow

    stmt = select(TenantRow).order_by(TenantRow.created_at.desc()).limit(100)
    result = await session.execute(stmt)
    tenants = []

    for t in result.scalars().all():
        user_count = (await session.execute(
            select(func.count(UserRow.id)).where(UserRow.tenant_id == t.id)
        )).scalar() or 0

        month_start = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        token_sum = (await session.execute(
            select(func.coalesce(func.sum(UsageEventRow.total_tokens), 0))
            .where(UsageEventRow.tenant_id == t.id, UsageEventRow.created_at >= month_start)
        )).scalar() or 0

        tenants.append({
            "tenant_id": t.id,
            "name": t.name,
            "plan": t.plan,
            "is_active": t.is_active,
            "user_count": user_count,
            "tokens_this_month": token_sum,
            "created_at": t.created_at,
        })

    return tenants


@router.get("/admin/tenants/{tenant_id}/usage")
async def admin_tenant_usage(
    tenant_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_admin(auth)
    from cyrenza.billing.usage import get_usage_summary
    return await get_usage_summary(tenant_id=tenant_id, workspace_id=None, db=session)


@router.post("/admin/tenants/{tenant_id}/quota")
async def admin_set_quota(
    tenant_id: str,
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Set per-tenant quotas + Tranche 4/5 rate-limit overrides.

    Accepted body fields (all optional — only present fields update):
      * ``monthly_token_limit`` — LLM budget
      * ``upload_rpm_override`` — request-count cap, /vault/upload bucket
      * ``bulk_max_override`` — files per single bulk request
      * ``upload_bytes_per_min_override`` — Tranche 5 byte budget cap

    Set any override to ``null`` to revert to the system default.
    """
    require_admin(auth)
    from cyrenza.models import TenantQuotaRow

    body = await request.json()
    monthly_limit = body.get("monthly_token_limit", 10_000_000)

    existing = (await session.execute(
        sqlalchemy.select(TenantQuotaRow).where(TenantQuotaRow.tenant_id == tenant_id)
    )).scalar_one_or_none()

    if existing:
        existing.monthly_token_limit = monthly_limit
        if "upload_rpm_override" in body:
            existing.upload_rpm_override = body["upload_rpm_override"]
        if "bulk_max_override" in body:
            existing.bulk_max_override = body["bulk_max_override"]
        if "upload_bytes_per_min_override" in body:
            existing.upload_bytes_per_min_override = body[
                "upload_bytes_per_min_override"
            ]
    else:
        session.add(TenantQuotaRow(
            tenant_id=tenant_id,
            monthly_token_limit=monthly_limit,
            upload_rpm_override=body.get("upload_rpm_override"),
            bulk_max_override=body.get("bulk_max_override"),
            upload_bytes_per_min_override=body.get(
                "upload_bytes_per_min_override"
            ),
        ))
    await session.commit()
    return {
        "status": "updated",
        "monthly_token_limit": monthly_limit,
        "upload_rpm_override": body.get("upload_rpm_override"),
        "bulk_max_override": body.get("bulk_max_override"),
        "upload_bytes_per_min_override": body.get(
            "upload_bytes_per_min_override"
        ),
    }


@router.patch("/admin/tenants/{tenant_id}/spend-limit")
async def admin_set_tenant_spend_limit(
    tenant_id: str,
    payload: dict,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Set (or clear) a tenant's per-tenant daily spend limit (Phase A5).

    Body: ``{"daily_spend_usd_limit": 100.0}`` to override, or
    ``{"daily_spend_usd_limit": null}`` to revert to the global default.

    Tenant-scoped — an admin can only patch their own tenant. Values
    <= 0 disable the gate entirely (operator knows what they're doing).
    """
    require_admin_role(auth)
    if tenant_id != auth.tenant_id:
        raise HTTPException(403, "Admins can only patch their own tenant")

    from cyrenza.models import TenantQuotaRow

    raw = payload.get("daily_spend_usd_limit", "__missing__")
    if raw == "__missing__":
        raise HTTPException(
            400, "Missing required field: daily_spend_usd_limit",
        )
    new_limit = None if raw is None else float(raw)

    stmt = select(TenantQuotaRow).where(TenantQuotaRow.tenant_id == tenant_id)
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is None:
        row = TenantQuotaRow(tenant_id=tenant_id)
        session.add(row)
        await session.flush()

    row.daily_spend_usd_limit = new_limit
    await session.commit()

    return {
        "tenant_id": tenant_id,
        "daily_spend_usd_limit": new_limit,
        "applied": True,
    }


# ---------------------------------------------------------------------------
# Provider-override config (T-AE Phase 0 P0.5).
#
# Endpoints for "Bring Your Own VPC inference" — regulated customers
# that cannot route through Cyrenza's shared LLM providers. See
# cyrenza.llm.tenant_provider_override for the schema contract and the
# scaffolding-vs-E2E status note.
# ---------------------------------------------------------------------------


@router.get("/admin/tenants/{tenant_id}/provider-override")
async def admin_get_provider_override(
    tenant_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Return the tenant's current provider override, or ``null`` if
    the tenant is on the shared chain. Tenant-scoped — an admin can
    only query their own tenant."""
    require_admin_role(auth)
    if tenant_id != auth.tenant_id:
        raise HTTPException(
            403, "Admins can only query their own tenant's provider override",
        )

    from cyrenza.llm.tenant_provider_override import (
        get_tenant_provider_override,
    )

    override = await get_tenant_provider_override(
        tenant_id=tenant_id, db=session,
    )
    return {
        "tenant_id": tenant_id,
        "override": override.model_dump(mode="json") if override else None,
    }


@router.put("/admin/tenants/{tenant_id}/provider-override")
async def admin_set_provider_override(
    tenant_id: str,
    payload: dict,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Set (or clear) a tenant's LLM provider override.

    Body: the full override config per ``TenantProviderOverride``
    pydantic model, or ``{"override": null}`` to revert the tenant
    to the shared chain.

    Validation is strict — an invalid config returns 400 so the
    admin UI surfaces the specific pydantic error. The credential
    field must use a resolver scheme (gsm://, vault://, env://,
    secret://) — raw secrets are rejected because secrets don't
    belong in a JSONB config column.
    """
    require_admin_role(auth)
    if tenant_id != auth.tenant_id:
        raise HTTPException(
            403, "Admins can only patch their own tenant's provider override",
        )

    from pydantic import ValidationError

    from cyrenza.llm.tenant_provider_override import validate_override_payload
    from cyrenza.models import TenantRow

    raw_override = payload.get("override", "__missing__")
    if raw_override == "__missing__":
        raise HTTPException(
            400, "Missing required field: override (use null to clear)",
        )

    stmt = select(TenantRow).where(TenantRow.id == tenant_id)
    tenant = (await session.execute(stmt)).scalar_one_or_none()
    if tenant is None:
        raise HTTPException(404, f"Tenant {tenant_id} not found")

    if raw_override is None:
        tenant.provider_override_config = None
        await session.commit()
        return {
            "tenant_id": tenant_id,
            "override": None,
            "applied": True,
            "cleared": True,
        }

    try:
        validated = validate_override_payload(raw_override)
    except ValidationError as e:
        raise HTTPException(
            400,
            {
                "message": "Invalid provider override config",
                "errors": e.errors(),
            },
        ) from e

    tenant.provider_override_config = validated.model_dump(mode="json")
    await session.commit()
    return {
        "tenant_id": tenant_id,
        "override": validated.model_dump(mode="json"),
        "applied": True,
        "cleared": False,
    }


@router.delete("/admin/tenants/{tenant_id}/provider-override")
async def admin_clear_provider_override(
    tenant_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Clear the tenant's provider override — revert to shared chain."""
    require_admin_role(auth)
    if tenant_id != auth.tenant_id:
        raise HTTPException(
            403, "Admins can only patch their own tenant's provider override",
        )

    from cyrenza.models import TenantRow

    stmt = select(TenantRow).where(TenantRow.id == tenant_id)
    tenant = (await session.execute(stmt)).scalar_one_or_none()
    if tenant is None:
        raise HTTPException(404, f"Tenant {tenant_id} not found")

    tenant.provider_override_config = None
    await session.commit()
    return {
        "tenant_id": tenant_id,
        "override": None,
        "applied": True,
        "cleared": True,
    }
