"""Drop the Phase 6 learning tables — agent_prompt_revisions, shadow_tests,
learned_routing_thresholds.

Why
---
The Phase 6 learning pipeline (nightly edit-clustering → LLM-refined
prompt delta → shadow test → admin promotion) shipped in migration 019.
Tranche 8 Loop B shipped a successor pipeline backed by
``tenant_prompt_overrides`` (migration 026) that does the same job
through the firm-knowledge admin surface. Convergence was deferred
tranche-over-tranche and never happened; Phase 6 ended up as a parallel
scaffold that every tenant's nightly job walked past without producing
rows.

Pre-production cleanup removed the Phase 6 code (the learning modules,
the ``/admin/learning/*`` endpoints, the ``_load_live_prompt_revisions``
prompt-assembly hook, the global ``learning_*`` config flags). This
migration drops the three tables that backed it.

Safe to run
-----------
* No application code references ``AgentPromptRevisionRow``,
  ``ShadowTestRow``, or ``LearnedRoutingThresholdRow`` any more.
* The only prompt-time reader (``_load_live_prompt_revisions``) was
  deleted in the same commit.
* Zero tenants had ever flipped the per-tenant
  ``learning_edit_refinement_enabled`` or ``learning_routing_tuner_enabled``
  feature flags, so the tables are empty in practice.

Downgrade recreates empty tables matching migration 019's shape.
Row contents from the original run are unrecoverable — the dormant-flag
purge removed the producers.

Revision ID: 030
Revises: 029
Create Date: 2026-04-16
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "030"
down_revision: Union[str, None] = "029"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.drop_table("learned_routing_thresholds")
    op.drop_table("shadow_tests")
    op.drop_table("agent_prompt_revisions")


def downgrade() -> None:
    # Recreate the tables in the shape migration 019 left them. The
    # scaffold code is gone, so these tables will just sit empty if
    # the downgrade is actually run.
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
        "ix_agent_prompt_revisions_tenant_agent",
        "agent_prompt_revisions",
        ["tenant_id", "agent_id"],
    )
    op.create_index(
        "ix_agent_prompt_revisions_status",
        "agent_prompt_revisions",
        ["status"],
    )

    op.create_table(
        "shadow_tests",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "revision_id", sa.String(36),
            sa.ForeignKey("agent_prompt_revisions.id"), nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("baseline_model", sa.String(100), nullable=False),
        sa.Column("shadow_model", sa.String(100), nullable=False),
        sa.Column("total_prompts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("shadow_wins", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("baseline_wins", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ties", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("avg_delta", sa.Float(), nullable=True),
        sa.Column("decision", sa.String(30), nullable=False, server_default="pending"),
        sa.Column(
            "raw_judge_outputs", postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_shadow_tests_revision",
        "shadow_tests",
        ["revision_id"],
    )

    op.create_table(
        "learned_routing_thresholds",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36),
            sa.ForeignKey("tenants.id"), nullable=False,
        ),
        sa.Column("from_agent_id", sa.String(100), nullable=False),
        sa.Column("to_agent_id", sa.String(100), nullable=False),
        sa.Column("workspace_industry", sa.String(50), nullable=False),
        sa.Column("override_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("threshold_delta", sa.Float(), nullable=False),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
    )
    op.create_index(
        "ix_learned_routing_thresholds_tenant_from",
        "learned_routing_thresholds",
        ["tenant_id", "from_agent_id"],
    )
    op.create_index(
        "ix_learned_routing_thresholds_expires",
        "learned_routing_thresholds",
        ["expires_at"],
    )
