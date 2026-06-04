"""Add tenant_learning_effectiveness table — Capability 2.

The April 2026 audit diagnosed that Cyrenza's learning loop (edit
clustering → prompt refinement → shadow A/B → promote) runs nightly
but nobody can see whether tenants' agents are actually improving
week-over-week. Without measurement, every downstream differentiation
claim ("our agents compound for your firm") is unprovable.

This table is the measurement substrate. One row per
(tenant_id, agent_id, window_start) captures the four signals that,
taken together, answer "is the agent getting better?":

  * reviewer_pass_rate — does the reviewer bless outputs more often?
  * artifact_edit_rate — are users rewriting less?
  * avg_quality_score — is the synthesis composite score trending up?
  * avg_eval_composite — is the eval harness scoring higher?

Each metric carries a ``_delta`` vs. the prior week so an 8-week
trend can be rendered on the admin dashboard without a recomputation
query on every page load.

Unique constraint on (tenant_id, agent_id, window_start) makes the
rollup job idempotent — re-running for a past week overwrites rather
than duplicates.

Revision ID: 058
Revises: 057
Create Date: 2026-04-20
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "058"
down_revision: Union[str, None] = "057"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "tenant_learning_effectiveness",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36),
            sa.ForeignKey("tenants.id"), nullable=False,
        ),
        sa.Column("agent_id", sa.String(100), nullable=False),
        sa.Column(
            "window_start", sa.DateTime(timezone=True), nullable=False,
        ),
        sa.Column(
            "window_end", sa.DateTime(timezone=True), nullable=False,
        ),
        sa.Column(
            "artifact_count", sa.Integer, nullable=False, server_default="0",
        ),
        sa.Column(
            "reviewed_count", sa.Integer, nullable=False, server_default="0",
        ),
        sa.Column(
            "edited_count", sa.Integer, nullable=False, server_default="0",
        ),
        sa.Column(
            "eval_count", sa.Integer, nullable=False, server_default="0",
        ),
        sa.Column("reviewer_pass_rate", sa.Float, nullable=True),
        sa.Column("artifact_edit_rate", sa.Float, nullable=True),
        sa.Column("avg_quality_score", sa.Float, nullable=True),
        sa.Column("avg_eval_composite", sa.Float, nullable=True),
        sa.Column("reviewer_pass_rate_delta", sa.Float, nullable=True),
        sa.Column("artifact_edit_rate_delta", sa.Float, nullable=True),
        sa.Column("avg_quality_score_delta", sa.Float, nullable=True),
        sa.Column("avg_eval_composite_delta", sa.Float, nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False,
        ),
    )
    op.create_index(
        "ix_tenant_learning_effectiveness_tenant_id",
        "tenant_learning_effectiveness",
        ["tenant_id"],
    )
    op.create_index(
        "ix_tenant_learning_effectiveness_unique",
        "tenant_learning_effectiveness",
        ["tenant_id", "agent_id", "window_start"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_tenant_learning_effectiveness_unique",
        table_name="tenant_learning_effectiveness",
    )
    op.drop_index(
        "ix_tenant_learning_effectiveness_tenant_id",
        table_name="tenant_learning_effectiveness",
    )
    op.drop_table("tenant_learning_effectiveness")
