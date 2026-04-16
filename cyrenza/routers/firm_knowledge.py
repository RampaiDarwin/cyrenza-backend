"""Firm-knowledge admin router (Tranche 8).

Exposes the surface the admin UI needs to manage the three loops:

* ``GET /v1/admin/firm-knowledge/settings`` — read tenant-level flags.
* ``PATCH /v1/admin/firm-knowledge/settings`` — turn Loops A/C on + tune.
* ``GET /v1/admin/firm-knowledge/overrides`` — list override rows.
* ``POST /v1/admin/firm-knowledge/overrides/{id}/approve`` — candidate → live.
* ``POST /v1/admin/firm-knowledge/overrides/{id}/reject`` — with reason.
* ``POST /v1/admin/firm-knowledge/overrides/{id}/archive`` — retire a live override.
* ``GET /v1/admin/firm-knowledge/memories`` — inspect auto-generated user_correction memories.

Every endpoint requires tenant ``admin`` or ``owner`` role via
:func:`cyrenza.app_utils.require_admin`.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import structlog
from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, select, update

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_admin
from cyrenza.models import (
    MemoryRow,
    TenantPromptOverrideRow,
    TenantQuotaRow,
)

logger = structlog.get_logger(__name__)
router = APIRouter(tags=["admin", "firm_knowledge"])


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


class FirmKnowledgeSettingsResponse(BaseModel):
    tenant_id: str
    auto_index: bool
    retention_days: int
    discoverable_by: str
    # Correction detection is always on (no flag). Retained in the
    # response for FE back-compat; always True.
    memory_correction_detection: bool = True
    live_overrides: int
    candidate_overrides: int
    indexed_artifacts_approx: int | None = None


class FirmKnowledgeSettingsPatch(BaseModel):
    auto_index: bool | None = None
    retention_days: int | None = Field(default=None, ge=1, le=3650)
    discoverable_by: str | None = None


_VALID_DISCOVERABILITY = {"tenant_wide", "workspace_only", "creator_only"}


async def _ensure_quota_row(
    session: Any, tenant_id: str,
) -> TenantQuotaRow:
    """Fetch-or-create the tenant's quota row so settings have
    something to attach to. Safe to call concurrently because the
    unique index on ``tenant_id`` catches races."""
    stmt = select(TenantQuotaRow).where(
        TenantQuotaRow.tenant_id == tenant_id,
    )
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is not None:
        return row
    row = TenantQuotaRow(tenant_id=tenant_id)
    session.add(row)
    await session.flush()
    return row


@router.get(
    "/admin/firm-knowledge/settings",
    response_model=FirmKnowledgeSettingsResponse,
)
async def get_firm_knowledge_settings(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_admin(auth)
    row = await _ensure_quota_row(session, auth.tenant_id)
    live = (await session.execute(
        select(func.count(TenantPromptOverrideRow.id)).where(
            TenantPromptOverrideRow.tenant_id == auth.tenant_id,
            TenantPromptOverrideRow.status == "live",
        )
    )).scalar() or 0
    candidates = (await session.execute(
        select(func.count(TenantPromptOverrideRow.id)).where(
            TenantPromptOverrideRow.tenant_id == auth.tenant_id,
            TenantPromptOverrideRow.status == "candidate",
        )
    )).scalar() or 0
    return FirmKnowledgeSettingsResponse(
        tenant_id=auth.tenant_id,
        auto_index=bool(row.firm_knowledge_auto_index),
        retention_days=int(row.firm_knowledge_retention_days),
        discoverable_by=str(row.firm_knowledge_discoverable_by),
        memory_correction_detection=True,
        live_overrides=int(live),
        candidate_overrides=int(candidates),
    )


@router.patch(
    "/admin/firm-knowledge/settings",
    response_model=FirmKnowledgeSettingsResponse,
)
async def patch_firm_knowledge_settings(
    patch: FirmKnowledgeSettingsPatch,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_admin(auth)
    if patch.discoverable_by and patch.discoverable_by not in _VALID_DISCOVERABILITY:
        raise HTTPException(
            400,
            f"discoverable_by must be one of {sorted(_VALID_DISCOVERABILITY)}",
        )

    row = await _ensure_quota_row(session, auth.tenant_id)
    changed: dict[str, Any] = {}
    if patch.auto_index is not None:
        changed["firm_knowledge_auto_index"] = bool(patch.auto_index)
    if patch.retention_days is not None:
        changed["firm_knowledge_retention_days"] = int(patch.retention_days)
    if patch.discoverable_by is not None:
        changed["firm_knowledge_discoverable_by"] = patch.discoverable_by
    if changed:
        await session.execute(
            update(TenantQuotaRow)
            .where(TenantQuotaRow.id == row.id)
            .values(**changed)
        )
        await session.commit()
        logger.info(
            "firm_knowledge_settings_updated",
            tenant_id=auth.tenant_id, changed=list(changed.keys()),
        )
    # Return the fresh shape.
    return await get_firm_knowledge_settings(auth=auth, session=session)


# ---------------------------------------------------------------------------
# Overrides
# ---------------------------------------------------------------------------


class PromptOverrideResponse(BaseModel):
    id: str
    tenant_id: str
    agent_id_pattern: str | None
    pattern: str
    override_text: str
    confidence: float
    status: str
    supporting_edit_count: int
    source_cluster_id: str | None
    approved_by: str | None
    approved_at: datetime | None
    rejected_reason: str | None
    created_at: datetime
    updated_at: datetime


class OverrideListResponse(BaseModel):
    total: int
    overrides: list[PromptOverrideResponse]


@router.get(
    "/admin/firm-knowledge/overrides",
    response_model=OverrideListResponse,
)
async def list_overrides(
    status: str | None = Query(
        default=None,
        description="Filter to one of candidate/live/rejected/archived.",
    ),
    limit: int = Query(default=50, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_admin(auth)
    stmt = select(TenantPromptOverrideRow).where(
        TenantPromptOverrideRow.tenant_id == auth.tenant_id,
    )
    if status:
        stmt = stmt.where(TenantPromptOverrideRow.status == status)
    stmt = stmt.order_by(
        TenantPromptOverrideRow.created_at.desc(),
    ).limit(limit)
    rows = list((await session.execute(stmt)).scalars().all())
    return OverrideListResponse(
        total=len(rows),
        overrides=[PromptOverrideResponse.model_validate(r, from_attributes=True) for r in rows],
    )


async def _load_override(
    override_id: str, tenant_id: str, session: Any,
) -> TenantPromptOverrideRow:
    stmt = select(TenantPromptOverrideRow).where(
        TenantPromptOverrideRow.id == override_id,
        TenantPromptOverrideRow.tenant_id == tenant_id,
    )
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "Override not found")
    return row


@router.post(
    "/admin/firm-knowledge/overrides/{override_id}/approve",
    response_model=PromptOverrideResponse,
)
async def approve_override(
    override_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_admin(auth)
    row = await _load_override(override_id, auth.tenant_id, session)
    if row.status != "candidate":
        raise HTTPException(
            400,
            f"Only candidate overrides can be approved. Current status: {row.status}.",
        )
    now = datetime.now(timezone.utc)
    await session.execute(
        update(TenantPromptOverrideRow)
        .where(TenantPromptOverrideRow.id == override_id)
        .values(
            status="live",
            approved_by=auth.user_id,
            approved_at=now,
            rejected_reason=None,
        )
    )
    await session.commit()
    logger.info(
        "prompt_override_approved",
        override_id=override_id, tenant_id=auth.tenant_id,
        actor=auth.user_id,
    )
    row = await _load_override(override_id, auth.tenant_id, session)
    return PromptOverrideResponse.model_validate(row, from_attributes=True)


class RejectPayload(BaseModel):
    reason: str = Field(default="", max_length=500)


@router.post(
    "/admin/firm-knowledge/overrides/{override_id}/reject",
    response_model=PromptOverrideResponse,
)
async def reject_override(
    override_id: str,
    payload: RejectPayload = Body(default_factory=RejectPayload),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_admin(auth)
    row = await _load_override(override_id, auth.tenant_id, session)
    if row.status not in ("candidate", "live"):
        raise HTTPException(
            400,
            f"Cannot reject override in status={row.status}.",
        )
    await session.execute(
        update(TenantPromptOverrideRow)
        .where(TenantPromptOverrideRow.id == override_id)
        .values(
            status="rejected",
            rejected_reason=payload.reason.strip() or None,
        )
    )
    await session.commit()
    logger.info(
        "prompt_override_rejected",
        override_id=override_id, tenant_id=auth.tenant_id,
        actor=auth.user_id, reason=payload.reason[:200],
    )
    row = await _load_override(override_id, auth.tenant_id, session)
    return PromptOverrideResponse.model_validate(row, from_attributes=True)


@router.post(
    "/admin/firm-knowledge/overrides/{override_id}/archive",
    response_model=PromptOverrideResponse,
)
async def archive_override(
    override_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_admin(auth)
    row = await _load_override(override_id, auth.tenant_id, session)
    await session.execute(
        update(TenantPromptOverrideRow)
        .where(TenantPromptOverrideRow.id == override_id)
        .values(status="archived")
    )
    await session.commit()
    logger.info(
        "prompt_override_archived",
        override_id=override_id, tenant_id=auth.tenant_id,
        actor=auth.user_id,
    )
    row = await _load_override(override_id, auth.tenant_id, session)
    return PromptOverrideResponse.model_validate(row, from_attributes=True)


# ---------------------------------------------------------------------------
# Correction memories — admin inspection of Loop C output
# ---------------------------------------------------------------------------


class CorrectionMemoryResponse(BaseModel):
    id: str
    user_id: str
    workspace_id: str
    agent_id: str | None
    scope: str
    trigger: str | None
    auto_generated: bool
    content: str
    importance: float
    created_at: datetime


@router.get(
    "/admin/firm-knowledge/memories",
    response_model=list[CorrectionMemoryResponse],
)
async def list_correction_memories(
    limit: int = Query(default=50, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List recent user_correction + remember_tool memories for the
    tenant. Useful for admins to audit what the correction detector
    captured and what agents chose to remember voluntarily."""
    require_admin(auth)
    stmt = (
        select(MemoryRow)
        .where(and_(
            MemoryRow.tenant_id == auth.tenant_id,
            MemoryRow.memory_type.in_(("user_correction", "fact")),
            MemoryRow.auto_generated.is_(True)
            | (MemoryRow.trigger == "remember_tool"),
        ))
        .order_by(MemoryRow.created_at.desc())
        .limit(limit)
    )
    rows = list((await session.execute(stmt)).scalars().all())
    return [
        CorrectionMemoryResponse.model_validate(r, from_attributes=True)
        for r in rows
    ]
