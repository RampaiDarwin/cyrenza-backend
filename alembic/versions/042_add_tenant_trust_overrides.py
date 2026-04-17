"""Per-tenant trust-tier override table (T11.P4).

The industry-default trust map in
``cyrenza.tools._backends._trust`` classifies ~50 high-signal
domains across the eight Cyrenza verticals as tier 1 (primary), 2
(secondary), or 3 (unclassified). Individual tenants need to tweak
the defaults — a legal firm that uses Law360 as its bread-and-
butter source might promote ``law360.com`` to tier 1; a firm that
distrusts retail-trade media might demote it.

This migration creates the row-level override. No admin UI ships
this phase (D4) — operators populate the table directly until the
T13 admin endpoints land.

Revision ID: 042
Revises: 041
Create Date: 2026-04-18
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "042"
down_revision: Union[str, None] = "041"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "tenant_trust_overrides",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36),
            sa.ForeignKey("tenants.id"),
            nullable=False, index=True,
        ),
        sa.Column("domain", sa.String(255), nullable=False),
        # 1 = primary, 2 = secondary, 3 = unclassified, 4 = untrusted
        sa.Column("tier", sa.Integer, nullable=False),
        sa.Column(
            "set_by_user_id", sa.String(36), nullable=True,
        ),
        sa.Column("note", sa.Text, nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    # Unique on (tenant_id, domain) so an operator can update a row
    # in place via upsert rather than accumulating duplicates.
    op.create_index(
        "ix_tenant_trust_override_tenant_domain",
        "tenant_trust_overrides",
        ["tenant_id", "domain"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_tenant_trust_override_tenant_domain",
        table_name="tenant_trust_overrides",
    )
    op.drop_table("tenant_trust_overrides")
