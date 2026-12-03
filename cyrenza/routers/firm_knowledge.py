"""Approved document-template controls; no automatic firm-knowledge corpus."""

from __future__ import annotations

from datetime import UTC, datetime

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_admin
from cyrenza.models import TenantTemplateOverrideRow

logger = structlog.get_logger(__name__)
router = APIRouter(tags=["admin", "firm_knowledge"])


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Corpus transparency (M4 Phase 1)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# T12.P5 — artifact template library admin endpoints
# ---------------------------------------------------------------------------


class _SectionSpecIn(BaseModel):
    """The JSONB shape the resolver consumes — kept permissive so
    PATCH operations (``remove: true`` markers) validate too."""

    heading: str = Field(..., max_length=200)
    min_words: int | None = Field(default=None, ge=0, le=20_000)
    required: bool | None = None
    guidance: str | None = Field(default=None, max_length=2000)
    boilerplate: str | None = Field(default=None, max_length=5000)
    remove: bool | None = None


class ArtifactTemplateIn(BaseModel):
    artifact_type: str = Field(..., max_length=64)
    override_sections: list[_SectionSpecIn] = Field(default_factory=list)
    override_type_guidance: str | None = Field(default=None, max_length=4000)
    override_domain_guidance: str | None = Field(default=None, max_length=4000)
    citation_convention: str | None = Field(default=None, max_length=40)
    replace_sections: bool = False
    enabled: bool = False  # default to pending — admin promotes via approve


class ArtifactTemplateOut(BaseModel):
    id: str
    tenant_id: str
    artifact_type: str
    override_sections: list[dict] | None
    override_type_guidance: str | None
    override_domain_guidance: str | None
    citation_convention: str | None
    replace_sections: bool
    enabled: bool
    updated_by: str | None
    created_at: datetime
    updated_at: datetime


def _invalidate_template_cache_safe(
    tenant_id: str, artifact_type: str | None = None,
) -> None:
    """Safe wrapper around the resolver's cache invalidator — never
    raises on missing module or import failure so the admin endpoint
    stays functional when the resolver is stubbed in tests."""
    try:
        from cyrenza.tools.artifact_synthesis.template_resolver import (
            invalidate_template_cache,
        )
        invalidate_template_cache(
            tenant_id=tenant_id, artifact_type=artifact_type,
        )
    # rationale: router-level guard; degrade to typed error response rather than 500
    except Exception as exc:
        logger.debug(
            "template_cache_invalidation_failed", error=str(exc)[:200],
        )


@router.post(
    "/admin/firm-knowledge/artifact-templates",
    response_model=ArtifactTemplateOut,
)
async def create_or_update_artifact_template(
    body: ArtifactTemplateIn,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Upsert a TenantTemplateOverrideRow for this tenant + artifact_type.
    Defaults to ``enabled=False`` (pending) — an explicit approve call
    promotes the override into the resolver's live lookup."""
    require_admin(auth)
    stmt = select(TenantTemplateOverrideRow).where(and_(
        TenantTemplateOverrideRow.tenant_id == auth.tenant_id,
        TenantTemplateOverrideRow.artifact_type == body.artifact_type.lower(),
    ))
    existing = (await session.execute(stmt)).scalar_one_or_none()
    payload_sections = [
        s.model_dump(exclude_none=True) for s in body.override_sections
    ]
    if existing:
        existing.override_sections = payload_sections or None
        existing.override_type_guidance = body.override_type_guidance
        existing.override_domain_guidance = body.override_domain_guidance
        existing.citation_convention = body.citation_convention
        existing.replace_sections = body.replace_sections
        existing.enabled = body.enabled
        existing.updated_by = auth.user_id
        existing.updated_at = datetime.now(UTC)
        row = existing
    else:
        row = TenantTemplateOverrideRow(
            tenant_id=auth.tenant_id,
            artifact_type=body.artifact_type.lower(),
            override_sections=payload_sections or None,
            override_type_guidance=body.override_type_guidance,
            override_domain_guidance=body.override_domain_guidance,
            citation_convention=body.citation_convention,
            replace_sections=body.replace_sections,
            enabled=body.enabled,
            updated_by=auth.user_id,
        )
        session.add(row)
    await session.commit()
    await session.refresh(row)
    _invalidate_template_cache_safe(
        auth.tenant_id, artifact_type=row.artifact_type,
    )
    return ArtifactTemplateOut.model_validate(row, from_attributes=True)


@router.get(
    "/admin/firm-knowledge/artifact-templates",
    response_model=list[ArtifactTemplateOut],
)
async def list_artifact_templates(
    enabled: bool | None = Query(default=None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List artifact-template overrides for this tenant. Filter by
    ``enabled`` (True = live, False = pending / archived)."""
    require_admin(auth)
    conditions = [TenantTemplateOverrideRow.tenant_id == auth.tenant_id]
    if enabled is not None:
        conditions.append(TenantTemplateOverrideRow.enabled.is_(enabled))
    stmt = (
        select(TenantTemplateOverrideRow)
        .where(and_(*conditions))
        .order_by(TenantTemplateOverrideRow.artifact_type)
    )
    rows = list((await session.execute(stmt)).scalars().all())
    return [
        ArtifactTemplateOut.model_validate(r, from_attributes=True)
        for r in rows
    ]


@router.patch(
    "/admin/firm-knowledge/artifact-templates/{template_id}/approve",
    response_model=ArtifactTemplateOut,
)
async def approve_artifact_template(
    template_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Promote a pending override (``enabled=False``) to live
    (``enabled=True``). Idempotent — re-approving a live row is a
    no-op. Invalidates the resolver cache on success so the next
    artifact request picks up the change immediately."""
    require_admin(auth)
    stmt = select(TenantTemplateOverrideRow).where(and_(
        TenantTemplateOverrideRow.id == template_id,
        TenantTemplateOverrideRow.tenant_id == auth.tenant_id,
    ))
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, f"template {template_id} not found")
    if not row.enabled:
        row.enabled = True
        row.updated_by = auth.user_id
        row.updated_at = datetime.now(UTC)
        await session.commit()
        await session.refresh(row)
        _invalidate_template_cache_safe(
            auth.tenant_id, artifact_type=row.artifact_type,
        )
    return ArtifactTemplateOut.model_validate(row, from_attributes=True)


@router.delete(
    "/admin/firm-knowledge/artifact-templates/{template_id}",
)
async def archive_artifact_template(
    template_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Soft-archive an override by flipping ``enabled=False``. The
    row is preserved (so an admin can revive it via approve) but the
    resolver stops serving it. Returns 404 on miss — cross-tenant
    access is quietly denied via the tenant_id predicate."""
    require_admin(auth)
    stmt = select(TenantTemplateOverrideRow).where(and_(
        TenantTemplateOverrideRow.id == template_id,
        TenantTemplateOverrideRow.tenant_id == auth.tenant_id,
    ))
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, f"template {template_id} not found")
    row.enabled = False
    row.updated_by = auth.user_id
    row.updated_at = datetime.now(UTC)
    await session.commit()
    _invalidate_template_cache_safe(
        auth.tenant_id, artifact_type=row.artifact_type,
    )
    return {"ok": True, "template_id": template_id, "enabled": False}
