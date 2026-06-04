"""Durable ``batch_runs`` + ``batch_extractions`` tables (Tier A2).

Before this migration, ``batch_process`` ran entirely in memory: a
browser tab close, pod restart, or overall-timeout mid-extract lost
every already-extracted doc. The audit flagged this as P1 finding #7.

The new tables give us:

* ``batch_runs`` — one row per invocation, with the same queue shape
  as ``firm_knowledge_ingest_queue`` (status / attempts / next_retry_at /
  payload). The scheduler's 60s tick can recover rows stuck in
  ``processing`` after a pod crash and re-run them from the last
  checkpoint.

* ``batch_extractions`` — per-document checkpoint. One row per
  (batch_run_id, file_id) written as each extraction completes. The
  worker's first action on resume is ``SELECT file_id FROM
  batch_extractions WHERE batch_run_id = :id`` — already-processed
  docs are skipped, so a 95/100 crash resumes the remaining 5.

Schema mirrors ``FirmKnowledgeIngestRow`` (migration 041) for the
queue half and uses a ``(batch_run_id, file_id)`` unique index for
the checkpoint half so resume writes are idempotent.

Revision ID: 046
Revises: 045
Create Date: 2026-04-18
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "046"
down_revision: Union[str, None] = "045"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "batch_runs",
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
            nullable=False, server_default="3",
        ),
        sa.Column(
            "next_retry_at", sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "payload", postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "agent_context", postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "result_data", postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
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
        "ix_batch_runs_retry",
        "batch_runs",
        ["status", "next_retry_at"],
    )

    op.create_table(
        "batch_extractions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "batch_run_id", sa.String(36),
            sa.ForeignKey("batch_runs.id", ondelete="CASCADE"),
            nullable=False, index=True,
        ),
        sa.Column("tenant_id", sa.String(36), nullable=False, index=True),
        sa.Column("file_id", sa.String(36), nullable=False),
        sa.Column("category_id", sa.String(100), nullable=False),
        sa.Column("filename", sa.String(500), nullable=False),
        sa.Column(
            "extracted_data", postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "confidence", postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "risk_assessment", postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column("completeness_score", sa.Float, nullable=True),
        sa.Column(
            "content_truncated", sa.Boolean,
            nullable=False, server_default=sa.false(),
        ),
        sa.Column("error", sa.Text, nullable=True),
        sa.Column(
            "processing_time_ms", sa.Float,
            nullable=False, server_default="0",
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    op.create_index(
        "uq_batch_extractions_run_file",
        "batch_extractions",
        ["batch_run_id", "file_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(
        "uq_batch_extractions_run_file", table_name="batch_extractions",
    )
    op.drop_table("batch_extractions")
    op.drop_index("ix_batch_runs_retry", table_name="batch_runs")
    op.drop_table("batch_runs")
