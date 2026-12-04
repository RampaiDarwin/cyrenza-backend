"""Calling-firm settings. Cross-tenant operations live under /platform."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.routers.admin._common import require_admin_role

router = APIRouter()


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
