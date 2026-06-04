"""CorpusRunRow parent table (Tier E1, closes B1.2 carryover).

Before this migration, cluster-level ``BatchRunRow``s from a
``vault_analyze_corpus`` call were free-floating — no parent row
tracking the corpus run itself. That meant:

* No durable status at the corpus level (only per-cluster).
* No single place to record approved budget + total spend.
* No drill-down navigation from "this corpus run" → "these clusters".
* The SSE stream_id (Tier E4) was an in-memory uuid with no DB anchor.

This migration adds the parent row. Columns mirror ``BatchRunRow``
(migration 046) where the semantics match; corpus-specific fields
(``cluster_count``, ``cluster_batch_run_ids``, ``budget_usd_*``) are
new.

Status sequence:
    pending → clustering → mapping → reducing → completed
Terminal: completed | failed | rejected

Revision ID: 048
Revises: 047
Create Date: 2026-04-18
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "048"
down_revision: Union[str, None] = "047"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "corpus_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False, index=True),
        sa.Column("workspace_id", sa.String(36), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column(
            "conversation_id", sa.String(36), nullable=True, index=True,
        ),
        sa.Column("stream_id", sa.String(36), nullable=False, index=True),
        sa.Column(
            "status", sa.String(20),
            nullable=False, server_default="pending",
        ),
        sa.Column(
            "attempts", sa.Integer,
            nullable=False, server_default="0",
        ),
        sa.Column(
            "max_attempts", sa.Integer,
            nullable=False, server_default="1",
        ),
        sa.Column(
            "payload", postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "agent_context", postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("cluster_count", sa.Integer, nullable=True),
        sa.Column(
            "cluster_batch_run_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "result_data", postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("budget_usd_approved", sa.Float, nullable=True),
        sa.Column("budget_usd_spent", sa.Float, nullable=True),
        sa.Column("last_error", sa.Text, nullable=True),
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
        "ix_corpus_runs_status",
        "corpus_runs",
        ["tenant_id", "status"],
    )


def downgrade() -> None:
    op.drop_index("ix_corpus_runs_status", table_name="corpus_runs")
    op.drop_table("corpus_runs")
