"""Widen workflow_id columns to fit catalog procedure ids.

Phase G3 — catalog workflow ids are slug-based (e.g.
``commercial_real_estate.underwriting.draft-investment-memo``) so the
36-char UUID column originally sized for ``workflows.id`` is too narrow.
Widens the column and every FK that targets it.

Affected columns (all changed from VARCHAR(36) to VARCHAR(128)):

  * ``workflows.id``                — primary key
  * ``workflow_revisions.workflow_id`` — FK
  * ``workflow_runs.workflow_id``      — FK
  * ``workflow_output_edits.workflow_id`` — FK

UUID-shaped values continue to fit; the extra headroom is purely for
slug-based catalog ids. No data migration needed; the existing rows
are unchanged.

Postgres ALTER COLUMN TYPE on a varchar widening is a metadata-only
change (no rewrite, no lock escalation past AccessExclusive on the
column for a brief moment), so this is safe to run on any size DB.

Revision ID: 072
Revises: 071
Create Date: 2026-05-08
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "072"
down_revision: Union[str, None] = "071"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        # Widen the FKs first — Postgres lets us change the parent PK
        # type even with FKs referencing it as long as both sides match.
        # Doing children first avoids a transient FK type-mismatch.
        op.alter_column(
            "workflow_revisions", "workflow_id",
            existing_type=sa.String(36), type_=sa.String(128),
            existing_nullable=False,
        )
        op.alter_column(
            "workflow_runs", "workflow_id",
            existing_type=sa.String(36), type_=sa.String(128),
            existing_nullable=False,
        )
        op.alter_column(
            "workflow_output_edits", "workflow_id",
            existing_type=sa.String(36), type_=sa.String(128),
            existing_nullable=False,
        )
        op.alter_column(
            "workflows", "id",
            existing_type=sa.String(36), type_=sa.String(128),
            existing_nullable=False,
        )
    else:
        # SQLite: ALTER COLUMN TYPE on a VARCHAR is effectively a no-op
        # since SQLite doesn't enforce VARCHAR length. The column types
        # in models.py have been updated; SQLAlchemy reads the metadata
        # at create_all time (used by the test fixtures) so test DBs get
        # the new sizes for free.
        pass


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.alter_column(
            "workflows", "id",
            existing_type=sa.String(128), type_=sa.String(36),
            existing_nullable=False,
        )
        op.alter_column(
            "workflow_output_edits", "workflow_id",
            existing_type=sa.String(128), type_=sa.String(36),
            existing_nullable=False,
        )
        op.alter_column(
            "workflow_runs", "workflow_id",
            existing_type=sa.String(128), type_=sa.String(36),
            existing_nullable=False,
        )
        op.alter_column(
            "workflow_revisions", "workflow_id",
            existing_type=sa.String(128), type_=sa.String(36),
            existing_nullable=False,
        )
