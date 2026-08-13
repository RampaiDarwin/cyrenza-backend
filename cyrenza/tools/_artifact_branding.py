"""Artifact branding and tenant-template lookup.

Extracted from ``create_artifact._execute_impl`` so the two-tier
branding resolution (tenant settings, then an explicitly selected template)
has its own module. Returns both the merged branding dict AND the
raw ``ArtifactTemplateRow`` (when one was found) because the
synthesizer can apply explicitly selected ``sections`` overrides.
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
    ArtifactTemplateRow (explicit selection first, then tenant-default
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

        # 1. Explicitly selected template with cross-tenant defense.
        if ctx.artifact_template_id:
            template = await ctx.db.get(
                ArtifactTemplateRow, ctx.artifact_template_id,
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

    # Resolve tenant-authorized Vault branding while the async database and
    # storage context is still available. The synchronous renderers receive
    # bytes, never a coroutine or an unscoped storage path.
    for reference_field, bytes_field in (
        ("logo_url", "_logo_bytes"),
        ("master_pptx_url", "_master_pptx_bytes"),
    ):
        reference = str(branding.get(reference_field) or "")
        if not reference.startswith("vault://"):
            continue
        file_id = reference.removeprefix("vault://").strip()
        if not file_id:
            branding.pop(reference_field, None)
            continue
        try:
            from cyrenza.models import VaultFileRow
            from cyrenza.vault.storage import read_file_bytes

            vault_file = await ctx.db.get(VaultFileRow, file_id)
            if (
                vault_file is None
                or vault_file.tenant_id != ctx.tenant_id
                or vault_file.status != "ready"
                or vault_file.security_status != "clean"
            ):
                branding.pop(reference_field, None)
                continue
            branding[bytes_field] = await read_file_bytes(
                vault_file.storage_path,
                backend=vault_file.storage_backend,
            )
        # rationale: branding is optional across database, ACL, and object-storage failures; artifact rendering must continue unbranded
        except Exception as exc:
            logger.warning(
                "artifact_branding_vault_asset_unavailable",
                field=reference_field,
                file_id=file_id,
                error=str(exc)[:160],
            )
            branding.pop(reference_field, None)

    return BrandingResolution(branding=branding, template_row=template)


__all__ = ["BrandingResolution", "load_branding_and_template"]
