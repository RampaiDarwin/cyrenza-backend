"""Proof + Proactive — Tranche 9 schema.

Adds three new tables and one VaultFileRow column:

9A (Evaluation Harness)
  * ``agent_eval_runs`` — per-agent, per-prompt judge-scored results.
    One row per (agent_id, prompt_hash, run_at) tuple.

9B (Watchers / Triggers / Deadlines)
  * ``agent_watchers`` — the subscription row. Composes with workflows
    via ``config.workflow_id`` (JSONB) so a firing optionally triggers
    a saved workflow run.
  * ``watcher_firings`` — audit trail, one row per fire event.
  * ``vault_files.extracted_deadlines`` (JSONB, nullable) — ingest-time
    classifier writes dates + action strings here. Separately, the
    classifier creates ``agent_watchers`` rows scoped to the
    uploading user so notifications land in the right inbox.

Everything additive. Downgrade drops new columns + tables.

Revision ID: 027
Revises: 026
Create Date: 2026-04-16
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "027"
down_revision: Union[str, None] = "026"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    # --- 9A — agent_eval_runs ---
    op.create_table(
        "agent_eval_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36), nullable=True, index=True,
        ),
        sa.Column("agent_id", sa.String(100), nullable=False, index=True),
        sa.Column("dataset_version", sa.String(32), nullable=False),
        sa.Column("prompt_hash", sa.String(64), nullable=False),
        sa.Column("prompt_tags", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("response_text_hash", sa.String(64), nullable=True),
        sa.Column("response_chars", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("scores", sa.JSON(), nullable=False),
        sa.Column("composite_score", sa.Float(), nullable=False),
        sa.Column("judge_model", sa.String(64), nullable=False),
        sa.Column("agent_model", sa.String(64), nullable=True),
        sa.Column(
            "regression_flag", sa.Boolean(),
            nullable=False, server_default=sa.false(),
        ),
        sa.Column("regression_delta", sa.Float(), nullable=True),
        sa.Column("run_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index(
        "ix_agent_eval_runs_agent_run_at",
        "agent_eval_runs", ["agent_id", "run_at"],
    )
    op.create_index(
        "ix_agent_eval_runs_dataset",
        "agent_eval_runs", ["dataset_version"],
    )

    # --- 9B — agent_watchers ---
    op.create_table(
        "agent_watchers",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36),
            sa.ForeignKey("tenants.id"),
            nullable=False, index=True,
        ),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("workspace_id", sa.String(36), nullable=False),
        sa.Column("agent_id", sa.String(100), nullable=True),
        # Discriminator: topic_change | document_event | deadline | market_data.
        sa.Column("watcher_type", sa.String(32), nullable=False, index=True),
        # Human label — used in notifications and admin UI.
        sa.Column("label", sa.String(200), nullable=False),
        # Typed config. Schema varies by watcher_type; validated by
        # cyrenza.watchers.config.parse_config at write time.
        sa.Column("config", sa.JSON(), nullable=False, server_default="{}"),
        # Cron expression; null => event-driven only (e.g. document_event).
        sa.Column("schedule_cron", sa.String(64), nullable=True),
        # Lifecycle.
        sa.Column(
            "active", sa.Boolean(),
            nullable=False, server_default=sa.true(),
        ),
        sa.Column(
            "last_fired_at", sa.DateTime(timezone=True), nullable=True,
        ),
        sa.Column(
            "last_checked_at", sa.DateTime(timezone=True), nullable=True,
        ),
        # Hash of last state for diff-based watchers (topic_change).
        sa.Column("last_state_hash", sa.String(64), nullable=True),
        sa.Column("fire_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    op.create_index(
        "ix_agent_watchers_tenant_active",
        "agent_watchers", ["tenant_id", "active"],
    )
    op.create_index(
        "ix_agent_watchers_user",
        "agent_watchers", ["user_id"],
    )

    # --- 9B — watcher_firings ---
    op.create_table(
        "watcher_firings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36), nullable=False, index=True,
        ),
        sa.Column(
            "watcher_id", sa.String(36),
            sa.ForeignKey("agent_watchers.id", ondelete="CASCADE"),
            nullable=False, index=True,
        ),
        sa.Column("user_id", sa.String(36), nullable=False),
        # Short human-readable message surfaced in notifications.
        sa.Column("message", sa.String(1000), nullable=False),
        # low | normal | high — drives email/slack routing.
        sa.Column(
            "severity", sa.String(16),
            nullable=False, server_default="normal",
        ),
        # Structured payload: {diff?, event?, workflow_run_id?, ...}
        sa.Column("result_payload", sa.JSON(), nullable=False, server_default="{}"),
        # unacked | acked | dismissed
        sa.Column(
            "ack_status", sa.String(16),
            nullable=False, server_default="unacked",
        ),
        sa.Column("acked_by", sa.String(36), nullable=True),
        sa.Column("acked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "fired_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    op.create_index(
        "ix_watcher_firings_user_ack",
        "watcher_firings", ["user_id", "ack_status"],
    )
    op.create_index(
        "ix_watcher_firings_watcher_fired",
        "watcher_firings", ["watcher_id", "fired_at"],
    )

    # --- 9B — VaultFileRow.extracted_deadlines ---
    # JSONB column. Shape: list of
    # ``{date, iso_date, action, confidence, source_snippet}`` dicts.
    op.add_column(
        "vault_files",
        sa.Column("extracted_deadlines", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("vault_files", "extracted_deadlines")
    op.drop_index("ix_watcher_firings_watcher_fired", table_name="watcher_firings")
    op.drop_index("ix_watcher_firings_user_ack", table_name="watcher_firings")
    op.drop_table("watcher_firings")
    op.drop_index("ix_agent_watchers_user", table_name="agent_watchers")
    op.drop_index("ix_agent_watchers_tenant_active", table_name="agent_watchers")
    op.drop_table("agent_watchers")
    op.drop_index("ix_agent_eval_runs_dataset", table_name="agent_eval_runs")
    op.drop_index("ix_agent_eval_runs_agent_run_at", table_name="agent_eval_runs")
    op.drop_table("agent_eval_runs")
