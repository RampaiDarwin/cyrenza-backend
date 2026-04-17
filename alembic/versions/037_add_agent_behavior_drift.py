"""Add agent_behavior_baseline + agent_behavior_drift_alerts (Phase B3).

Baseline table: one row per agent with the trailing-14-day tool-call
distribution, failure rate, and artifact-success rate. Written by the
weekly ``_run_agent_baseline_recompute`` scheduler job.

Drift-alerts table: one row per active drift signal. The daily
``_run_agent_drift_check`` job compares last-24h behaviour against
the baseline and writes alerts here. Dashboards read via
``/admin/metrics/drift``.

Revision ID: 037
Revises: 034
Create Date: 2026-04-16

Note: this migration originally targeted ``036`` as its down-revision
(matching the sequencing at the time Phase B3 was authored). Phase C
subsequently reshuffled the tail of the chain — ``035`` and ``036``
were collapsed into ``038_phase_c_smoke_tables.py`` — leaving this
migration orphaned. Rebased to ``034`` so ``alembic upgrade head``
walks the chain cleanly again.
"""
from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision: str = "037"
down_revision: str | None = "034"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "agent_behavior_baseline",
        sa.Column("agent_id", sa.String(length=100), primary_key=True, nullable=False),
        sa.Column("tool_mix_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column(
            "failure_rate_pct", sa.Float(), nullable=False, server_default="0",
        ),
        sa.Column(
            "artifact_success_rate_pct",
            sa.Float(), nullable=False, server_default="100",
        ),
        sa.Column("sample_size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("window_days", sa.Integer(), nullable=False, server_default="14"),
        sa.Column(
            "computed_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_agent_behavior_baseline_computed_at",
        "agent_behavior_baseline", ["computed_at"],
    )

    op.create_table(
        "agent_behavior_drift_alerts",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("agent_id", sa.String(length=100), nullable=False),
        sa.Column("tenant_id", sa.String(length=36), nullable=True),
        sa.Column("metric_name", sa.String(length=64), nullable=False),
        sa.Column("baseline_value", sa.Float(), nullable=False),
        sa.Column("current_value", sa.Float(), nullable=False),
        sa.Column("delta_pct", sa.Float(), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column(
            "detected_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acknowledged_by", sa.String(length=36), nullable=True),
    )
    op.create_index(
        "ix_drift_alerts_agent_id",
        "agent_behavior_drift_alerts", ["agent_id"],
    )
    op.create_index(
        "ix_drift_alerts_tenant_id",
        "agent_behavior_drift_alerts", ["tenant_id"],
    )
    op.create_index(
        "ix_drift_alerts_detected_at",
        "agent_behavior_drift_alerts", ["detected_at"],
    )
    op.create_index(
        "ix_drift_alerts_agent_metric",
        "agent_behavior_drift_alerts", ["agent_id", "metric_name"],
    )
    op.create_index(
        "ix_drift_alerts_unack",
        "agent_behavior_drift_alerts",
        ["agent_id", "metric_name", "acknowledged_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_drift_alerts_unack", table_name="agent_behavior_drift_alerts",
    )
    op.drop_index(
        "ix_drift_alerts_agent_metric",
        table_name="agent_behavior_drift_alerts",
    )
    op.drop_index(
        "ix_drift_alerts_detected_at",
        table_name="agent_behavior_drift_alerts",
    )
    op.drop_index(
        "ix_drift_alerts_tenant_id",
        table_name="agent_behavior_drift_alerts",
    )
    op.drop_index(
        "ix_drift_alerts_agent_id",
        table_name="agent_behavior_drift_alerts",
    )
    op.drop_table("agent_behavior_drift_alerts")

    op.drop_index(
        "ix_agent_behavior_baseline_computed_at",
        table_name="agent_behavior_baseline",
    )
    op.drop_table("agent_behavior_baseline")
