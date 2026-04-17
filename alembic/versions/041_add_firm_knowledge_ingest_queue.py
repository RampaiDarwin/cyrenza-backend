"""Durable queue table for firm-knowledge auto-ingest (Remediation Phase 6 / B10).

Before this migration, ``create_artifact`` dispatched firm-knowledge
indexing via ``asyncio.create_task(_firm_knowledge_ingest_safe(...))``.
A process restart mid-flight, an unhandled exception inside the task,
or a transient Weaviate outage dropped the ingest silently — the
artifact shipped but the firm RAG corpus never learned from it, and
no alert fired. The audit flagged this as B10.

The new table is the durable buffer. ``create_artifact`` writes a
row with status='pending' and returns immediately; the scheduler's
60-second tick picks due rows up and invokes
``cyrenza.knowledge.ingest.ingest_artifact``. Failures move the row
to ``retrying`` with an exponential ``next_retry_at``; exhausting
``max_attempts`` parks the row in status='failed' (DLQ) and ticks
the outcome counter.

Schema mirrors the pattern from ``PendingIngestionRow``: status,
attempts, max_attempts, next_retry_at, payload, timestamps. The
ready-to-run scan uses an ``ix_firm_knowledge_ingest_retry`` index
on (status, next_retry_at) so the worker query stays point-look-up
even as the queue grows.

Revision ID: 041
Revises: 040
Create Date: 2026-04-17
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "041"
down_revision: Union[str, None] = "040"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "firm_knowledge_ingest_queue",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False, index=True),
        sa.Column("artifact_id", sa.String(36), nullable=False, index=True),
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
        "ix_firm_knowledge_ingest_retry",
        "firm_knowledge_ingest_queue",
        ["status", "next_retry_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_firm_knowledge_ingest_retry",
        table_name="firm_knowledge_ingest_queue",
    )
    op.drop_table("firm_knowledge_ingest_queue")
