"""Per-tenant template overrides + firm house style (Phase 7 Stage 4).

Adds two new tables:

  * ``tenant_template_overrides`` — structural override of the base template
    for a specific artifact_type. Each row either REPLACES the base section
    list (``replace_sections=True``) or PATCHES it by heading
    (``replace_sections=False``).

  * ``firm_house_style`` — tenant-wide style overlay: section-label
    aliases, boilerplate disclaimers, drafting conventions. One row per
    tenant.

Used by ``cyrenza.tools.artifact_synthesis.template_resolver`` with an LRU
cache (60s TTL). Admin endpoints invalidate on every write.

Revision ID: 021
Revises: 020
Create Date: 2026-04-15
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "021"
down_revision: Union[str, None] = "020"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    # ── tenant_template_overrides ─────────────────────────────────────
    op.create_table(
        "tenant_template_overrides",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36),
            sa.ForeignKey("tenants.id"), nullable=False,
        ),
        sa.Column("artifact_type", sa.String(64), nullable=False),
        # Nullable — when NULL, only guidance fields override (no section
        # list change). When populated, a JSONB list of section dicts.
        sa.Column(
            "override_sections",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("override_type_guidance", sa.Text(), nullable=True),
        sa.Column("override_domain_guidance", sa.Text(), nullable=True),
        sa.Column("citation_convention", sa.String(40), nullable=True),
        sa.Column(
            "replace_sections", sa.Boolean(),
            nullable=False, server_default=sa.false(),
        ),
        sa.Column(
            "enabled", sa.Boolean(),
            nullable=False, server_default=sa.true(),
        ),
        sa.Column("updated_by", sa.String(36), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_tenant_template_overrides_tenant_id",
        "tenant_template_overrides", ["tenant_id"],
    )
    op.create_index(
        "ix_tto_tenant_type",
        "tenant_template_overrides",
        ["tenant_id", "artifact_type"],
        unique=True,
    )

    # ── firm_house_style ──────────────────────────────────────────────
    op.create_table(
        "firm_house_style",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36),
            sa.ForeignKey("tenants.id"),
            nullable=False, unique=True,
        ),
        sa.Column(
            "drafting_conventions",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False, server_default="{}",
        ),
        sa.Column(
            "boilerplate_disclaimers",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False, server_default="{}",
        ),
        sa.Column(
            "section_label_aliases",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False, server_default="{}",
        ),
        sa.Column(
            "preferred_heading_depth", sa.Integer(),
            nullable=False, server_default="3",
        ),
        sa.Column(
            "preferred_voice", sa.String(40),
            nullable=False, server_default="third_person_formal",
        ),
        sa.Column("updated_by", sa.String(36), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_firm_house_style_tenant_id",
        "firm_house_style", ["tenant_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_firm_house_style_tenant_id",
        table_name="firm_house_style",
    )
    op.drop_table("firm_house_style")
    op.drop_index(
        "ix_tto_tenant_type",
        table_name="tenant_template_overrides",
    )
    op.drop_index(
        "ix_tenant_template_overrides_tenant_id",
        table_name="tenant_template_overrides",
    )
    op.drop_table("tenant_template_overrides")
