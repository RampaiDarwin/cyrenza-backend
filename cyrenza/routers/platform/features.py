"""``/v1/platform/features`` — feature-flag registry (CRUD across all tenants)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select, text

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.models import TenantFeatureFlagRow
from cyrenza.routers.platform._common import require_platform_admin

router = APIRouter(tags=["platform"])


class FeatureFlag(BaseModel):
    flag_id: str
    name: str
    description: str
    status: str
    rollout_strategy: str
    rollout_percentage: int | None
    tenant_overrides: dict[str, bool]
    created_at: str
    updated_at: str


class FeatureFlagListResponse(BaseModel):
    flags: list[FeatureFlag]
    total: int


class FeatureFlagCreateRequest(BaseModel):
    name: str
    description: str
    status: str | None = "disabled"


class FeatureFlagUpdateRequest(BaseModel):
    status: str | None = None
    rollout_strategy: str | None = None
    rollout_percentage: int | None = None


async def _enter_admin_scope(session) -> None:
    await session.execute(text("SET LOCAL app.is_admin = 'true'"))


def _aggregate_flag(name: str, rows: list[TenantFeatureFlagRow]) -> FeatureFlag:
    """Roll up per-tenant rows into one global flag view."""
    enabled_count = sum(1 for r in rows if r.enabled)
    total = len(rows)
    if total == 0:
        status = "disabled"
        pct = 0
    elif enabled_count == total:
        status = "enabled"
        pct = 100
    elif enabled_count == 0:
        status = "disabled"
        pct = 0
    else:
        status = "rollout"
        pct = int(round(enabled_count * 100 / total))
    overrides = {r.tenant_id: r.enabled for r in rows}
    latest = max((r.created_at for r in rows if r.created_at), default=None)
    earliest = min((r.created_at for r in rows if r.created_at), default=None)
    return FeatureFlag(
        flag_id=name,
        name=name,
        description="",  # not stored per-flag yet; future column
        status=status,
        rollout_strategy="percentage" if status == "rollout" else "all",
        rollout_percentage=pct if status == "rollout" else None,
        tenant_overrides=overrides,
        created_at=(earliest or datetime.now(UTC)).isoformat(),
        updated_at=(latest or datetime.now(UTC)).isoformat(),
    )


@router.get("/platform/features", response_model=FeatureFlagListResponse)
async def list_features(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> FeatureFlagListResponse:
    require_platform_admin(auth)
    await _enter_admin_scope(session)
    rows = (await session.execute(
        select(TenantFeatureFlagRow).order_by(TenantFeatureFlagRow.flag_name)
    )).scalars().all()
    grouped: dict[str, list[TenantFeatureFlagRow]] = {}
    for r in rows:
        grouped.setdefault(r.flag_name, []).append(r)
    flags = [_aggregate_flag(name, group) for name, group in grouped.items()]
    return FeatureFlagListResponse(flags=flags, total=len(flags))


@router.post("/platform/features", response_model=FeatureFlag, status_code=201)
async def create_feature(
    body: FeatureFlagCreateRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> FeatureFlag:
    require_platform_admin(auth)
    await _enter_admin_scope(session)
    # Feature flags are per-tenant rows; "create" means initialise the
    # registry entry without rolling out. We persist a single sentinel
    # row against the dev tenant so the flag shows up in subsequent lists.
    existing = (await session.execute(
        select(TenantFeatureFlagRow).where(
            TenantFeatureFlagRow.flag_name == body.name
        ).limit(1)
    )).scalar_one_or_none()
    if existing:
        raise HTTPException(409, f"Feature {body.name!r} already exists")
    sentinel = TenantFeatureFlagRow(
        id=str(uuid.uuid4()),
        tenant_id=auth.tenant_id,
        flag_name=body.name,
        enabled=(body.status == "enabled"),
        updated_by=auth.user_id,
    )
    session.add(sentinel)
    await session.commit()
    return _aggregate_flag(body.name, [sentinel])


@router.patch("/platform/features/{name}", response_model=FeatureFlag)
async def update_feature(
    name: str,
    body: FeatureFlagUpdateRequest,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> FeatureFlag:
    require_platform_admin(auth)
    await _enter_admin_scope(session)
    rows = (await session.execute(
        select(TenantFeatureFlagRow).where(
            TenantFeatureFlagRow.flag_name == name
        )
    )).scalars().all()
    if not rows:
        raise HTTPException(404, f"Feature {name!r} not found")
    if body.status is not None:
        # "enabled" flips every row on; "disabled" flips every row off.
        # Rollout / ab_test require per-tenant control which the admin
        # app already exposes; the bulk status here is a coarse switch.
        for r in rows:
            r.enabled = body.status == "enabled"
    await session.commit()
    return _aggregate_flag(name, rows)


@router.delete("/platform/features/{name}", status_code=204)
async def delete_feature(
    name: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> None:
    require_platform_admin(auth)
    await _enter_admin_scope(session)
    rows = (await session.execute(
        select(TenantFeatureFlagRow).where(
            TenantFeatureFlagRow.flag_name == name
        )
    )).scalars().all()
    if not rows:
        raise HTTPException(404, f"Feature {name!r} not found")
    for r in rows:
        await session.delete(r)
    await session.commit()


__all__ = ["router"]
