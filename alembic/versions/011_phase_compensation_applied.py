"""Add compensation_applied_at to execution_phase_logs for rollback idempotency.

Adds a nullable DateTime column that execute_rollback sets when it
successfully applies a compensation action. Subsequent rollback runs
skip phases where this is set, so compensation actions are never
applied twice (I6 from the workflow engine audit).

Note: the sqlite dev DB (cyrenza_dev.db) is not alembic-managed; it
is patched directly via ALTER TABLE alongside this migration using
the same pattern as prior migrations.

Revision ID: 011
Revises: 010
Create Date: 2026-04-10
"""
from typing import Union
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "011"
down_revision: str | None = "010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "execution_phase_logs",
        sa.Column(
            "compensation_applied_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("execution_phase_logs", "compensation_applied_at")
