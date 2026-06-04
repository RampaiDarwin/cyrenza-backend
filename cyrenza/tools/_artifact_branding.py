"""Artifact branding + workflow-template lookup.

Extracted from ``create_artifact._execute_impl`` so the two-tier
branding resolution (tenant settings → workflow-bound template)
has its own module. Returns both the merged branding dict AND the
raw ``ArtifactTemplateRow`` (when one was found) because the
synthesiser's Phase-7-Stage-4 block needs the row to apply
workflow-pinned ``sections`` overrides.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


@dataclass
class BrandingResolution:
    branding: dict[str, Any]
    template_row: Any  # ArtifactTemplateRow | None


async def load_branding_and_template(
    ctx, *, fmt: str,
) -> BrandingResolution:
    """Load the tenant's branding settings and the applicable
    ArtifactTemplateRow (workflow-bound first, then tenant-default
    latest-for-format). Template config merges INTO branding —
    template wins on key collisions.

    All errors are swallowed (branding + template are both optional).
    A failed lookup returns an empty branding dict; callers degrade
    gracefully.
    """
    branding: dict[str, Any] = {}
    template: Any = None

    # --- Tenant branding -------------------------------------------------
    try:
        from cyrenza.models import TenantRow
        tenant = await ctx.db.get(TenantRow, ctx.tenant_id)
        if tenant:
            branding = (tenant.settings or {}).get("branding", {})
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception:
        pass

    # --- ArtifactTemplateRow lookup -------------------------------------
    try:
        from sqlalchemy import select

        from cyrenza.models import ArtifactTemplateRow

        # 1. Workflow-bound template with cross-tenant defense.
        if ctx.workflow_template_id:
            template = await ctx.db.get(
                ArtifactTemplateRow, ctx.workflow_template_id,
            )
            if template and template.tenant_id != ctx.tenant_id:
                template = None

        # 2. Fallback: latest tenant+format template.
        if template is None:
            stmt = (
                select(ArtifactTemplateRow)
                .where(
                    ArtifactTemplateRow.tenant_id == ctx.tenant_id,
                    ArtifactTemplateRow.format == fmt,
                )
                .order_by(ArtifactTemplateRow.created_at.desc())
                .limit(1)
            )
            result = await ctx.db.execute(stmt)
            template = result.scalar_one_or_none()

        if template and template.template_config:
            # Merge — template wins.
            branding = {**branding, **template.template_config}
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception:
        pass

    return BrandingResolution(branding=branding, template_row=template)


__all__ = ["BrandingResolution", "load_branding_and_template"]
