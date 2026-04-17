"""Add retry_rate_pct column to agent_behavior_baseline (Phase B3 follow-up).

The Phase B plan called for retry-rate drift as a first-class signal
alongside tool-mix and artifact-success. The initial B3 commit
shipped tool-mix + failure-rate + artifact-success; this migration
closes the gap by adding the ``retry_rate_pct`` column the drift
detector now populates from the ``artifacts.review_retry_count``
trail.

Nullable on purpose: a baseline computed before this column existed
reads as ``NULL`` (meaning "unknown"), which the drift detector
treats differently from ``0.0`` ("observed 0%"). Without the
nullability distinction the first post-migration drift run would
flag every agent whose retry rate went from NULL-treated-as-zero to
a real observed rate.

Revision ID: 039
Revises: 038
Create Date: 2026-04-17
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision: str = "039"
down_revision: str | None = "038"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column(
        "agent_behavior_baseline",
        sa.Column("retry_rate_pct", sa.Float(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("agent_behavior_baseline", "retry_rate_pct")
