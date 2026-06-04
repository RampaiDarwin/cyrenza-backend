"""Add entity_type + entity_id scoping to memories and vault_files.

T-AE Phase 1 P1.1 — vertical-specific entity scoping. Production
customers in regulated verticals need the platform to understand
that a memory or a vault file belongs to a specific MATTER (legal),
DEAL (finance), ASSET (CRE), POLICY / CLAIM / TREATY (insurance),
LISTING / TRANSACTION (residential), ENGAGEMENT (consulting),
WORKFLOW (business), CAMPAIGN (marketing), or PROJECT (engineering).

Without entity scoping:
  * A legal associate on Matter A can recall memories from Matter B
    for the same client — a cross-matter bleed that fails an ethical-
    wall committee review.
  * A finance analyst on Deal Falcon can surface memos from Deal Hawk
    — an MNPI / Chinese-wall violation.

With entity scoping:
  * Every memory and every vault file carries an optional
    (entity_type, entity_id) pair.
  * Recall + RAG queries may pass an entity filter; only memories /
    files matching the filter return.
  * The follow-up WallRow migration (P1.2, 067) adds the
    cross-entity exclusion rules that turn the scoping into a
    compliance posture.

The columns are nullable because the baseline behaviour (no
scoping) must continue to work for tenants who don't use the
feature. NULL entity_type means "unscoped" — visible to any recall
regardless of the caller's entity filter.

Revision ID: 066
Revises: 065
Create Date: 2026-04-24
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "066"
down_revision: Union[str, None] = "065"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    # --- memories ---------------------------------------------------------
    op.add_column(
        "memories",
        sa.Column("entity_type", sa.String(32), nullable=True),
    )
    op.add_column(
        "memories",
        sa.Column("entity_id", sa.String(128), nullable=True),
    )
    # Composite index supports the recall path: filter by
    # (tenant_id, entity_type, entity_id) when the caller passes an
    # entity filter. Partial index (WHERE entity_type IS NOT NULL)
    # keeps it small — most memories will remain unscoped for the
    # verticals that don't use matters/deals/etc.
    op.create_index(
        "ix_memories_tenant_entity",
        "memories",
        ["tenant_id", "entity_type", "entity_id"],
        postgresql_where=sa.text("entity_type IS NOT NULL"),
    )

    # --- vault_files ------------------------------------------------------
    op.add_column(
        "vault_files",
        sa.Column("entity_type", sa.String(32), nullable=True),
    )
    op.add_column(
        "vault_files",
        sa.Column("entity_id", sa.String(128), nullable=True),
    )
    op.create_index(
        "ix_vault_files_tenant_entity",
        "vault_files",
        ["tenant_id", "entity_type", "entity_id"],
        postgresql_where=sa.text("entity_type IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "ix_vault_files_tenant_entity", table_name="vault_files",
    )
    op.drop_column("vault_files", "entity_id")
    op.drop_column("vault_files", "entity_type")

    op.drop_index("ix_memories_tenant_entity", table_name="memories")
    op.drop_column("memories", "entity_id")
    op.drop_column("memories", "entity_type")
