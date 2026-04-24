"""Admin CRUD for ethical walls / Chinese walls (T-AE Phase 1 P1.2).

Endpoints:

  * GET    /v1/admin/walls                  — list walls for tenant
  * POST   /v1/admin/walls                  — create a wall
  * GET    /v1/admin/walls/{wall_id}        — read one
  * PATCH  /v1/admin/walls/{wall_id}        — update sides / activate
  * DELETE /v1/admin/walls/{wall_id}        — delete
  * POST   /v1/admin/walls/{wall_id}/toggle — flip active without
                                              losing the audit row

Tenant-scoped — admins can only manage walls within their own
tenant. A cross-tenant lookup returns 404.

Validation:
  * ``entity_type`` must be one of the canonical entity types
    (:data:`cyrenza.memory.entities.ALL_ENTITY_TYPES`).
  * A wall must have at least ONE user_id on each side AND at least
    ONE entity_id on each side — a one-sided wall is meaningless
    (no one to restrict, or nothing to restrict from).
  * A user_id may appear on at most one side of a single wall (they
    can't be on both sides of the same barrier).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import structlog
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.memory.entities import ALL_ENTITY_TYPES
from cyrenza.models import WallRow
from cyrenza.routers.admin._common import require_admin_role

logger = structlog.get_logger(__name__)
router = APIRouter()


class WallIn(BaseModel):
    """Create / update payload for an ethical wall."""

    name: str = Field(..., min_length=1, max_length=255)
    entity_type: str = Field(..., min_length=1, max_length=32)
    side_a_user_ids: list[str] = Field(default_factory=list)
    side_a_entity_ids: list[str] = Field(default_factory=list)
    side_b_user_ids: list[str] = Field(default_factory=list)
    side_b_entity_ids: list[str] = Field(default_factory=list)
    active: bool = True

    @field_validator("entity_type")
    @classmethod
    def _entity_type_canonical(cls, v: str) -> str:
        if v not in ALL_ENTITY_TYPES:
            raise ValueError(
                f"entity_type {v!r} is not a canonical type. See "
                f"cyrenza.memory.entities.ENTITY_TYPES_BY_INDUSTRY."
            )
        return v

    def _validate_sides(self) -> None:
        if not self.side_a_user_ids or not self.side_a_entity_ids:
            raise ValueError(
                "Side A must have at least one user_id and one entity_id."
            )
        if not self.side_b_user_ids or not self.side_b_entity_ids:
            raise ValueError(
                "Side B must have at least one user_id and one entity_id."
            )
        overlap = set(self.side_a_user_ids) & set(self.side_b_user_ids)
        if overlap:
            raise ValueError(
                f"Users cannot be on both sides of a single wall: "
                f"{sorted(overlap)}"
            )


class WallOut(BaseModel):
    id: str
    tenant_id: str
    name: str
    entity_type: str
    side_a_user_ids: list[str]
    side_a_entity_ids: list[str]
    side_b_user_ids: list[str]
    side_b_entity_ids: list[str]
    active: bool
    created_by: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


@router.get("/admin/walls", response_model=list[WallOut])
async def list_walls(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List every wall configured for the caller's tenant."""
    require_admin_role(auth)
    stmt = (
        select(WallRow)
        .where(WallRow.tenant_id == auth.tenant_id)
        .order_by(WallRow.created_at.desc())
    )
    rows = list((await session.execute(stmt)).scalars().all())
    return [WallOut.model_validate(r) for r in rows]


@router.post("/admin/walls", response_model=WallOut, status_code=201)
async def create_wall(
    payload: WallIn,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Create a new wall. Both sides must be populated."""
    require_admin_role(auth)
    try:
        payload._validate_sides()
    except ValueError as e:
        raise HTTPException(400, str(e)) from e

    row = WallRow(
        tenant_id=auth.tenant_id,
        name=payload.name,
        entity_type=payload.entity_type,
        side_a_user_ids=payload.side_a_user_ids,
        side_a_entity_ids=payload.side_a_entity_ids,
        side_b_user_ids=payload.side_b_user_ids,
        side_b_entity_ids=payload.side_b_entity_ids,
        active=payload.active,
        created_by=auth.user_id,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    logger.info(
        "wall_created",
        wall_id=row.id, tenant_id=auth.tenant_id,
        entity_type=payload.entity_type,
        name=payload.name, active=payload.active,
    )
    return WallOut.model_validate(row)


async def _load_wall(
    wall_id: str, tenant_id: str, session: Any,
) -> WallRow:
    stmt = select(WallRow).where(
        WallRow.id == wall_id, WallRow.tenant_id == tenant_id,
    )
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "Wall not found")
    return row


@router.get("/admin/walls/{wall_id}", response_model=WallOut)
async def get_wall(
    wall_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_admin_role(auth)
    row = await _load_wall(wall_id, auth.tenant_id, session)
    return WallOut.model_validate(row)


@router.patch("/admin/walls/{wall_id}", response_model=WallOut)
async def update_wall(
    wall_id: str,
    payload: WallIn,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Update a wall. Replaces sides wholesale — caller should send
    the full intended state, not a diff."""
    require_admin_role(auth)
    row = await _load_wall(wall_id, auth.tenant_id, session)
    try:
        payload._validate_sides()
    except ValueError as e:
        raise HTTPException(400, str(e)) from e

    row.name = payload.name
    row.entity_type = payload.entity_type
    row.side_a_user_ids = payload.side_a_user_ids
    row.side_a_entity_ids = payload.side_a_entity_ids
    row.side_b_user_ids = payload.side_b_user_ids
    row.side_b_entity_ids = payload.side_b_entity_ids
    row.active = payload.active
    row.updated_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(row)
    logger.info(
        "wall_updated",
        wall_id=wall_id, tenant_id=auth.tenant_id, active=payload.active,
    )
    return WallOut.model_validate(row)


@router.post("/admin/walls/{wall_id}/toggle", response_model=WallOut)
async def toggle_wall(
    wall_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Flip ``active`` without mutating sides — preserves the audit
    trail when compliance temporarily stands a wall down."""
    require_admin_role(auth)
    row = await _load_wall(wall_id, auth.tenant_id, session)
    row.active = not bool(row.active)
    row.updated_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(row)
    logger.info(
        "wall_toggled",
        wall_id=wall_id, tenant_id=auth.tenant_id, active=row.active,
    )
    return WallOut.model_validate(row)


@router.delete("/admin/walls/{wall_id}", status_code=204)
async def delete_wall(
    wall_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Hard-delete a wall. For a soft-off use POST /toggle instead."""
    require_admin_role(auth)
    row = await _load_wall(wall_id, auth.tenant_id, session)
    await session.delete(row)
    await session.commit()
    logger.info(
        "wall_deleted",
        wall_id=wall_id, tenant_id=auth.tenant_id,
    )
    return None
