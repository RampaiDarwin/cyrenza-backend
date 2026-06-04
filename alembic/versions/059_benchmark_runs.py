"""Add benchmark_runs table — Capability 2.

One row per monthly public-benchmark run (per vertical, per rival
provider). Feeds the unauthenticated ``/benchmarks/{vertical}``
endpoint and the admin "why did we lose on prompt Y" triage surface.

Global table — NOT tenant-scoped. Benchmark numbers are a product
surface, not per-firm data. Kept out of ``_TENANT_SCOPED_TABLES``.

Revision ID: 059
Revises: 058
Create Date: 2026-04-20
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "059"
down_revision: Union[str, None] = "058"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "benchmark_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("vertical", sa.String(64), nullable=False),
        sa.Column("rival_provider", sa.String(32), nullable=False),
        sa.Column("rival_model", sa.String(64), nullable=False),
        sa.Column("agent_id", sa.String(100), nullable=False),
        sa.Column("total_prompts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("cyrenza_wins", sa.Integer, nullable=False, server_default="0"),
        sa.Column("rival_wins", sa.Integer, nullable=False, server_default="0"),
        sa.Column("ties", sa.Integer, nullable=False, server_default="0"),
        sa.Column("cyrenza_mean_composite", sa.Float, nullable=False),
        sa.Column("rival_mean_composite", sa.Float, nullable=False),
        sa.Column(
            "mean_dimension_deltas", postgresql.JSONB,
            nullable=False, server_default="{}",
        ),
        sa.Column(
            "outcomes", postgresql.JSONB,
            nullable=False, server_default="[]",
        ),
        sa.Column(
            "run_at", sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False,
        ),
    )
    op.create_index(
        "ix_benchmark_runs_vertical_run_at",
        "benchmark_runs",
        ["vertical", "run_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_benchmark_runs_vertical_run_at", table_name="benchmark_runs",
    )
    op.drop_table("benchmark_runs")
