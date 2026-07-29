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
