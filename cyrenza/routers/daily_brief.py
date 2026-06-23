"""Capability 5 — user-facing daily-brief endpoints.

Read + acknowledge + manage preferences. All routes scoped to the
authenticated user — a user never sees another user's briefs, and
updates to preferences are always self-service (admins managing
tenant-wide settings live on a separate admin router).

Routes:
  * GET   /v1/users/me/briefs — last N briefs with delivery status
  * GET   /v1/users/me/briefs/{brief_id} — one brief detail
  * POST  /v1/users/me/briefs/{brief_id}/opened — mark opened
  * GET   /v1/users/me/brief-preferences — current settings
  * PATCH /v1/users/me/brief-preferences — update settings
  * POST  /v1/users/me/brief-unsubscribe — one-click opt-out
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import desc, select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.models import DailyBriefPreferencesRow, DailyBriefRow
from cyrenza.scheduler.brief_composer import (
    _get_or_create_preferences,
    record_brief_opened,
)

router = APIRouter(tags=["daily_brief"])


# ---------------------------------------------------------------------------
# Response shapes
# ---------------------------------------------------------------------------


class BriefItemResponse(BaseModel):
    kind: str
    title: str
    summary: str
    source_id: str
    delta: str
    citation: str | None


class BriefResponse(BaseModel):
    id: str
    headline: str
    generated_at: datetime
    opened_at: datetime | None
    opened_via: str | None
    delivery_status: dict[str, str]
    items: list[BriefItemResponse]


class PreferencesResponse(BaseModel):
    enabled: bool
    channels: list[str]
    materiality_floor: int
    snoozed_until: datetime | None
    unsubscribed_at: datetime | None
    consecutive_unopened: int


class PreferencesPatch(BaseModel):
    enabled: bool | None = None
    channels: list[str] | None = Field(default=None, max_length=10)
    materiality_floor: int | None = Field(default=None, ge=1, le=10)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


def _brief_to_response(row: DailyBriefRow) -> BriefResponse:
    return BriefResponse(
        id=row.id,
        headline=row.headline,
        generated_at=row.generated_at,
        opened_at=row.opened_at,
        opened_via=row.opened_via,
        delivery_status=dict(row.delivery_status or {}),
        items=[
            BriefItemResponse(
                kind=str(it.get("kind", "")),
                title=str(it.get("title", "")),
                summary=str(it.get("summary", "")),
                source_id=str(it.get("source_id", "")),
                delta=str(it.get("delta", "new")),
                citation=it.get("citation"),
            )
            for it in (row.items or [])
        ],
    )


@router.get("/users/me/briefs", response_model=list[BriefResponse])
async def list_my_briefs(
    limit: int = Query(14, ge=1, le=90),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    stmt = (
        select(DailyBriefRow)
        .where(
            DailyBriefRow.tenant_id == auth.tenant_id,
            DailyBriefRow.user_id == auth.user_id,
        )
        .order_by(desc(DailyBriefRow.generated_at))
        .limit(limit)
    )
    rows = list((await session.execute(stmt)).scalars().all())
    return [_brief_to_response(r) for r in rows]


@router.get("/users/me/briefs/{brief_id}", response_model=BriefResponse)
async def get_my_brief(
    brief_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    row = (
        await session.execute(
            select(DailyBriefRow).where(
                DailyBriefRow.id == brief_id,
                DailyBriefRow.tenant_id == auth.tenant_id,
                DailyBriefRow.user_id == auth.user_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Brief not found")
    return _brief_to_response(row)


@router.post(
    "/users/me/briefs/{brief_id}/opened",
    response_model=BriefResponse,
)
async def mark_brief_opened(
    brief_id: str,
    via: str = Query(
        "inapp",
        description="Channel the user opened via: inapp | email | slack",
        max_length=16,
    ),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Mark a brief as opened. Idempotent — repeated calls on the
    same brief return the existing state without changing timestamps.
    """
    updated = await record_brief_opened(
        session,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        brief_id=brief_id,
        opened_via=via,
    )
    await session.commit()
    if not updated:
        # Either brief doesn't exist OR was already opened. Fall
        # through to return the current state, with 404 only when
        # the row truly isn't accessible.
        pass
    row = (
        await session.execute(
            select(DailyBriefRow).where(
                DailyBriefRow.id == brief_id,
                DailyBriefRow.tenant_id == auth.tenant_id,
                DailyBriefRow.user_id == auth.user_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Brief not found")
    return _brief_to_response(row)


def _prefs_to_response(prefs: DailyBriefPreferencesRow) -> PreferencesResponse:
    return PreferencesResponse(
        enabled=bool(prefs.enabled),
        channels=list(prefs.channels or []),
        materiality_floor=int(prefs.materiality_floor or 2),
        snoozed_until=prefs.snoozed_until,
        unsubscribed_at=prefs.unsubscribed_at,
        consecutive_unopened=int(prefs.consecutive_unopened or 0),
    )


_ALLOWED_CHANNELS = {"email", "slack", "inapp"}


@router.get("/users/me/brief-preferences", response_model=PreferencesResponse)
async def get_my_brief_preferences(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    prefs = await _get_or_create_preferences(
        session,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
    )
    await session.commit()
    return _prefs_to_response(prefs)


@router.patch("/users/me/brief-preferences", response_model=PreferencesResponse)
async def patch_my_brief_preferences(
    patch: PreferencesPatch,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    prefs = await _get_or_create_preferences(
        session,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
    )
    if patch.enabled is not None:
        prefs.enabled = bool(patch.enabled)
        # Re-enabling lifts a prior auto-snooze immediately.
        if patch.enabled:
            prefs.snoozed_until = None
    if patch.channels is not None:
        clean = [c.lower() for c in patch.channels if c.lower() in _ALLOWED_CHANNELS]
        if not clean:
            raise HTTPException(
                status_code=400,
                detail=(f"channels must contain at least one of {sorted(_ALLOWED_CHANNELS)}"),
            )
        prefs.channels = clean
    if patch.materiality_floor is not None:
        prefs.materiality_floor = int(patch.materiality_floor)
    await session.commit()
    return _prefs_to_response(prefs)


@router.post(
    "/users/me/brief-unsubscribe",
    response_model=PreferencesResponse,
)
async def unsubscribe_from_briefs(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """One-click opt-out. Hard off — independent of ``enabled`` so an
    email footer link or equivalent can produce a durable signal that
    won't be reset by an admin bulk-enable. Users can re-subscribe
    via ``PATCH /brief-preferences`` setting ``enabled=true`` AFTER
    this row's ``unsubscribed_at`` is cleared by the admin (deliberate
    friction on re-subscribing — if a user unsubscribed they meant it)."""
    prefs = await _get_or_create_preferences(
        session,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
    )
    prefs.unsubscribed_at = datetime.utcnow()
    prefs.enabled = False
    await session.commit()
    return _prefs_to_response(prefs)
