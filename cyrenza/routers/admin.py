"""Admin endpoints — tenant management, quotas, agent health, reindex."""

from datetime import datetime, timezone

import sqlalchemy
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select, func

from cyrenza.agents.registry import AgentRegistry
from cyrenza.app_deps import get_current_user, get_session, AuthContext
from cyrenza.app_utils import require_admin

router = APIRouter(tags=["admin"])


@router.get("/admin/tenants")
async def admin_list_tenants(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_admin(auth)
    from cyrenza.models import TenantRow, UserRow, UsageEventRow

    stmt = select(TenantRow).order_by(TenantRow.created_at.desc()).limit(100)
    result = await session.execute(stmt)
    tenants = []

    for t in result.scalars().all():
        user_count = (await session.execute(
            select(func.count(UserRow.id)).where(UserRow.tenant_id == t.id)
        )).scalar() or 0

        month_start = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        token_sum = (await session.execute(
            select(func.coalesce(func.sum(UsageEventRow.total_tokens), 0))
            .where(UsageEventRow.tenant_id == t.id, UsageEventRow.created_at >= month_start)
        )).scalar() or 0

        tenants.append({
            "tenant_id": t.id,
            "name": t.name,
            "plan": t.plan,
            "is_active": t.is_active,
            "user_count": user_count,
            "tokens_this_month": token_sum,
            "created_at": t.created_at,
        })

    return tenants


@router.get("/admin/tenants/{tenant_id}/usage")
async def admin_tenant_usage(
    tenant_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_admin(auth)
    from cyrenza.billing.usage import get_usage_summary
    return await get_usage_summary(tenant_id=tenant_id, workspace_id=None, db=session)


@router.post("/admin/tenants/{tenant_id}/quota")
async def admin_set_quota(
    tenant_id: str,
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Set per-tenant quotas + Tranche 4/5 rate-limit overrides.

    Accepted body fields (all optional — only present fields update):
      * ``monthly_token_limit`` — LLM budget
      * ``upload_rpm_override`` — request-count cap, /vault/upload bucket
      * ``bulk_max_override`` — files per single bulk request
      * ``upload_bytes_per_min_override`` — Tranche 5 byte budget cap

    Set any override to ``null`` to revert to the system default.
    """
    require_admin(auth)
    from cyrenza.models import TenantQuotaRow

    body = await request.json()
    monthly_limit = body.get("monthly_token_limit", 10_000_000)

    existing = (await session.execute(
        sqlalchemy.select(TenantQuotaRow).where(TenantQuotaRow.tenant_id == tenant_id)
    )).scalar_one_or_none()

    if existing:
        existing.monthly_token_limit = monthly_limit
        if "upload_rpm_override" in body:
            existing.upload_rpm_override = body["upload_rpm_override"]
        if "bulk_max_override" in body:
            existing.bulk_max_override = body["bulk_max_override"]
        if "upload_bytes_per_min_override" in body:
            existing.upload_bytes_per_min_override = body[
                "upload_bytes_per_min_override"
            ]
    else:
        session.add(TenantQuotaRow(
            tenant_id=tenant_id,
            monthly_token_limit=monthly_limit,
            upload_rpm_override=body.get("upload_rpm_override"),
            bulk_max_override=body.get("bulk_max_override"),
            upload_bytes_per_min_override=body.get(
                "upload_bytes_per_min_override"
            ),
        ))
    await session.commit()
    return {
        "status": "updated",
        "monthly_token_limit": monthly_limit,
        "upload_rpm_override": body.get("upload_rpm_override"),
        "bulk_max_override": body.get("bulk_max_override"),
        "upload_bytes_per_min_override": body.get(
            "upload_bytes_per_min_override"
        ),
    }


@router.get("/admin/upload-budget")
async def admin_upload_byte_budget(
    user_id: str,
    tenant_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Return the current byte-budget headroom for a (user, tenant)
    pair on both axes. Used by support to debug 429 responses on
    /v1/vault/upload.

    The ``axis`` field on the 429 response identifies which limit was
    hit; this endpoint shows where each axis stands right now."""
    require_admin(auth)
    from cyrenza.vault.byte_budget import get_status
    status = await get_status(
        user_id=user_id, tenant_id=tenant_id, db=session,
    )
    return {
        "user_id": user_id,
        "tenant_id": tenant_id,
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
):
    """Admin escape hatch: clear a user's byte-budget window.

    Body: ``{"user_id": "<id>"}``. Use sparingly — it skips the
    sliding-window safety. Logged via the existing admin audit trail.
    """
    require_admin(auth)
    body = await request.json()
    user_id = body.get("user_id")
    if not user_id:
        raise HTTPException(400, "user_id is required")
    from cyrenza.vault.byte_budget import reset_user_window
    await reset_user_window(user_id=user_id)
    return {"status": "reset", "user_id": user_id}


@router.get("/admin/agents/health")
async def admin_agent_health(
    request_obj: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    require_admin(auth)
    from cyrenza.models import UsageEventRow

    registry: AgentRegistry = request_obj.app.state.agent_registry

    agents = []
    for agent in registry.list_all():
        usage_count = (await session.execute(
            select(func.count(UsageEventRow.id)).where(UsageEventRow.agent_id == agent.agent_id)
        )).scalar() or 0

        agents.append({
            "agent_id": agent.agent_id,
            "name": agent.name,
            "industry": agent.industry,
            "archetype": agent.archetype,
            "total_uses": usage_count,
            "status": agent.status,
        })

    return sorted(agents, key=lambda a: a["total_uses"], reverse=True)


@router.post("/admin/reindex")
async def admin_reindex(
    workspace_id: str | None = Query(None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Re-ingest all indexed documents with current chunking strategy."""
    if auth.role not in ("admin", "super_admin"):
        raise HTTPException(403, "Admin access required")

    from cyrenza.rag.reindex import reindex_all_documents
    summary = await reindex_all_documents(
        tenant_id=auth.tenant_id,
        db=session,
        workspace_id=workspace_id,
    )
    return summary


@router.post("/admin/reload-agents")
async def admin_reload_agents(
    request: Request,
    auth: AuthContext = Depends(get_current_user),
):
    """
    Reload all agent YAMLs from disk and recompute embedding matrix.

    This is the ONLY safe way to pick up agent YAML changes without a
    process restart. The reload is atomic: a brand-new registry is
    built off to the side, then swapped in all at once, so no in-flight
    request sees a torn state.

    Embeddings are recomputed against the new registry immediately
    after the swap. If the recompute fails (e.g., OpenAI quota), the
    retry loop in routing_pre_and_post takes over — routing falls
    back to deterministic while retries happen in the background.

    Requires `admin` or `super_admin` role. Returns the new agent count,
    the routing_version hash, and the embedding status.
    """
    if auth.role not in ("admin", "super_admin"):
        raise HTTPException(403, "Admin access required")

    registry: AgentRegistry = request.app.state.agent_registry

    # Step 1: atomic YAML reload
    loaded, errors = registry.reload()

    # Step 2: recompute embeddings against the new agent set
    try:
        from cyrenza.agents.router import compute_agent_embeddings, get_routing_version
        from cyrenza.agents.routing_pre_and_post import is_embeddings_ready
        from cyrenza.rag.embeddings import embed_batch

        compute_agent_embeddings(registry, embed_fn=embed_batch)
        embeddings_ready = is_embeddings_ready()
        routing_version = get_routing_version()
    except Exception as e:
        embeddings_ready = False
        routing_version = ""
        # Don't fail the reload call over embedding issues — the retry
        # loop will pick it up. Just report it.
        return {
            "status": "reloaded_with_embedding_failure",
            "loaded": loaded,
            "errors": errors,
            "embeddings_ready": False,
            "embedding_error": str(e)[:300],
        }

    return {
        "status": "reloaded",
        "loaded": loaded,
        "errors": errors,
        "embeddings_ready": embeddings_ready,
        "routing_version": routing_version[:12],  # short hash for display
    }


# ===========================================================================
# Per-tenant feature flags
# ===========================================================================


def _require_admin_role(auth: AuthContext) -> None:
    """Gate for admin-only endpoints in this router."""
    if auth.role not in ("admin", "owner"):
        raise HTTPException(
            403,
            "Only tenant admins or the owner can manage this resource",
        )


@router.get("/admin/flags")
async def list_tenant_flags(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List all per-tenant flag overrides for the caller's tenant.

    Admin / owner only. Returns the raw rows — read-only view that the
    frontend renders into the Learning / Settings admin screen.
    """
    _require_admin_role(auth)
    from cyrenza.models import TenantFeatureFlagRow

    stmt = (
        select(TenantFeatureFlagRow)
        .where(TenantFeatureFlagRow.tenant_id == auth.tenant_id)
        .order_by(TenantFeatureFlagRow.flag_name.asc())
    )
    rows = list((await session.execute(stmt)).scalars().all())
    return {
        "flags": [
            {
                "id": r.id,
                "flag_name": r.flag_name,
                "enabled": r.enabled,
                "scoped_agent_ids": list(r.scoped_agent_ids or []),
                "updated_by": r.updated_by,
                "updated_at": r.updated_at,
            }
            for r in rows
        ],
        "count": len(rows),
    }


@router.post("/admin/flags/{flag_name}")
async def upsert_tenant_flag(
    flag_name: str,
    request: Request,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Enable / disable a flag for the caller's tenant. Optionally scope
    to a subset of agent ids.

    Body:
      {
        "enabled": true,
        "scoped_agent_ids": ["finance-agent", "legal-agent"]
      }

    Admin / owner only. Cache is invalidated on write so the next
    request sees the new value within ~1s.
    """
    _require_admin_role(auth)
    from cyrenza.models import TenantFeatureFlagRow
    from cyrenza.feature_flags import invalidate_flag_cache

    body = await request.json()
    enabled = bool(body.get("enabled", True))
    scoped = body.get("scoped_agent_ids") or []
    if not isinstance(scoped, list):
        raise HTTPException(422, "scoped_agent_ids must be a list of strings")
    scoped = [str(a).strip() for a in scoped if str(a).strip()]

    stmt = (
        select(TenantFeatureFlagRow)
        .where(
            TenantFeatureFlagRow.tenant_id == auth.tenant_id,
            TenantFeatureFlagRow.flag_name == flag_name,
        )
        .limit(1)
    )
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is None:
        row = TenantFeatureFlagRow(
            tenant_id=auth.tenant_id,
            flag_name=flag_name,
            enabled=enabled,
            scoped_agent_ids=scoped,
            updated_by=auth.user_id,
        )
        session.add(row)
    else:
        row.enabled = enabled
        row.scoped_agent_ids = scoped
        row.updated_by = auth.user_id
    await session.commit()

    invalidate_flag_cache(tenant_id=auth.tenant_id, flag_name=flag_name)
    # Fetch fresh values (server-side defaults like `updated_at` may not be
    # populated until after a refresh, especially on sqlite test DBs).
    await session.refresh(row)

    return {
        "id": row.id,
        "flag_name": row.flag_name,
        "enabled": row.enabled,
        "scoped_agent_ids": list(row.scoped_agent_ids or []),
        "updated_at": row.updated_at,
    }


@router.delete("/admin/flags/{flag_name}", status_code=204)
async def delete_tenant_flag(
    flag_name: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Remove the tenant override. Tenant reverts to the global default.

    Admin / owner only.
    """
    _require_admin_role(auth)
    from cyrenza.models import TenantFeatureFlagRow
    from cyrenza.feature_flags import invalidate_flag_cache

    stmt = (
        select(TenantFeatureFlagRow)
        .where(
            TenantFeatureFlagRow.tenant_id == auth.tenant_id,
            TenantFeatureFlagRow.flag_name == flag_name,
        )
        .limit(1)
    )
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "Flag override not found")

    await session.delete(row)
    await session.commit()

    invalidate_flag_cache(tenant_id=auth.tenant_id, flag_name=flag_name)


# ===========================================================================
# Phase 7 Stage 4 — Per-tenant template overrides + firm house style
# ===========================================================================


@router.get("/admin/templates/overrides")
async def list_template_overrides(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List this tenant's template overrides.

    Admin / owner only. Read-only view for the admin UI.
    """
    _require_admin_role(auth)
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
    _require_admin_role(auth)
    from cyrenza.models import TenantTemplateOverrideRow
    from cyrenza.tools.artifact_synthesis.template_resolver import (
        invalidate_template_cache,
    )

    body = await request.json()
    # Validate shapes up-front so we fail fast with clear errors.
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
    _require_admin_role(auth)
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
    _require_admin_role(auth)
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
    _require_admin_role(auth)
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


# ===========================================================================
# Phase 7 Tranche 3 M7 — Ingestion dead-letter queue + manual retry
# ===========================================================================


@router.get("/admin/vault/ingestion-dlq")
async def list_ingestion_dlq(
    limit: int = 50,
    cursor: str | None = None,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List terminal-failure ingestion rows for the caller's tenant.

    Admin / owner only. Returns rows where ``status='dead_letter'``
    (exhausted max_attempts OR hit a hard failure like VaultReadError).
    Cursor is the last row's id from the previous page.
    """
    _require_admin_role(auth)
    from cyrenza.models import PendingIngestionRow

    limit = max(1, min(limit, 200))
    stmt = select(PendingIngestionRow).where(
        PendingIngestionRow.tenant_id == auth.tenant_id,
        PendingIngestionRow.status == "dead_letter",
    ).order_by(PendingIngestionRow.updated_at.desc()).limit(limit + 1)
    if cursor:
        stmt = stmt.where(PendingIngestionRow.id < cursor)

    rows = list((await session.execute(stmt)).scalars().all())
    has_more = len(rows) > limit
    rows = rows[:limit]

    return {
        "count": len(rows),
        "has_more": has_more,
        "next_cursor": rows[-1].id if has_more and rows else None,
        "items": [
            {
                "pending_id": r.id,
                "file_id": r.file_id,
                "filename": r.filename,
                "document_type": r.document_type,
                "attempts": r.attempts,
                "retry_count": r.retry_count,
                "last_error": r.last_error,
                "started_at": r.started_at,
                "completed_at": r.completed_at,
                "updated_at": r.updated_at,
            }
            for r in rows
        ],
    }


@router.post("/admin/vault/ingestion-retry/{pending_id}")
async def retry_ingestion(
    pending_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Manually re-queue a dead-letter ingestion row.

    Admin / owner only. Resets ``attempts``, ``retry_count``,
    ``next_retry_at``, and flips the row back to ``status='pending'``.
    Fires the background ingestion task immediately; if the
    underlying problem persists the row will drop back to
    ``dead_letter`` after ``max_attempts``.
    """
    _require_admin_role(auth)
    from cyrenza.models import PendingIngestionRow

    row = await session.get(PendingIngestionRow, pending_id)
    if row is None or row.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Ingestion row not found")
    if row.status != "dead_letter":
        raise HTTPException(
            409,
            f"Ingestion row is in status={row.status!r}; only "
            "'dead_letter' rows can be retried from this endpoint.",
        )
    row.status = "pending"
    row.attempts = 0
    row.retry_count = 0
    row.next_retry_at = None
    row.last_error = None
    row.last_error_detail = None
    row.completed_at = None
    await session.commit()

    import asyncio
    from cyrenza.vault.ingestion_task import ingest_vault_file
    asyncio.create_task(ingest_vault_file(pending_id=pending_id))

    return {"pending_id": pending_id, "status": "pending"}


# ===========================================================================
# Phase 7 Tranche 2 H9 — Per-tenant embedding budget
# ===========================================================================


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
    _require_admin_role(auth)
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
