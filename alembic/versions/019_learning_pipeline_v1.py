"""Phase 6 — learning pipeline v1 tables.

Three additive tables:
  * agent_prompt_revisions       — candidate / live / rolled-back prompt deltas
  * shadow_tests                 — A/B result records per revision
  * learned_routing_thresholds   — per-pair confidence-threshold deltas

Rollback removes all three — the application tolerates their absence
(prompt-assembly hook and routing-threshold hook both degrade silently
when their SELECT returns nothing).

Revision ID: 019
Revises: 018
Create Date: 2026-04-14
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "019"
down_revision: Union[str, None] = "018"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "agent_prompt_revisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36),
            sa.ForeignKey("tenants.id"), nullable=False,
        ),
        sa.Column("agent_id", sa.String(100), nullable=False),
        sa.Column("revision_n", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("base_prompt_hash", sa.String(64), nullable=False),
        sa.Column("delta_text", sa.Text(), nullable=False),
        sa.Column(
            "source_edit_ids", postgresql.JSONB(astext_type=sa.Text()),
            nullable=False, server_default="[]",
        ),
        sa.Column(
            "source_cluster", postgresql.JSONB(astext_type=sa.Text()),
            nullable=False, server_default="{}",
        ),
        sa.Column("shadow_test_id", sa.String(36), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
        sa.Column("status_reason", sa.String(500), nullable=True),
        sa.Column("promoted_by", sa.String(36), nullable=True),
        sa.Column("promoted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_agent_prompt_revisions_tenant_id",
        "agent_prompt_revisions", ["tenant_id"],
    )
    op.create_index(
        "ix_apr_tenant_agent_status",
        "agent_prompt_revisions",
        ["tenant_id", "agent_id", "status"],
    )
    op.create_index("ix_apr_status", "agent_prompt_revisions", ["status"])

    op.create_table(
        "shadow_tests",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("revision_id", sa.String(36), nullable=False),
        sa.Column(
            "test_prompts", postgresql.JSONB(astext_type=sa.Text()),
            nullable=False, server_default="[]",
        ),
        sa.Column(
            "baseline_outputs", postgresql.JSONB(astext_type=sa.Text()),
            nullable=False, server_default="[]",
        ),
        sa.Column(
            "shadow_outputs", postgresql.JSONB(astext_type=sa.Text()),
            nullable=False, server_default="[]",
        ),
        sa.Column(
            "judge_scores", postgresql.JSONB(astext_type=sa.Text()),
            nullable=False, server_default="[]",
        ),
        sa.Column("shadow_wins", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_prompts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("avg_delta", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("decision", sa.String(20), nullable=False, server_default="inconclusive"),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_shadow_tests_revision_id", "shadow_tests", ["revision_id"])

    op.create_table(
        "learned_routing_thresholds",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36),
            sa.ForeignKey("tenants.id"), nullable=False,
        ),
        sa.Column("from_agent_id", sa.String(100), nullable=False),
        sa.Column("to_agent_id", sa.String(100), nullable=False),
        sa.Column("workspace_industry", sa.String(50), nullable=True),
        sa.Column("override_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("threshold_delta", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_lrt_tenant_id", "learned_routing_thresholds", ["tenant_id"],
    )
    op.create_index(
        "ix_lrt_tenant_from_to_industry",
        "learned_routing_thresholds",
        ["tenant_id", "from_agent_id", "to_agent_id", "workspace_industry"],
        unique=True,
    )
    op.create_index("ix_lrt_status", "learned_routing_thresholds", ["status"])


def downgrade() -> None:
    op.drop_index("ix_lrt_status", table_name="learned_routing_thresholds")
    op.drop_index("ix_lrt_tenant_from_to_industry", table_name="learned_routing_thresholds")
    op.drop_index("ix_lrt_tenant_id", table_name="learned_routing_thresholds")
    op.drop_table("learned_routing_thresholds")

    op.drop_index("ix_shadow_tests_revision_id", table_name="shadow_tests")
    op.drop_table("shadow_tests")

    op.drop_index("ix_apr_status", table_name="agent_prompt_revisions")
    op.drop_index("ix_apr_tenant_agent_status", table_name="agent_prompt_revisions")
    op.drop_index("ix_agent_prompt_revisions_tenant_id", table_name="agent_prompt_revisions")
    op.drop_table("agent_prompt_revisions")
