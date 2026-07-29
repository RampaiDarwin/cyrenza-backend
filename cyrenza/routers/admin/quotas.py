"""Per-tenant budget endpoints: upload bytes, daily spend, embedding tokens."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.routers.admin._common import require_admin_role

router = APIRouter()


@router.get("/admin/upload-budget")
async def admin_upload_byte_budget(
    user_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Return upload-budget headroom for a user in the calling firm.

    Tenant administrators cannot inspect another firm's users or budget.
    """
    require_admin_role(auth)
    from sqlalchemy import select

    from cyrenza.models import UserRow

    user = (await session.execute(
        select(UserRow).where(
            UserRow.id == user_id,
            UserRow.tenant_id == auth.tenant_id,
        )
    )).scalar_one_or_none()
    if user is None:
        raise HTTPException(404, "User not found")

    from cyrenza.vault.byte_budget import get_status
    status = await get_status(
        user_id=user_id, tenant_id=auth.tenant_id, db=session,
    )
    return {
        "user_id": user_id,
        "tenant_id": auth.tenant_id,
        "user_used_bytes": status.user_used,
        "user_cap_bytes": status.user_cap,
        "user_remaining_bytes": max(0, status.user_cap - status.user_used),
        "tenant_used_bytes": status.tenant_used,
        "tenant_cap_bytes": status.tenant_cap,
        "tenant_remaining_bytes": max(0, status.tenant_cap - status.tenant_used),
        "window_seconds": status.window_seconds,
    }


@router.post("/admin/upload-budget/reset")
async def admin_upload_byte_budget_reset(
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Clear an upload-budget window for a user in the calling firm.

    Body: ``{"user_id": "<id>"}``.
    """
    require_admin_role(auth)
    body = await request.json()
    user_id = body.get("user_id")
    if not user_id:
        raise HTTPException(400, "user_id is required")
    from sqlalchemy import select

    from cyrenza.models import UserRow

    user = (await session.execute(
        select(UserRow).where(
            UserRow.id == user_id,
            UserRow.tenant_id == auth.tenant_id,
        )
    )).scalar_one_or_none()
    if user is None:
        raise HTTPException(404, "User not found")

    from cyrenza.vault.byte_budget import reset_user_window
    await reset_user_window(user_id=user_id)
    return {"status": "reset", "user_id": user_id}


@router.get("/admin/spend/daily")
async def admin_daily_spend(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Return the calling tenant's rolling-24h LLM-spend status (Phase A5).

    Surfaces ``spend_usd``, ``limit_usd``, ``pct_used``, warn/exceeded
    flags, and whether the limit is the global default or a per-tenant
    override. Operators dashboard this to see runaway loops before
    users complain.
    """
    require_admin_role(auth)
    from cyrenza.billing.usage import compute_daily_spend_status
    status = await compute_daily_spend_status(auth.tenant_id, session)
    return {
        "tenant_id": status.tenant_id,
        "spend_usd": status.spend_usd,
        "limit_usd": status.limit_usd,
        "pct_used": status.pct_used,
        "warn": status.warn,
        "exceeded": status.exceeded,
        "limit_source": status.limit_source,
        "window_seconds": status.window_seconds,
    }


@router.get("/admin/vault/embedding-budget")
async def get_embedding_budget(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Return the calling tenant's current embedding-budget state.

    Admin / owner only. Surfaces ``tokens_used_today``, ``daily_cap_tokens``,
    and the computed ``pct_used`` for dashboards; returns whether
    enforcement is globally on (``enforced=True`` means calls that
    would exceed the cap will return 429).
    """
    require_admin_role(auth)
    from cyrenza.rag.budget import get_status
    status = await get_status(auth.tenant_id, session)
    return {
        "tenant_id": status.tenant_id,
        "tokens_used_today": status.tokens_used_today,
        "daily_cap_tokens": status.daily_cap_tokens,
        "remaining_tokens": status.remaining_tokens,
        "pct_used": status.pct_used,
        "reset_at_utc": status.reset_at_utc,
        "enforced": status.enforced,
    }
