"""Per-tenant feature-flag override endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.routers.admin._common import require_admin_role


router = APIRouter()


@router.get("/admin/flags")
async def list_tenant_flags(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List all per-tenant flag overrides for the caller's tenant.

    Admin / owner only. Returns the raw rows — read-only view that the
    frontend renders into the Learning / Settings admin screen.
    """
    require_admin_role(auth)
    from cyrenza.models import TenantFeatureFlagRow

    stmt = (
        select(TenantFeatureFlagRow)
        .where(TenantFeatureFlagRow.tenant_id == auth.tenant_id)
        .order_by(TenantFeatureFlagRow.flag_name.asc())
    )
    rows = list((await session.execute(stmt)).scalars().all())
    return {
        "flags": [
            {
                "id": r.id,
                "flag_name": r.flag_name,
                "enabled": r.enabled,
                "scoped_agent_ids": list(r.scoped_agent_ids or []),
                "updated_by": r.updated_by,
                "updated_at": r.updated_at,
            }
            for r in rows
        ],
        "count": len(rows),
    }


@router.post("/admin/flags/{flag_name}")
async def upsert_tenant_flag(
    flag_name: str,
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Enable / disable a flag for the caller's tenant. Optionally scope
    to a subset of agent ids.

    Body:
      {
        "enabled": true,
        "scoped_agent_ids": ["finance-agent", "legal-agent"]
      }

    Admin / owner only. Cache is invalidated on write so the next
    request sees the new value within ~1s.
    """
    require_admin_role(auth)
    from cyrenza.models import TenantFeatureFlagRow
    from cyrenza.feature_flags import invalidate_flag_cache

    body = await request.json()
    enabled = bool(body.get("enabled", True))
    scoped = body.get("scoped_agent_ids") or []
    if not isinstance(scoped, list):
        raise HTTPException(422, "scoped_agent_ids must be a list of strings")
    scoped = [str(a).strip() for a in scoped if str(a).strip()]

    stmt = (
        select(TenantFeatureFlagRow)
        .where(
            TenantFeatureFlagRow.tenant_id == auth.tenant_id,
            TenantFeatureFlagRow.flag_name == flag_name,
        )
        .limit(1)
    )
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is None:
        row = TenantFeatureFlagRow(
            tenant_id=auth.tenant_id,
            flag_name=flag_name,
            enabled=enabled,
            scoped_agent_ids=scoped,
            updated_by=auth.user_id,
        )
        session.add(row)
    else:
        row.enabled = enabled
        row.scoped_agent_ids = scoped
        row.updated_by = auth.user_id
    await session.commit()

    invalidate_flag_cache(tenant_id=auth.tenant_id, flag_name=flag_name)
    # Fetch fresh values (server-side defaults like `updated_at` may not be
    # populated until after a refresh, especially on sqlite test DBs).
    await session.refresh(row)

    return {
        "id": row.id,
        "flag_name": row.flag_name,
        "enabled": row.enabled,
        "scoped_agent_ids": list(row.scoped_agent_ids or []),
        "updated_at": row.updated_at,
    }


@router.delete("/admin/flags/{flag_name}", status_code=204)
async def delete_tenant_flag(
    flag_name: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Remove the tenant override. Tenant reverts to the global default.

    Admin / owner only.
    """
    require_admin_role(auth)
    from cyrenza.models import TenantFeatureFlagRow
    from cyrenza.feature_flags import invalidate_flag_cache

    stmt = (
        select(TenantFeatureFlagRow)
        .where(
            TenantFeatureFlagRow.tenant_id == auth.tenant_id,
            TenantFeatureFlagRow.flag_name == flag_name,
        )
        .limit(1)
    )
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "Flag override not found")

    await session.delete(row)
    await session.commit()

    invalidate_flag_cache(tenant_id=auth.tenant_id, flag_name=flag_name)
