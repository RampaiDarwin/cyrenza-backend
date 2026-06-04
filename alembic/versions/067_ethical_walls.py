"""Add walls table for ethical-wall / Chinese-wall enforcement.

T-AE Phase 1 P1.2 — the enforcement layer on top of P1.1's entity
scoping. Where P1.1 asks "what entity does this memory / file
belong to?", a wall asks "given that this user is on side A of a
wall, which side-B entities must they never see?".

The two-sided model:

  * A wall is a conflict barrier between two groups of entities and
    their associated users within the same tenant.
  * Users on SIDE A can never see content scoped to SIDE B's
    entities, and vice versa.
  * Users on neither side get no wall-derived restriction from this
    row (other walls may still apply).
  * Unscoped content (entity_type IS NULL on the row) is never
    blocked by a wall — walls scope exclusions to specific
    (entity_type, entity_id) pairs.

Legal usage — Matter Alpha vs. Matter Helios adversarial matter:

  * entity_type = "matter"
  * side_a_entity_ids = ["matter-alpha"]
  * side_a_user_ids   = [user_id of Lawyer A, ...]
  * side_b_entity_ids = ["matter-helios"]
  * side_b_user_ids   = [user_id of Lawyer B, ...]

Finance usage — MNPI-driven Chinese wall between a live M&A deal
and equity research that covers the same issuer:

  * entity_type = "deal"
  * side_a_entity_ids = ["deal-project-phoenix"]
  * side_a_user_ids   = [M&A banker IDs]
  * side_b_entity_ids = ["deal-research-corp-ltd"]
  * side_b_user_ids   = [equity research analyst IDs]

The ``active`` column lets compliance toggle walls without losing
the audit trail (the row stays for history).

Revision ID: 067
Revises: 066
Create Date: 2026-04-24
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "067"
down_revision: Union[str, None] = "066"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "walls",
        sa.Column(
            "id", sa.String(36), primary_key=True,
        ),
        sa.Column(
            "tenant_id", sa.String(36),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "name", sa.String(255), nullable=False,
        ),
        sa.Column(
            "entity_type", sa.String(32), nullable=False,
        ),
        sa.Column(
            "side_a_user_ids", postgresql.JSONB,
            nullable=False, server_default="[]",
        ),
        sa.Column(
            "side_a_entity_ids", postgresql.JSONB,
            nullable=False, server_default="[]",
        ),
        sa.Column(
            "side_b_user_ids", postgresql.JSONB,
            nullable=False, server_default="[]",
        ),
        sa.Column(
            "side_b_entity_ids", postgresql.JSONB,
            nullable=False, server_default="[]",
        ),
        sa.Column(
            "active", sa.Boolean,
            nullable=False, server_default=sa.text("true"),
        ),
        sa.Column(
            "created_by", sa.String(36), nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_walls_tenant_active",
        "walls",
        ["tenant_id", "active"],
    )
    op.create_index(
        "ix_walls_tenant_entity_type",
        "walls",
        ["tenant_id", "entity_type"],
    )


def downgrade() -> None:
    op.drop_index("ix_walls_tenant_entity_type", table_name="walls")
    op.drop_index("ix_walls_tenant_active", table_name="walls")
    op.drop_table("walls")
