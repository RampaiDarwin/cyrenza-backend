"""Capability 3 — admin endpoints for firm-POV review.

The synthesis job writes draft ``FirmKnowledgePOVRow`` rows each
Sunday 05:00 UTC. Those rows are invisible to retrieval until an
admin approves them here. Endpoints:

  * GET  /v1/admin/firm-pov            — list (filter by industry/status)
  * GET  /v1/admin/firm-pov/{id}       — one row with supporting artifact ids
  * POST /v1/admin/firm-pov/{id}/approve — make retrieval-eligible
  * POST /v1/admin/firm-pov/{id}/reject  — mark as not-approved + optional note
  * PATCH /v1/admin/firm-pov/{id}       — edit pov_text before approving
"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import desc, select, update

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_admin
from cyrenza.models import FirmKnowledgePOVRow

router = APIRouter(tags=["admin", "firm_knowledge"])


class FirmPOVResponse(BaseModel):
    id: str
    tenant_id: str
    industry: str
    topic: str
    pov_text: str
    supporting_artifact_ids: list[str]
    confidence: float
    generated_at: datetime
    approved_at: datetime | None
    approved_by: str | None
    superseded_at: datetime | None
    supersedes_id: str | None
    admin_note: str | None

    @property
    def status(self) -> str:
        if self.superseded_at is not None:
            return "superseded"
        if self.approved_at is not None:
            return "live"
        return "draft"


async def _load_pov(
    pov_id: str,
    tenant_id: str,
    session,
) -> FirmKnowledgePOVRow:
    row = (
        await session.execute(
            select(FirmKnowledgePOVRow).where(
                FirmKnowledgePOVRow.id == pov_id,
                FirmKnowledgePOVRow.tenant_id == tenant_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Firm POV not found")
    return row


@router.get(
    "/admin/firm-pov",
    response_model=list[FirmPOVResponse],
)
async def list_firm_povs(
    industry: str | None = Query(None, max_length=64),
    status: str | None = Query(
        None,
        description="One of 'draft' | 'live' | 'superseded'. Absent returns all.",
    ),
    limit: int = Query(100, ge=1, le=500),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_admin(auth)
    stmt = (
        select(FirmKnowledgePOVRow)
        .where(FirmKnowledgePOVRow.tenant_id == auth.tenant_id)
        .order_by(desc(FirmKnowledgePOVRow.generated_at))
        .limit(limit)
    )
    if industry:
        stmt = stmt.where(FirmKnowledgePOVRow.industry == industry)
    if status == "draft":
        stmt = stmt.where(
            FirmKnowledgePOVRow.approved_at.is_(None),
            FirmKnowledgePOVRow.superseded_at.is_(None),
        )
    elif status == "live":
        stmt = stmt.where(
            FirmKnowledgePOVRow.approved_at.isnot(None),
            FirmKnowledgePOVRow.superseded_at.is_(None),
        )
    elif status == "superseded":
        stmt = stmt.where(FirmKnowledgePOVRow.superseded_at.isnot(None))
    rows = list((await session.execute(stmt)).scalars().all())
    return [FirmPOVResponse.model_validate(r, from_attributes=True) for r in rows]


@router.get("/admin/firm-pov/{pov_id}", response_model=FirmPOVResponse)
async def get_firm_pov(
    pov_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_admin(auth)
    row = await _load_pov(pov_id, auth.tenant_id, session)
    return FirmPOVResponse.model_validate(row, from_attributes=True)


class ApprovePayload(BaseModel):
    admin_note: str = Field(default="", max_length=500)


@router.post(
    "/admin/firm-pov/{pov_id}/approve",
    response_model=FirmPOVResponse,
)
async def approve_firm_pov(
    pov_id: str,
    payload: ApprovePayload = ApprovePayload(),  # noqa: B008 — read-only optional body (FastAPI default)
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_admin(auth)
    row = await _load_pov(pov_id, auth.tenant_id, session)
    if row.superseded_at is not None:
        raise HTTPException(
            status_code=400,
            detail="Cannot approve a superseded POV — a fresher row has replaced it.",
        )
    if row.approved_at is not None:
        raise HTTPException(
            status_code=400,
            detail="POV is already approved.",
        )
    now = datetime.now(UTC)
    await session.execute(
        update(FirmKnowledgePOVRow)
        .where(FirmKnowledgePOVRow.id == pov_id)
        .values(
            approved_at=now,
            approved_by=auth.user_id,
            admin_note=payload.admin_note.strip() or None,
        )
    )
    await session.commit()
    row = await _load_pov(pov_id, auth.tenant_id, session)
    return FirmPOVResponse.model_validate(row, from_attributes=True)


class RejectPayload(BaseModel):
    reason: str = Field(default="", max_length=500)


@router.post(
    "/admin/firm-pov/{pov_id}/reject",
    response_model=FirmPOVResponse,
)
async def reject_firm_pov(
    pov_id: str,
    payload: RejectPayload = RejectPayload(),  # noqa: B008 — read-only optional body (FastAPI default)
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Reject a draft POV — we record it with ``superseded_at`` set
    to now so it never re-appears in the retrieval path. Approvals
    can't reject a live row; admin must use the override rollback
    flow for that case."""
    require_admin(auth)
    row = await _load_pov(pov_id, auth.tenant_id, session)
    if row.approved_at is not None:
        raise HTTPException(
            status_code=400,
            detail="Cannot reject a live POV. Use the firm-knowledge rollback flow.",
        )
    now = datetime.now(UTC)
    await session.execute(
        update(FirmKnowledgePOVRow)
        .where(FirmKnowledgePOVRow.id == pov_id)
        .values(
            superseded_at=now,
            admin_note=payload.reason.strip() or None,
        )
    )
    await session.commit()
    row = await _load_pov(pov_id, auth.tenant_id, session)
    return FirmPOVResponse.model_validate(row, from_attributes=True)


class EditPOVPayload(BaseModel):
    pov_text: str = Field(..., min_length=20, max_length=2000)


@router.patch(
    "/admin/firm-pov/{pov_id}",
    response_model=FirmPOVResponse,
)
async def edit_firm_pov(
    pov_id: str,
    payload: EditPOVPayload,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Edit ``pov_text`` before approving. Disallowed on live rows —
    the admin must reject + create a new curated row if they want to
    change a live POV (preserves audit trail)."""
    require_admin(auth)
    row = await _load_pov(pov_id, auth.tenant_id, session)
    if row.approved_at is not None or row.superseded_at is not None:
        raise HTTPException(
            status_code=400,
            detail="Only draft POVs can be edited.",
        )
    await session.execute(
        update(FirmKnowledgePOVRow).where(FirmKnowledgePOVRow.id == pov_id).values(pov_text=payload.pov_text.strip())
    )
    await session.commit()
    row = await _load_pov(pov_id, auth.tenant_id, session)
    return FirmPOVResponse.model_validate(row, from_attributes=True)
