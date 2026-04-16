"""Add failure_rate_daily rollup table (Phase B1).

The ``tool_invocation_audit`` table is deliberately bounded to 48h
retention — the scheduler sweeps rows older than that on a 5-minute
cadence so the observability table stays fast and small. That bound
makes 7-day failure-rate windows impossible to compute directly, so
Phase B introduces a per-day rollup: one row per
(tenant_id, agent_id, tool_name, date) UTC bucket, upserted every
60 min by ``_run_failure_rate_rollup`` in ``cyrenza.scheduler.runner``.

The unique constraint on the same quadruple makes the rollup job
idempotent — repeated runs just overwrite the count.

Revision ID: 034
Revises: 033
Create Date: 2026-04-16
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision: str = "034"
down_revision: str | None = "033"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "failure_rate_daily",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("agent_id", sa.String(length=100), nullable=True),
        sa.Column("tool_name", sa.String(length=64), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ok", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("soft_fail", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("hard_fail", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "redirected", sa.Integer(), nullable=False, server_default="0",
        ),
        sa.Column(
            "delegation_depth_exceeded",
            sa.Integer(), nullable=False, server_default="0",
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "tenant_id", "agent_id", "tool_name", "date",
            name="uq_failure_rate_daily",
        ),
    )
    op.create_index(
        "ix_failure_rate_daily_tenant_id", "failure_rate_daily", ["tenant_id"],
    )
    op.create_index(
        "ix_failure_rate_daily_agent_id", "failure_rate_daily", ["agent_id"],
    )
    op.create_index(
        "ix_failure_rate_daily_tool_name", "failure_rate_daily", ["tool_name"],
    )
    op.create_index(
        "ix_failure_rate_daily_date", "failure_rate_daily", ["date"],
    )
    op.create_index(
        "ix_failure_rate_daily_tenant_date",
        "failure_rate_daily", ["tenant_id", "date"],
    )
    op.create_index(
        "ix_failure_rate_daily_tool_date",
        "failure_rate_daily", ["tool_name", "date"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_failure_rate_daily_tool_date", table_name="failure_rate_daily",
    )
    op.drop_index(
        "ix_failure_rate_daily_tenant_date", table_name="failure_rate_daily",
    )
    op.drop_index(
        "ix_failure_rate_daily_date", table_name="failure_rate_daily",
    )
    op.drop_index(
        "ix_failure_rate_daily_tool_name", table_name="failure_rate_daily",
    )
    op.drop_index(
        "ix_failure_rate_daily_agent_id", table_name="failure_rate_daily",
    )
    op.drop_index(
        "ix_failure_rate_daily_tenant_id", table_name="failure_rate_daily",
    )
    op.drop_table("failure_rate_daily")
