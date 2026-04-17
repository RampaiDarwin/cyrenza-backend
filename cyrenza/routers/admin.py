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


@router.get("/admin/spend/daily")
async def admin_daily_spend(
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Return the calling tenant's rolling-24h LLM-spend status (Phase A5).

    Surfaces ``spend_usd``, ``limit_usd``, ``pct_used``, warn/exceeded
    flags, and whether the limit is the global default or a per-tenant
    override. Operators dashboard this to see runaway loops before
    users complain.
    """
    _require_admin_role(auth)
    from cyrenza.billing.usage import compute_daily_spend_status
    status = await compute_daily_spend_status(auth.tenant_id, session)
    return {
        "tenant_id": status.tenant_id,
        "spend_usd": status.spend_usd,
        "limit_usd": status.limit_usd,
        "pct_used": status.pct_used,
        "warn": status.warn,
        "exceeded": status.exceeded,
        "limit_source": status.limit_source,
        "window_seconds": status.window_seconds,
    }


class _SpendLimitPayload:
    """Pydantic is imported locally everywhere else in this file — mirror
    that pattern to avoid pulling imports to the top."""

    # This class intentionally left empty — we define the Pydantic model
    # inline in the PATCH handler to match the style used elsewhere in
    # this router (see patch_firm_knowledge_settings for the pattern).


@router.patch("/admin/tenants/{tenant_id}/spend-limit")
async def admin_set_tenant_spend_limit(
    tenant_id: str,
    payload: dict,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Set (or clear) a tenant's per-tenant daily spend limit (Phase A5).

    Body: ``{"daily_spend_usd_limit": 100.0}`` to override, or
    ``{"daily_spend_usd_limit": null}`` to revert to the global default.

    Tenant-scoped — an admin can only patch their own tenant. Values
    <= 0 disable the gate entirely (operator knows what they're doing).
    """
    _require_admin_role(auth)
    if tenant_id != auth.tenant_id:
        raise HTTPException(403, "Admins can only patch their own tenant")

    from cyrenza.models import TenantQuotaRow

    raw = payload.get("daily_spend_usd_limit", "__missing__")
    if raw == "__missing__":
        raise HTTPException(
            400, "Missing required field: daily_spend_usd_limit",
        )
    new_limit = None if raw is None else float(raw)

    stmt = select(TenantQuotaRow).where(TenantQuotaRow.tenant_id == tenant_id)
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is None:
        # Auto-create a quota row so the operator doesn't need to
        # call the quota PUT first just to set a spend limit.
        row = TenantQuotaRow(tenant_id=tenant_id)
        session.add(row)
        await session.flush()

    row.daily_spend_usd_limit = new_limit
    await session.commit()

    return {
        "tenant_id": tenant_id,
        "daily_spend_usd_limit": new_limit,
        "applied": True,
    }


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


# ===========================================================================
# Debug trace — end-to-end request timeline (Phase A2)
# ===========================================================================
#
# Given a stream_id (always present in every SSE event payload sent to the
# client) or a message_id (what operators get from user complaints), return
# the full lifecycle of one turn: the routing decision, the user + assistant
# messages, every tool invocation, every artifact, every LLM usage event.
#
# Admin-gated and tenant-scoped. This is the single screen operators look at
# when a user says "something weird happened at 2:17pm" — no grepping logs.


# Bound the time window we search forward from a routing decision for related
# rows. A turn almost always completes within a minute; five minutes is
# generous cover for long artifact synthesis + reviewer retries.
_TRACE_WINDOW_SECONDS = 300


async def _assemble_trace(
    *,
    tenant_id: str,
    routing_row,
    message_ids: list[str],
    conversation_id: str | None,
    session,
) -> dict:
    """Stitch the timeline rows together into a single payload.

    ``routing_row`` is the anchor. ``message_ids`` is the set of
    MessageRow ids we attribute to the turn (pre-filtered to this
    tenant). Downstream rows are filtered by ``message_id`` where the
    column exists and by ``conversation_id`` where it does not.
    """
    from cyrenza.models import (
        ArtifactRow,
        MessageRow,
        ToolInvocationAuditRow,
        UsageEventRow,
    )

    gaps: list[str] = []

    # Messages ----------------------------------------------------------------
    messages_out: list[dict] = []
    if message_ids:
        msg_stmt = (
            select(MessageRow)
            .where(
                MessageRow.tenant_id == tenant_id,
                MessageRow.id.in_(message_ids),
            )
            .order_by(MessageRow.created_at.asc())
        )
        for m in (await session.execute(msg_stmt)).scalars().all():
            content = m.content or ""
            messages_out.append({
                "message_id": m.id,
                "conversation_id": m.conversation_id,
                "role": m.role,
                "agent_id": m.agent_id,
                "model": m.model,
                "content_preview": content[:500],
                "content_length": len(content),
                "stop_reason": m.stop_reason,
                "token_count": m.token_count,
                "thinking_tokens": m.thinking_tokens,
                "tool_call_count": len(m.tool_calls or []),
                "tool_result_count": len(m.tool_results or []),
                "sequence": m.sequence,
                "created_at": m.created_at,
            })

    # Tool invocations --------------------------------------------------------
    tool_invocations_out: list[dict] = []
    if message_ids:
        tool_stmt = (
            select(ToolInvocationAuditRow)
            .where(
                ToolInvocationAuditRow.tenant_id == tenant_id,
                ToolInvocationAuditRow.message_id.in_(message_ids),
            )
            .order_by(ToolInvocationAuditRow.created_at.asc())
        )
        for t in (await session.execute(tool_stmt)).scalars().all():
            tool_invocations_out.append({
                "tool_audit_id": t.id,
                "tool_name": t.tool_name,
                "agent_id": t.agent_id,
                "message_id": t.message_id,
                "duration_ms": t.duration_ms,
                "outcome": t.outcome,
                "error": t.error,
                "input_summary": t.input_summary or {},
                "created_at": t.created_at,
            })
    elif conversation_id is not None:
        gaps.append(
            "No message_ids resolved for this turn; tool_invocation_audit "
            "is keyed by message_id. Tool invocations not included."
        )

    # Artifacts ---------------------------------------------------------------
    artifacts_out: list[dict] = []
    if message_ids:
        art_stmt = (
            select(ArtifactRow)
            .where(
                ArtifactRow.tenant_id == tenant_id,
                ArtifactRow.message_id.in_(message_ids),
            )
            .order_by(ArtifactRow.created_at.asc())
        )
        for a in (await session.execute(art_stmt)).scalars().all():
            artifacts_out.append({
                "artifact_id": a.id,
                "title": a.title,
                "format": a.format,
                "artifact_type": a.artifact_type,
                "audience": a.audience,
                "size_bytes": a.size_bytes,
                "quality_score": a.quality_score,
                "synthesis_model": a.synthesis_model,
                "synthesis_input_tokens": a.synthesis_input_tokens,
                "synthesis_output_tokens": a.synthesis_output_tokens,
                "review_status": a.review_status,
                "review_issues": a.review_issues or [],
                "review_retry_count": a.review_retry_count,
                "reviewed_at": a.reviewed_at,
                "reviewed_by": a.reviewed_by,
                "message_id": a.message_id,
                "created_at": a.created_at,
            })

    # Usage events (LLM calls) ------------------------------------------------
    # UsageEventRow has no message_id column; bound by conversation_id +
    # a time window anchored on the routing decision.
    usage_events_out: list[dict] = []
    if conversation_id:
        from datetime import timedelta as _timedelta
        window_end = routing_row.created_at + _timedelta(seconds=_TRACE_WINDOW_SECONDS)
        usage_stmt = (
            select(UsageEventRow)
            .where(
                UsageEventRow.tenant_id == tenant_id,
                UsageEventRow.conversation_id == conversation_id,
                UsageEventRow.created_at >= routing_row.created_at,
                UsageEventRow.created_at <= window_end,
            )
            .order_by(UsageEventRow.created_at.asc())
        )
        for u in (await session.execute(usage_stmt)).scalars().all():
            usage_events_out.append({
                "usage_event_id": u.id,
                "event_type": u.event_type,
                "agent_id": u.agent_id,
                "model_id": u.model_id,
                "input_tokens": u.input_tokens,
                "output_tokens": u.output_tokens,
                "total_tokens": u.total_tokens,
                "cost_usd": u.cost_usd,
                "created_at": u.created_at,
            })
    else:
        gaps.append(
            "No conversation_id on routing row; usage_events not included."
        )

    # Cost summary ------------------------------------------------------------
    cost_summary = {
        "total_input_tokens": sum(u["input_tokens"] for u in usage_events_out),
        "total_output_tokens": sum(u["output_tokens"] for u in usage_events_out),
        "total_tokens": sum(u["total_tokens"] for u in usage_events_out),
        "total_cost_usd": round(
            sum(u["cost_usd"] for u in usage_events_out), 6,
        ),
        "llm_call_count": len(usage_events_out),
        "models_used": sorted({
            u["model_id"] for u in usage_events_out if u["model_id"]
        }),
    }

    # Routing summary ---------------------------------------------------------
    routing_summary = {
        "routing_audit_id": routing_row.id,
        "stream_id": routing_row.stream_id,
        "selected_agent_id": routing_row.selected_agent_id,
        "routing_source": routing_row.routing_source,
        "routing_confidence": routing_row.routing_confidence,
        "confidence_tier": routing_row.confidence_tier,
        "routing_latency_ms": routing_row.routing_latency_ms,
        "message_preview": routing_row.message_preview,
        "message_length": routing_row.message_length,
        "workspace_industry": routing_row.workspace_industry,
        "attachment_industry_hint": routing_row.attachment_industry_hint,
        "routing_version": routing_row.routing_version,
        "candidates": routing_row.candidates or [],
        "phase_latencies_ms": routing_row.phase_latencies_ms or {},
        "thresholds_snapshot": routing_row.thresholds_snapshot or {},
        "was_overridden": routing_row.was_overridden,
        "created_at": routing_row.created_at,
    }

    return {
        "stream_id": routing_row.stream_id,
        "tenant_id": routing_row.tenant_id,
        "user_id": routing_row.user_id,
        "workspace_id": routing_row.workspace_id,
        "conversation_id": conversation_id,
        "anchor_at": routing_row.created_at,
        "routing": routing_summary,
        "messages": messages_out,
        "tool_invocations": tool_invocations_out,
        "artifacts": artifacts_out,
        "usage_events": usage_events_out,
        "cost_summary": cost_summary,
        "gaps": gaps,
    }


async def _resolve_message_ids_from_conversation(
    *,
    tenant_id: str,
    conversation_id: str,
    anchor_at: datetime,
    session,
) -> list[str]:
    """Pull message_ids attributed to the same turn as the routing decision.

    Messages created between the routing decision and the end of the
    trace window (5 min) belong to this turn. In practice the user's
    message is created just before routing (so we also look back a few
    seconds) and every assistant message falls inside the window.
    """
    from datetime import timedelta as _timedelta
    from cyrenza.models import MessageRow

    lookback_start = anchor_at - _timedelta(seconds=10)
    lookback_end = anchor_at + _timedelta(seconds=_TRACE_WINDOW_SECONDS)
    stmt = (
        select(MessageRow.id)
        .where(
            MessageRow.tenant_id == tenant_id,
            MessageRow.conversation_id == conversation_id,
            MessageRow.created_at >= lookback_start,
            MessageRow.created_at <= lookback_end,
        )
        .order_by(MessageRow.created_at.asc())
    )
    return [r[0] for r in (await session.execute(stmt)).all()]


@router.get("/admin/debug/trace/{stream_id}")
async def admin_debug_trace_by_stream(
    stream_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Return the full end-to-end timeline for a single SSE stream.

    Entry point: the ``stream_id`` present in every SSE event payload.
    The frontend should expose this id in bug reports and error toasts.

    Tenant-scoped — admin / owner role sees traces for their own tenant
    only. Returns 404 if the stream_id does not exist in this tenant's
    routing_decisions table.
    """
    _require_admin_role(auth)

    from cyrenza.models import RoutingDecisionRow

    stmt = (
        select(RoutingDecisionRow)
        .where(
            RoutingDecisionRow.stream_id == stream_id,
            RoutingDecisionRow.tenant_id == auth.tenant_id,
        )
        .order_by(RoutingDecisionRow.created_at.asc())
    )
    routing_row = (await session.execute(stmt)).scalar_one_or_none()
    if routing_row is None:
        raise HTTPException(
            404,
            f"No routing decision found for stream_id={stream_id} in this tenant",
        )

    message_ids: list[str] = []
    if routing_row.conversation_id:
        message_ids = await _resolve_message_ids_from_conversation(
            tenant_id=auth.tenant_id,
            conversation_id=routing_row.conversation_id,
            anchor_at=routing_row.created_at,
            session=session,
        )

    return await _assemble_trace(
        tenant_id=auth.tenant_id,
        routing_row=routing_row,
        message_ids=message_ids,
        conversation_id=routing_row.conversation_id,
        session=session,
    )


@router.get("/admin/debug/trace/by-request/{request_id}")
async def admin_debug_trace_by_request(
    request_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Return the trace for an HTTP request_id.

    The ASGI middleware returns ``x-request-id`` in every response
    header. Users copy it from an error toast or support interaction;
    operators paste it here to reach the same timeline as the
    stream_id / message_id paths.

    Rows written before migration 031 do not have ``request_id``
    populated; looking up by request_id only resolves turns that ran
    after the column was added. In that case this returns 404 and the
    operator should fall back to the ``by-message`` or stream_id path.
    """
    _require_admin_role(auth)

    from cyrenza.models import RoutingDecisionRow

    stmt = (
        select(RoutingDecisionRow)
        .where(
            RoutingDecisionRow.request_id == request_id,
            RoutingDecisionRow.tenant_id == auth.tenant_id,
        )
        .order_by(RoutingDecisionRow.created_at.asc())
    )
    routing_row = (await session.execute(stmt)).scalar_one_or_none()
    if routing_row is None:
        raise HTTPException(
            404,
            f"No routing decision found for request_id={request_id} in "
            "this tenant (pre-migration-031 rows lack request_id; try "
            "the by-message or stream_id path)",
        )

    message_ids: list[str] = []
    if routing_row.conversation_id:
        message_ids = await _resolve_message_ids_from_conversation(
            tenant_id=auth.tenant_id,
            conversation_id=routing_row.conversation_id,
            anchor_at=routing_row.created_at,
            session=session,
        )

    return await _assemble_trace(
        tenant_id=auth.tenant_id,
        routing_row=routing_row,
        message_ids=message_ids,
        conversation_id=routing_row.conversation_id,
        session=session,
    )


@router.get("/admin/debug/trace/by-message/{message_id}")
async def admin_debug_trace_by_message(
    message_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Return the same trace payload keyed on a message_id instead.

    Operators usually receive a ``message_id`` from user complaints
    ("the answer to this message was wrong") without the accompanying
    stream_id. This resolves the routing decision via conversation_id +
    timestamp proximity, then assembles the same timeline as the
    stream_id path. 404 if the message does not belong to the caller's
    tenant.
    """
    _require_admin_role(auth)

    from cyrenza.models import MessageRow, RoutingDecisionRow

    msg_stmt = select(MessageRow).where(
        MessageRow.id == message_id,
        MessageRow.tenant_id == auth.tenant_id,
    )
    msg = (await session.execute(msg_stmt)).scalar_one_or_none()
    if msg is None:
        raise HTTPException(
            404,
            f"No message found for message_id={message_id} in this tenant",
        )

    # Find the most recent routing decision in this conversation at or
    # before the message's timestamp — that's the routing that produced
    # the turn this message belongs to.
    routing_stmt = (
        select(RoutingDecisionRow)
        .where(
            RoutingDecisionRow.tenant_id == auth.tenant_id,
            RoutingDecisionRow.conversation_id == msg.conversation_id,
            RoutingDecisionRow.created_at <= msg.created_at,
        )
        .order_by(RoutingDecisionRow.created_at.desc())
        .limit(1)
    )
    routing_row = (await session.execute(routing_stmt)).scalar_one_or_none()
    if routing_row is None:
        raise HTTPException(
            404,
            f"No routing decision precedes message_id={message_id} in "
            f"conversation {msg.conversation_id}",
        )

    message_ids = await _resolve_message_ids_from_conversation(
        tenant_id=auth.tenant_id,
        conversation_id=msg.conversation_id,
        anchor_at=routing_row.created_at,
        session=session,
    )

    return await _assemble_trace(
        tenant_id=auth.tenant_id,
        routing_row=routing_row,
        message_ids=message_ids,
        conversation_id=msg.conversation_id,
        session=session,
    )


# =============================================================================
# Phase B — observability dashboards.
#
# Four aggregation endpoints under /admin/metrics/* that turn the raw
# signal (tool_invocation_audit, usage_events, watcher_firings,
# failure_rate_daily) into operator-readable JSON. The backing helpers
# live in cyrenza.observability.rollups — kept out of the router so the
# scheduler's rollup job can reuse them.
# =============================================================================


@router.get("/admin/metrics/failure-rates")
async def admin_metrics_failure_rates(
    window: str = Query("24h", pattern="^(24h|7d)$"),
    tenant_id: str | None = Query(None),
    agent_id: str | None = Query(None),
    tool_name: str | None = Query(None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Per-(tenant, agent, tool) failure rate. Answers B1."""
    require_admin(auth)
    from dataclasses import asdict
    from cyrenza.observability.rollups import compute_failure_rates

    response = await compute_failure_rates(
        session,
        tenant_id=tenant_id,
        agent_id=agent_id,
        tool_name=tool_name,
        window=window,  # type: ignore[arg-type]
    )
    return {
        "window": response.window,
        "generated_at": response.generated_at,
        "rows": [asdict(r) for r in response.rows],
    }


@router.get("/admin/metrics/cost")
async def admin_metrics_cost(
    tenant_id: str | None = Query(None),
    days: int = Query(30, ge=1, le=365),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Per-tenant daily cost rollup with model breakdown. Answers B2.

    Omit ``tenant_id`` for the all-tenants view.
    """
    require_admin(auth)
    from dataclasses import asdict
    from cyrenza.observability.rollups import compute_cost_rollup

    rollups = await compute_cost_rollup(
        session, tenant_id=tenant_id, days=days,
    )
    return {"days": days, "rows": [asdict(r) for r in rollups]}


@router.get("/admin/metrics/watchers")
async def admin_metrics_watchers(
    tenant_id: str | None = Query(None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Per-watcher firing audit. Flags watchers firing > 10x/7d as hot
    tuning candidates. Answers B4."""
    require_admin(auth)
    from dataclasses import asdict
    from cyrenza.observability.rollups import compute_watcher_audit

    rows = await compute_watcher_audit(session, tenant_id=tenant_id)
    return {"rows": [asdict(r) for r in rows]}


@router.get("/admin/metrics/overview")
async def admin_metrics_overview(
    tenant_id: str | None = Query(None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """One-screen tenant-health summary. Phase B exit criteria:
    **which tenants are happy, what they cost, what regressed.**"""
    require_admin(auth)
    from dataclasses import asdict
    from cyrenza.observability.rollups import compute_tenant_overview

    rows = await compute_tenant_overview(session, tenant_id=tenant_id)
    return {"rows": [asdict(r) for r in rows]}


# =============================================================================
# Phase B3 — agent behavioural drift.
# =============================================================================


@router.get("/admin/metrics/drift")
async def admin_metrics_drift(
    active_only: bool = Query(True),
    agent_id: str | None = Query(None),
    severity: str | None = Query(None, pattern="^(warning|critical)$"),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List drift alerts. Default: only unacknowledged ones."""
    require_admin(auth)
    from sqlalchemy import select
    from cyrenza.models import AgentBehaviorDriftAlertRow

    stmt = select(AgentBehaviorDriftAlertRow).order_by(
        AgentBehaviorDriftAlertRow.detected_at.desc(),
    )
    if active_only:
        stmt = stmt.where(AgentBehaviorDriftAlertRow.acknowledged_at.is_(None))
    if agent_id:
        stmt = stmt.where(AgentBehaviorDriftAlertRow.agent_id == agent_id)
    if severity:
        stmt = stmt.where(AgentBehaviorDriftAlertRow.severity == severity)

    rows = (await session.execute(stmt)).scalars().all()
    return {
        "rows": [
            {
                "id": r.id,
                "agent_id": r.agent_id,
                "tenant_id": r.tenant_id,
                "metric_name": r.metric_name,
                "baseline_value": r.baseline_value,
                "current_value": r.current_value,
                "delta_pct": r.delta_pct,
                "severity": r.severity,
                "detected_at": r.detected_at,
                "updated_at": r.updated_at,
                "acknowledged_at": r.acknowledged_at,
                "acknowledged_by": r.acknowledged_by,
            }
            for r in rows
        ],
    }


@router.post("/admin/metrics/drift/{alert_id}/ack")
async def admin_metrics_drift_ack(
    alert_id: str,
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """Acknowledge a drift alert. Dashboards hide ack'd alerts by
    default (``?active_only=true`` on the list endpoint)."""
    require_admin(auth)
    from cyrenza.observability.drift import acknowledge_alert

    ok = await acknowledge_alert(session, alert_id=alert_id, user_id=auth.user_id)
    if not ok:
        raise HTTPException(404, f"No active drift alert with id={alert_id}")
    return {"ok": True, "alert_id": alert_id}


@router.get("/admin/review-rollup/{tenant_id}")
async def admin_review_rollup(
    tenant_id: str,
    limit: int = Query(12, ge=1, le=52),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """T12.P6 — read the persisted weekly reviewer rollups for a
    tenant. Dashboards chart pass rate + failure-class distribution
    over time so a reviewer regression is visible immediately.

    ``limit`` caps the number of windows returned (most recent
    first); default 12 weeks ≈ one quarter.
    """
    require_admin(auth)
    from cyrenza.models import ArtifactReviewRollupRow

    stmt = (
        select(ArtifactReviewRollupRow)
        .where(ArtifactReviewRollupRow.tenant_id == tenant_id)
        .order_by(ArtifactReviewRollupRow.window_start.desc())
        .limit(limit)
    )
    rows = (await session.execute(stmt)).scalars().all()
    return {
        "tenant_id": tenant_id,
        "rows": [
            {
                "id": r.id,
                "reviewer_model": r.reviewer_model,
                "window_start": r.window_start,
                "window_end": r.window_end,
                "total_reviews": r.total_reviews,
                "passed_count": r.passed_count,
                "failed_count": r.failed_count,
                "not_reviewed_count": r.not_reviewed_count,
                "blocking_issues": r.blocking_issues,
                "major_issues": r.major_issues,
                "minor_issues": r.minor_issues,
                "failure_class_distribution": (
                    r.failure_class_distribution or {}
                ),
            }
            for r in rows
        ],
    }


@router.get("/admin/metrics/drift/baselines")
async def admin_metrics_drift_baselines(
    agent_id: str | None = Query(None),
    auth: AuthContext = Depends(get_current_user),
    session=Depends(get_session),
):
    """List per-agent baselines — useful for tuning thresholds and
    for confirming the weekly recompute job ran."""
    require_admin(auth)
    from sqlalchemy import select
    from cyrenza.models import AgentBehaviorBaselineRow

    stmt = select(AgentBehaviorBaselineRow)
    if agent_id:
        stmt = stmt.where(AgentBehaviorBaselineRow.agent_id == agent_id)
    stmt = stmt.order_by(AgentBehaviorBaselineRow.agent_id)
    rows = (await session.execute(stmt)).scalars().all()
    return {
        "rows": [
            {
                "agent_id": r.agent_id,
                "tool_mix": r.tool_mix_json,
                "failure_rate_pct": r.failure_rate_pct,
                "artifact_success_rate_pct": r.artifact_success_rate_pct,
                "sample_size": r.sample_size,
                "window_days": r.window_days,
                "computed_at": r.computed_at,
            }
            for r in rows
        ],
    }
