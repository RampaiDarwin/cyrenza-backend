"""Add catalog-entry columns to workflows.

Phase G1 — Procedure Library schema extension.

Adds four columns to ``workflows`` that turn the existing user-saved
workflow into a Harvey-style discoverable procedure when populated:

  * ``is_catalog_entry`` — boolean flag distinguishing pre-shipped
    catalog procedures from user-saved workflows. False on every
    existing row; only the catalog seeding pass writes True.
  * ``catalog_vertical`` — denormalized from
    ``WorkflowSpec.catalog.vertical`` so the catalog list endpoint
    can filter on an indexed column without unpacking JSONB.
  * ``catalog_practice_area`` — same denormalization for the
    intra-vertical bucket.
  * ``catalog_deliverable_type`` — same denormalization for
    deliverable-type filtering ("markup_document", "memo", etc.).

The actual catalog metadata (description, required_inputs,
sample_output_url, jurisdictions, ...) lives in the existing
``workflow_revisions.spec`` JSONB column inside the new
``catalog`` block on ``WorkflowSpec``. The denormalized columns
exist purely to keep the gallery query fast.

Adds a partial index for the catalog browse path:

  ix_workflows_catalog_browse ON workflows
    (catalog_vertical, catalog_practice_area, catalog_deliverable_type)
    WHERE is_catalog_entry = true

The partial WHERE keeps the index small even on tenants with thousands
of user-saved workflows. SQLite (test fixture) gets a regular index
since SQLite doesn't support partial indexes on the same syntax.

Revision ID: 071
Revises: 070
Create Date: 2026-05-08
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "071"
down_revision: Union[str, None] = "070"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    # --- workflows ---
    op.add_column(
        "workflows",
        sa.Column(
            "is_catalog_entry", sa.Boolean(),
            nullable=False, server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "workflows",
        sa.Column("catalog_vertical", sa.String(40), nullable=True),
    )
    op.add_column(
        "workflows",
        sa.Column("catalog_practice_area", sa.String(64), nullable=True),
    )
    op.add_column(
        "workflows",
        sa.Column("catalog_deliverable_type", sa.String(40), nullable=True),
    )

    # Partial index — Postgres syntax. The model's __table_args__ also
    # declares this; we create it here so existing databases pick it up
    # at upgrade time. ``postgresql_where`` lives at the create_index
    # level via the kwarg below.
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.create_index(
            "ix_workflows_catalog_browse",
            "workflows",
            ["catalog_vertical", "catalog_practice_area",
             "catalog_deliverable_type"],
            postgresql_where=sa.text("is_catalog_entry = true"),
        )
    else:
        # SQLite test fixture — full index without the partial predicate.
        op.create_index(
            "ix_workflows_catalog_browse",
            "workflows",
            ["catalog_vertical", "catalog_practice_area",
             "catalog_deliverable_type"],
        )


def downgrade() -> None:
    op.drop_index("ix_workflows_catalog_browse", table_name="workflows")
    op.drop_column("workflows", "catalog_deliverable_type")
    op.drop_column("workflows", "catalog_practice_area")
    op.drop_column("workflows", "catalog_vertical")
    op.drop_column("workflows", "is_catalog_entry")
