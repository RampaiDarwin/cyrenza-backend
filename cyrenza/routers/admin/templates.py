"""Per-tenant artifact-template overrides + firm house-style endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.routers.admin._common import require_admin_role


router = APIRouter()


@router.get("/admin/templates/overrides")
async def list_template_overrides(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List this tenant's template overrides.

    Admin / owner only. Read-only view for the admin UI.
    """
    require_admin_role(auth)
    from cyrenza.models import TenantTemplateOverrideRow

    stmt = (
        select(TenantTemplateOverrideRow)
        .where(TenantTemplateOverrideRow.tenant_id == auth.tenant_id)
        .order_by(TenantTemplateOverrideRow.artifact_type.asc())
    )
    rows = list((await session.execute(stmt)).scalars().all())
    return {
        "overrides": [
            {
                "id": r.id,
                "artifact_type": r.artifact_type,
                "enabled": r.enabled,
                "replace_sections": r.replace_sections,
                "override_sections": list(r.override_sections or [])
                if r.override_sections is not None else None,
                "override_type_guidance": r.override_type_guidance,
                "override_domain_guidance": r.override_domain_guidance,
                "citation_convention": r.citation_convention,
                "updated_by": r.updated_by,
                "updated_at": r.updated_at,
            }
            for r in rows
        ],
        "count": len(rows),
    }


@router.post("/admin/templates/overrides/{artifact_type}")
async def upsert_template_override(
    artifact_type: str,
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Upsert a per-tenant template override for this artifact_type.

    Body (all fields optional; unset fields leave the prior value):
      {
        "enabled": true,
        "replace_sections": false,
        "override_sections": [
            {"heading": "Scope", "min_words": 180, "required": true,
             "guidance": "..."},
            {"heading": "Unwanted Section", "remove": true}
        ],
        "override_type_guidance": "...",
        "override_domain_guidance": "...",
        "citation_convention": "bluebook"
      }

    Admin / owner only. Cache invalidated on write.
    """
    require_admin_role(auth)
    from cyrenza.models import TenantTemplateOverrideRow
    from cyrenza.tools.artifact_synthesis.template_resolver import (
        invalidate_template_cache,
    )

    body = await request.json()
    if "override_sections" in body and body["override_sections"] is not None:
        if not isinstance(body["override_sections"], list):
            raise HTTPException(422, "override_sections must be a list or null")

    stmt = (
        select(TenantTemplateOverrideRow)
        .where(
            TenantTemplateOverrideRow.tenant_id == auth.tenant_id,
            TenantTemplateOverrideRow.artifact_type == artifact_type.lower(),
        )
        .limit(1)
    )
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is None:
        row = TenantTemplateOverrideRow(
            tenant_id=auth.tenant_id,
            artifact_type=artifact_type.lower(),
            enabled=bool(body.get("enabled", True)),
            replace_sections=bool(body.get("replace_sections", False)),
            override_sections=body.get("override_sections"),
            override_type_guidance=body.get("override_type_guidance"),
            override_domain_guidance=body.get("override_domain_guidance"),
            citation_convention=body.get("citation_convention"),
            updated_by=auth.user_id,
        )
        session.add(row)
    else:
        if "enabled" in body:
            row.enabled = bool(body["enabled"])
        if "replace_sections" in body:
            row.replace_sections = bool(body["replace_sections"])
        if "override_sections" in body:
            row.override_sections = body["override_sections"]
        if "override_type_guidance" in body:
            row.override_type_guidance = body["override_type_guidance"]
        if "override_domain_guidance" in body:
            row.override_domain_guidance = body["override_domain_guidance"]
        if "citation_convention" in body:
            row.citation_convention = body["citation_convention"]
        row.updated_by = auth.user_id
    await session.commit()

    invalidate_template_cache(
        tenant_id=auth.tenant_id, artifact_type=artifact_type.lower(),
    )
    await session.refresh(row)

    return {
        "id": row.id,
        "artifact_type": row.artifact_type,
        "enabled": row.enabled,
        "replace_sections": row.replace_sections,
        "override_sections": list(row.override_sections or [])
        if row.override_sections is not None else None,
        "override_type_guidance": row.override_type_guidance,
        "override_domain_guidance": row.override_domain_guidance,
        "citation_convention": row.citation_convention,
        "updated_at": row.updated_at,
    }


@router.delete("/admin/templates/overrides/{artifact_type}", status_code=204)
async def delete_template_override(
    artifact_type: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Remove the tenant override. Tenant reverts to the base template.

    Admin / owner only.
    """
    require_admin_role(auth)
    from cyrenza.models import TenantTemplateOverrideRow
    from cyrenza.tools.artifact_synthesis.template_resolver import (
        invalidate_template_cache,
    )

    stmt = (
        select(TenantTemplateOverrideRow)
        .where(
            TenantTemplateOverrideRow.tenant_id == auth.tenant_id,
            TenantTemplateOverrideRow.artifact_type == artifact_type.lower(),
        )
        .limit(1)
    )
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "Template override not found")

    await session.delete(row)
    await session.commit()

    invalidate_template_cache(
        tenant_id=auth.tenant_id, artifact_type=artifact_type.lower(),
    )


@router.get("/admin/templates/house-style")
async def get_tenant_house_style(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Return this tenant's FirmHouseStyleRow, or an empty skeleton if
    never set. Admin / owner only."""
    require_admin_role(auth)
    from cyrenza.models import FirmHouseStyleRow

    stmt = (
        select(FirmHouseStyleRow)
        .where(FirmHouseStyleRow.tenant_id == auth.tenant_id)
        .limit(1)
    )
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is None:
        return {
            "tenant_id": auth.tenant_id,
            "drafting_conventions": {},
            "boilerplate_disclaimers": {},
            "section_label_aliases": {},
            "preferred_heading_depth": 3,
            "preferred_voice": "third_person_formal",
            "configured": False,
        }
    return {
        "id": row.id,
        "tenant_id": row.tenant_id,
        "drafting_conventions": dict(row.drafting_conventions or {}),
        "boilerplate_disclaimers": dict(row.boilerplate_disclaimers or {}),
        "section_label_aliases": dict(row.section_label_aliases or {}),
        "preferred_heading_depth": row.preferred_heading_depth,
        "preferred_voice": row.preferred_voice,
        "updated_by": row.updated_by,
        "updated_at": row.updated_at,
        "configured": True,
    }


@router.put("/admin/templates/house-style")
async def put_tenant_house_style(
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Full replace of the tenant's FirmHouseStyleRow.

    Body fields are all optional — unspecified fields are cleared to
    their defaults (this is a PUT semantics, not PATCH).

    Admin / owner only. Cache invalidated on write.
    """
    require_admin_role(auth)
    from cyrenza.models import FirmHouseStyleRow
    from cyrenza.tools.artifact_synthesis.template_resolver import (
        invalidate_house_style_cache,
    )

    body = await request.json()
    for key in ("drafting_conventions", "boilerplate_disclaimers",
                "section_label_aliases"):
        if key in body and not isinstance(body[key], dict):
            raise HTTPException(422, f"{key} must be an object")

    stmt = (
        select(FirmHouseStyleRow)
        .where(FirmHouseStyleRow.tenant_id == auth.tenant_id)
        .limit(1)
    )
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is None:
        row = FirmHouseStyleRow(
            tenant_id=auth.tenant_id,
            drafting_conventions=body.get("drafting_conventions") or {},
            boilerplate_disclaimers=body.get("boilerplate_disclaimers") or {},
            section_label_aliases=body.get("section_label_aliases") or {},
            preferred_heading_depth=int(body.get("preferred_heading_depth", 3)),
            preferred_voice=str(body.get("preferred_voice", "third_person_formal")),
            updated_by=auth.user_id,
        )
        session.add(row)
    else:
        row.drafting_conventions = body.get("drafting_conventions") or {}
        row.boilerplate_disclaimers = body.get("boilerplate_disclaimers") or {}
        row.section_label_aliases = body.get("section_label_aliases") or {}
        row.preferred_heading_depth = int(body.get("preferred_heading_depth", 3))
        row.preferred_voice = str(body.get("preferred_voice", "third_person_formal"))
        row.updated_by = auth.user_id
    await session.commit()

    invalidate_house_style_cache(tenant_id=auth.tenant_id)
    await session.refresh(row)

    return {
        "id": row.id,
        "tenant_id": row.tenant_id,
        "drafting_conventions": dict(row.drafting_conventions or {}),
        "boilerplate_disclaimers": dict(row.boilerplate_disclaimers or {}),
        "section_label_aliases": dict(row.section_label_aliases or {}),
        "preferred_heading_depth": row.preferred_heading_depth,
        "preferred_voice": row.preferred_voice,
        "updated_at": row.updated_at,
    }
