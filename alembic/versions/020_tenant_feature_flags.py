"""Per-tenant feature flags (finishing item 4).

Adds one new table: ``tenant_feature_flags``. Used by the new
``cyrenza.config.tenant_flags.is_flag_enabled()`` helper to resolve feature
flags per tenant (optionally per agent within a tenant), falling back to
the global Settings default when no tenant override exists.

Revision ID: 020
Revises: 019
Create Date: 2026-04-14
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "020"
down_revision: Union[str, None] = "019"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "tenant_feature_flags",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36),
            sa.ForeignKey("tenants.id"), nullable=False,
        ),
        sa.Column("flag_name", sa.String(100), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "scoped_agent_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False, server_default="[]",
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
        "ix_tenant_feature_flags_tenant_id",
        "tenant_feature_flags", ["tenant_id"],
    )
    op.create_index(
        "ix_tff_tenant_flag",
        "tenant_feature_flags",
        ["tenant_id", "flag_name"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_tff_tenant_flag", table_name="tenant_feature_flags")
    op.drop_index(
        "ix_tenant_feature_flags_tenant_id", table_name="tenant_feature_flags",
    )
    op.drop_table("tenant_feature_flags")
