"""Phase C — agent + artifact smoke-run tables.

Adds two tables used by the nightly Phase C smoke runners:

* ``agent_smoke_runs`` — one row per (agent, smoke-tagged prompt, run).
  Boolean assertion outcomes (responded, expected tools called,
  expected artifact type produced, PROV markers resolved). Kept
  separate from ``agent_eval_runs`` so assertion outcomes never
  pollute the judge-score regression baseline.

* ``artifact_smoke_runs`` — one row per (registered artifact_type, run).
  Records whether deterministic synthetic findings render cleanly,
  pass the integrity gate, and produce a reviewer-parseable verdict.

Revision ID: 038
Revises: 037
Create Date: 2026-04-16
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "038"
down_revision: Union[str, None] = "037"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "agent_smoke_runs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("tenant_id", sa.String(length=36), nullable=True),
        sa.Column("agent_id", sa.String(length=100), nullable=False),
        sa.Column("dataset_version", sa.String(length=32), nullable=False),
        sa.Column("prompt_hash", sa.String(length=64), nullable=False),
        sa.Column("prompt_tags", sa.JSON(), nullable=True),
        sa.Column(
            "responded",
            sa.Boolean(), nullable=False, server_default=sa.text("false"),
        ),
        sa.Column(
            "tools_called_ok",
            sa.Boolean(), nullable=False, server_default=sa.text("false"),
        ),
        sa.Column(
            "artifact_type_ok",
            sa.Boolean(), nullable=False, server_default=sa.text("false"),
        ),
        sa.Column(
            "prov_resolved_ok",
            sa.Boolean(), nullable=False, server_default=sa.text("false"),
        ),
        sa.Column("failure_detail", sa.String(length=500), nullable=True),
        sa.Column("response_chars", sa.Integer(), nullable=True),
        sa.Column("agent_model", sa.String(length=64), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column(
            "run_at",
            sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_agent_smoke_runs_agent_run_at",
        "agent_smoke_runs",
        ["agent_id", "run_at"],
    )
    op.create_index(
        "ix_agent_smoke_runs_tenant_id",
        "agent_smoke_runs",
        ["tenant_id"],
    )
    op.create_index(
        "ix_agent_smoke_runs_agent_id",
        "agent_smoke_runs",
        ["agent_id"],
    )

    op.create_table(
        "artifact_smoke_runs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("artifact_type", sa.String(length=64), nullable=False),
        sa.Column("format", sa.String(length=16), nullable=False),
        sa.Column(
            "integrity_ok",
            sa.Boolean(), nullable=False, server_default=sa.text("false"),
        ),
        sa.Column(
            "reviewer_parseable",
            sa.Boolean(), nullable=False, server_default=sa.text("false"),
        ),
        sa.Column("measured_bytes", sa.Integer(), nullable=True),
        sa.Column("measured_words", sa.Integer(), nullable=True),
        sa.Column("error", sa.String(length=500), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column(
            "run_at",
            sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_artifact_smoke_runs_type_run_at",
        "artifact_smoke_runs",
        ["artifact_type", "run_at"],
    )
    op.create_index(
        "ix_artifact_smoke_runs_artifact_type",
        "artifact_smoke_runs",
        ["artifact_type"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_artifact_smoke_runs_artifact_type",
        table_name="artifact_smoke_runs",
    )
    op.drop_index(
        "ix_artifact_smoke_runs_type_run_at",
        table_name="artifact_smoke_runs",
    )
    op.drop_table("artifact_smoke_runs")

    op.drop_index(
        "ix_agent_smoke_runs_agent_id",
        table_name="agent_smoke_runs",
    )
    op.drop_index(
        "ix_agent_smoke_runs_tenant_id",
        table_name="agent_smoke_runs",
    )
    op.drop_index(
        "ix_agent_smoke_runs_agent_run_at",
        table_name="agent_smoke_runs",
    )
    op.drop_table("agent_smoke_runs")
