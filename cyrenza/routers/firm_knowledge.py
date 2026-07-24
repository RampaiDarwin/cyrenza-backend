"""Firm Intelligence administration.

* ``GET /v1/admin/firm-knowledge/settings`` — read tenant-level flags.
* ``PATCH /v1/admin/firm-knowledge/settings`` — configure firm corpus policy.
* ``GET /v1/admin/firm-knowledge/corpus`` — browse/audit the indexed
  corpus by classification and provenance.
* ``GET /v1/admin/firm-knowledge/memories`` — inspect saved firm context.

Every endpoint requires tenant ``admin`` or ``owner`` role via
:func:`cyrenza.app_utils.require_admin`.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, select, update

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_admin
from cyrenza.models import (
    MemoryRow,
    TenantQuotaRow,
    TenantTemplateOverrideRow,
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
    indexed_artifacts_approx: int | None = None
    resolved_default_reason: str


class FirmKnowledgeSettingsPatch(BaseModel):
    auto_index: bool | None = None
    retention_days: int | None = Field(default=None, ge=1, le=3650)
    discoverable_by: str | None = None


_VALID_DISCOVERABILITY = {"tenant_wide", "workspace_only", "creator_only"}


async def _ensure_quota_row(
    session: Any, tenant_id: str,
) -> tuple[TenantQuotaRow, bool]:
    """Fetch-or-create the tenant's quota row so settings have
    something to attach to. Safe to call concurrently because the
    unique index on ``tenant_id`` catches races.

    Returns ``(row, row_is_new)``. Firm Intelligence indexing is enabled by
    default because every Cyrenza tenant is a CRE firm.
    """
    stmt = select(TenantQuotaRow).where(
        TenantQuotaRow.tenant_id == tenant_id,
    )
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is not None:
        return row, False
    row = TenantQuotaRow(
        tenant_id=tenant_id,
        firm_knowledge_auto_index=True,
    )
    session.add(row)
    await session.flush()
    return row, True


@router.get(
    "/admin/firm-knowledge/settings",
    response_model=FirmKnowledgeSettingsResponse,
)
async def get_firm_knowledge_settings(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_admin(auth)
    row, was_new = await _ensure_quota_row(
        session, auth.tenant_id,
    )
    if was_new:
        await session.commit()
        logger.info(
            "firm_knowledge_quota_row_seeded",
            tenant_id=auth.tenant_id,
            auto_index=bool(row.firm_knowledge_auto_index),
            reason="cre_product_default",
        )
    return FirmKnowledgeSettingsResponse(
        tenant_id=auth.tenant_id,
        auto_index=bool(row.firm_knowledge_auto_index),
        retention_days=int(row.firm_knowledge_retention_days),
        discoverable_by=str(row.firm_knowledge_discoverable_by),
        resolved_default_reason="tenant_quota_row",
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

    row, was_new = await _ensure_quota_row(
        session, auth.tenant_id,
    )
    if was_new:
        # PATCH implies explicit intent — we still commit the seeded
        # row first so the unique-index race is resolved before the
        # caller's update is applied.
        await session.commit()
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
# Corpus transparency (M4 Phase 1)
# ---------------------------------------------------------------------------


class CorpusDocument(BaseModel):
    source_id: str
    source_name: str
    firm_knowledge_class: str
    provenance_source: str
    domain: str = ""
    artifact_id: str = ""
    preview: str = ""
    chunk_count: int = 0


class FirmKnowledgeCorpusResponse(BaseModel):
    tenant_id: str
    total: int
    counts_by_class: dict[str, int] = Field(default_factory=dict)
    counts_by_provenance: dict[str, int] = Field(default_factory=dict)
    items: list[CorpusDocument] = Field(default_factory=list)
    truncated: bool = False


@router.get(
    "/admin/firm-knowledge/corpus",
    response_model=FirmKnowledgeCorpusResponse,
)
async def get_firm_knowledge_corpus(
    firm_knowledge_class: str | None = Query(
        None, description="Filter to one FirmKnowledgeClass value."
    ),
    provenance_source: str | None = Query(
        None, description="Filter to one ProvenanceSource value."
    ),
    limit: int = Query(50, ge=1, le=200),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
) -> FirmKnowledgeCorpusResponse:
    """Browse + audit the tenant's firm-knowledge corpus (M4 Phase 1).

    Surfaces server-side aggregate counts by Phase-H classification
    (``firm_knowledge_class``) and intake path (``provenance_source``)
    plus a document-level sample page. Read-only; the admin's window into
    "what is actually in our firm knowledge, and how did it get there."
    Admin/owner only.
    """
    require_admin(auth)

    # Validate filter values against the canonical vocabularies so a typo
    # surfaces as a 400 rather than silently returning an empty corpus.
    from cyrenza.knowledge.policies import FirmKnowledgeClass, ProvenanceSource
    if firm_knowledge_class is not None:
        valid = {e.value for e in FirmKnowledgeClass}
        if firm_knowledge_class not in valid:
            raise HTTPException(
                status_code=400,
                detail=f"Unknown firm_knowledge_class. Valid: {sorted(valid)}",
            )
    if provenance_source is not None:
        valid_p = {e.value for e in ProvenanceSource}
        if provenance_source not in valid_p:
            raise HTTPException(
                status_code=400,
                detail=f"Unknown provenance_source. Valid: {sorted(valid_p)}",
            )

    from cyrenza.rag.vector_store import get_vector_store
    store = await get_vector_store()
    data = await store.firm_knowledge_corpus_audit(
        tenant_id=auth.tenant_id,
        firm_knowledge_class=firm_knowledge_class,
        provenance_source=provenance_source,
        limit=limit,
    )
    return FirmKnowledgeCorpusResponse(tenant_id=auth.tenant_id, **data)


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
