"""Artifact reviewer rollup table (T12.P6 shadow-start).

Closes the reviewer feedback loop: every week the scheduler
aggregates ArtifactRow.review_* columns into one row per
(tenant_id, reviewer_model, window_start). An 8-week rolling
baseline drives a 2σ drift alert on a reviewer's pass rate.

Alerts are suppressed during the 8-week warmup after T12.P2 ships
so the baseline stabilises against the tightened quality gate.
The rollup itself runs from day 1 — we want the data collection
to backfill the warmup window so the first post-warmup check has
a real baseline.

Revision ID: 043
Revises: 042
Create Date: 2026-04-18
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "043"
down_revision: Union[str, None] = "042"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "artifact_review_rollups",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36),
            sa.ForeignKey("tenants.id"),
            nullable=False, index=True,
        ),
        sa.Column("reviewer_model", sa.String(64), nullable=False),
        sa.Column(
            "window_start", sa.DateTime(timezone=True), nullable=False,
        ),
        sa.Column(
            "window_end", sa.DateTime(timezone=True), nullable=False,
        ),
        sa.Column(
            "total_reviews", sa.Integer,
            nullable=False, server_default="0",
        ),
        sa.Column(
            "passed_count", sa.Integer,
            nullable=False, server_default="0",
        ),
        sa.Column(
            "failed_count", sa.Integer,
            nullable=False, server_default="0",
        ),
        sa.Column(
            "not_reviewed_count", sa.Integer,
            nullable=False, server_default="0",
        ),
        sa.Column(
            "blocking_issues", sa.Integer,
            nullable=False, server_default="0",
        ),
        sa.Column(
            "major_issues", sa.Integer,
            nullable=False, server_default="0",
        ),
        sa.Column(
            "minor_issues", sa.Integer,
            nullable=False, server_default="0",
        ),
        sa.Column(
            "failure_class_distribution",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False, server_default="{}",
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    # Unique on the rollup key so the scheduler can idempotently
    # re-run a window (partial failure / retry) without creating
    # duplicate rows.
    op.create_index(
        "ix_artifact_review_rollup_tenant_reviewer_window",
        "artifact_review_rollups",
        ["tenant_id", "reviewer_model", "window_start"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_artifact_review_rollup_tenant_reviewer_window",
        table_name="artifact_review_rollups",
    )
    op.drop_table("artifact_review_rollups")
