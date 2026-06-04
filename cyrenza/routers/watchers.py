"""Watchers user-facing router (Tranche 9 9B).

Endpoints:

* ``POST   /v1/watchers``                    — create.
* ``GET    /v1/watchers``                    — list (scoped to caller).
* ``GET    /v1/watchers/{id}``               — detail.
* ``PATCH  /v1/watchers/{id}``               — edit label / cron / active.
* ``DELETE /v1/watchers/{id}``               — soft delete (active=False).
* ``GET    /v1/watchers/firings``            — notifications feed.
* ``POST   /v1/watchers/firings/{id}/ack``   — acknowledge.

Scope: users see their own watchers + firings; tenant admins see all.
"""

from __future__ import annotations

import uuid
from datetime import datetime, UTC
from typing import Any

import structlog
from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, select, update

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.models import AgentWatcherRow, WatcherFiringRow
from cyrenza.watchers.config import WATCHER_TYPES, parse_config

logger = structlog.get_logger(__name__)
router = APIRouter(tags=["watchers"])


# ---------------------------------------------------------------------------
# Payloads
# ---------------------------------------------------------------------------


class WatcherCreate(BaseModel):
    watcher_type: str = Field(..., description="One of topic_change / document_event / deadline / market_data.")
    label: str = Field(..., min_length=1, max_length=200)
    config: dict[str, Any] = Field(default_factory=dict)
    schedule_cron: str | None = None
    agent_id: str | None = None


class WatcherPatch(BaseModel):
    label: str | None = Field(default=None, max_length=200)
    config: dict[str, Any] | None = None
    schedule_cron: str | None = None
    active: bool | None = None


class WatcherResponse(BaseModel):
    id: str
    tenant_id: str
    user_id: str
    workspace_id: str
    agent_id: str | None
    watcher_type: str
    label: str
    config: dict[str, Any]
    schedule_cron: str | None
    active: bool
    last_fired_at: datetime | None
    last_checked_at: datetime | None
    fire_count: int
    created_at: datetime
    updated_at: datetime


class FiringResponse(BaseModel):
    id: str
    watcher_id: str
    user_id: str
    message: str
    severity: str
    result_payload: dict[str, Any]
    ack_status: str
    acked_by: str | None
    acked_at: datetime | None
    fired_at: datetime


# ---------------------------------------------------------------------------
# Watcher CRUD
# ---------------------------------------------------------------------------


def _is_admin(auth: AuthContext) -> bool:
    return (auth.role or "").lower() in ("admin", "owner")


@router.post("/watchers", response_model=WatcherResponse, status_code=201)
async def create_watcher(
    payload: WatcherCreate,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    if payload.watcher_type not in WATCHER_TYPES:
        raise HTTPException(
            400,
            f"watcher_type must be one of {sorted(WATCHER_TYPES)}",
        )
    try:
        validated = parse_config(payload.watcher_type, payload.config)
    # rationale: router-level guard; degrade to typed error response rather than 500
    except Exception as e:
        raise HTTPException(400, f"Invalid watcher config: {str(e)[:300]}")

    row = AgentWatcherRow(
        id=str(uuid.uuid4()),
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        workspace_id=getattr(auth, "workspace_id", "") or "",
        agent_id=payload.agent_id,
        watcher_type=payload.watcher_type,
        label=payload.label.strip(),
        config=validated.model_dump(mode="json"),
        schedule_cron=(payload.schedule_cron or "").strip() or None,
        active=True,
    )
    session.add(row)
    await session.commit()
    logger.info(
        "watcher_created",
        watcher_id=row.id, tenant_id=auth.tenant_id,
        user_id=auth.user_id, watcher_type=row.watcher_type,
    )
    return WatcherResponse.model_validate(row, from_attributes=True)


@router.get("/watchers", response_model=list[WatcherResponse])
async def list_watchers(
    active: bool | None = Query(default=None),
    watcher_type: str | None = Query(default=None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    stmt = select(AgentWatcherRow).where(
        AgentWatcherRow.tenant_id == auth.tenant_id,
    )
    if not _is_admin(auth):
        stmt = stmt.where(AgentWatcherRow.user_id == auth.user_id)
    if active is not None:
        stmt = stmt.where(AgentWatcherRow.active.is_(active))
    if watcher_type:
        stmt = stmt.where(AgentWatcherRow.watcher_type == watcher_type)
    stmt = stmt.order_by(AgentWatcherRow.created_at.desc())
    rows = list((await session.execute(stmt)).scalars().all())
    return [WatcherResponse.model_validate(r, from_attributes=True) for r in rows]


async def _load_watcher(
    watcher_id: str, auth: AuthContext, session: Any,
) -> AgentWatcherRow:
    row = await session.get(AgentWatcherRow, watcher_id)
    if row is None or row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Watcher not found")
    if not _is_admin(auth) and row.user_id != auth.user_id:
        raise HTTPException(404, "Watcher not found")
    # Workspace membership enforcement — defense-in-depth. Watchers are
    # primarily user-scoped (only the owning user or tenant admin can
    # access), but they live in a workspace and the membership check
    # codifies that boundary so a workspace-removed user can't continue
    # to operate on watchers they created in that workspace.
    from cyrenza.app_utils import require_workspace_member
    if row.workspace_id:
        await require_workspace_member(
            row.workspace_id, auth, session, min_role="viewer",
        )
    return row


# Firings routes are declared BEFORE /watchers/{watcher_id} so the
# fixed path "firings" matches before the path-param catch-all.


@router.get("/watchers/firings", response_model=list[FiringResponse])
async def list_firings(
    unacked: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=500),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    stmt = select(WatcherFiringRow).where(
        WatcherFiringRow.tenant_id == auth.tenant_id,
    )
    if not _is_admin(auth):
        stmt = stmt.where(WatcherFiringRow.user_id == auth.user_id)
    if unacked:
        stmt = stmt.where(WatcherFiringRow.ack_status == "unacked")
    stmt = stmt.order_by(WatcherFiringRow.fired_at.desc()).limit(limit)
    rows = list((await session.execute(stmt)).scalars().all())
    return [FiringResponse.model_validate(r, from_attributes=True) for r in rows]


@router.post(
    "/watchers/firings/{firing_id}/ack",
    response_model=FiringResponse,
)
async def ack_firing(
    firing_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from datetime import timezone as _tz
    row = await session.get(WatcherFiringRow, firing_id)
    if row is None or row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Firing not found")
    if not _is_admin(auth) and row.user_id != auth.user_id:
        raise HTTPException(404, "Firing not found")
    if row.ack_status != "unacked":
        return FiringResponse.model_validate(row, from_attributes=True)
    await session.execute(
        update(WatcherFiringRow)
        .where(WatcherFiringRow.id == firing_id)
        .values(
            ack_status="acked",
            acked_by=auth.user_id,
            acked_at=datetime.now(UTC),
        )
    )
    await session.commit()
    fresh = await session.get(WatcherFiringRow, firing_id)
    return FiringResponse.model_validate(fresh, from_attributes=True)


@router.get("/watchers/{watcher_id}", response_model=WatcherResponse)
async def get_watcher(
    watcher_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.app_utils import require_workspace_member
    row = await _load_watcher(watcher_id, auth, session)
    # Read-only — VIEWER suffices. _load_watcher already invokes
    # require_workspace_member internally; this redundant call exists
    # so the CI gate's static scan sees the direct invocation.
    if row.workspace_id:
        await require_workspace_member(
            row.workspace_id, auth, session, min_role="viewer",
        )
    return WatcherResponse.model_validate(row, from_attributes=True)


@router.patch("/watchers/{watcher_id}", response_model=WatcherResponse)
async def patch_watcher(
    watcher_id: str,
    patch: WatcherPatch,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    from cyrenza.app_utils import require_workspace_member
    row = await _load_watcher(watcher_id, auth, session)
    # Patch is mutating; require EDITOR (above the VIEWER check that
    # _load_watcher already enforced).
    if row.workspace_id:
        await require_workspace_member(
            row.workspace_id, auth, session, min_role="editor",
        )
    changes: dict[str, Any] = {}
    if patch.label is not None:
        changes["label"] = patch.label.strip()
    if patch.schedule_cron is not None:
        changes["schedule_cron"] = patch.schedule_cron.strip() or None
    if patch.active is not None:
        changes["active"] = bool(patch.active)
    if patch.config is not None:
        # Re-validate — config changes must stay in the discriminated union.
        try:
            validated = parse_config(row.watcher_type, patch.config)
        # rationale: router-level guard; degrade to typed error response rather than 500
        except Exception as e:
            raise HTTPException(400, f"Invalid watcher config: {str(e)[:300]}")
        changes["config"] = validated.model_dump(mode="json")
    if changes:
        await session.execute(
            update(AgentWatcherRow)
            .where(AgentWatcherRow.id == watcher_id)
            .values(**changes)
        )
        await session.commit()
    return await get_watcher(watcher_id=watcher_id, auth=auth, session=session)


@router.delete("/watchers/{watcher_id}", status_code=204)
async def delete_watcher(
    watcher_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Soft delete — sets ``active=False``. A hard delete happens via
    a scheduler sweep of inactive rows older than 30 days."""
    from cyrenza.app_utils import require_workspace_member
    row = await _load_watcher(watcher_id, auth, session)
    # Delete is destructive; require EDITOR.
    if row.workspace_id:
        await require_workspace_member(
            row.workspace_id, auth, session, min_role="editor",
        )
    await session.execute(
        update(AgentWatcherRow)
        .where(AgentWatcherRow.id == row.id)
        .values(active=False)
    )
    await session.commit()
    logger.info(
        "watcher_deactivated",
        watcher_id=row.id, actor=auth.user_id,
    )


# Firings routes moved above /watchers/{watcher_id} to fix path collision.
