"""Agent routing decisions audit table.

Creates `routing_decisions` — a per-decision audit log used for:
  - Post-hoc analysis of routing quality
  - Threshold calibration from production data
  - Shadow-mode comparison between v1 and v2 routers
  - Ground-truth feedback when users override to a different agent

Retention is 90 days (settings.routing_audit_retention_days), enforced by
the daily scheduler purge. Privacy: `message_preview` is NULL when
`routing_audit_redact_messages=True`; the full SHA256 `message_hash` is
always stored.

Note: the sqlite dev DB (cyrenza_dev.db) is not alembic-managed; it was
created via Base.metadata.create_all() and is patched directly via
ALTER TABLE / CREATE TABLE when needed. This migration targets the
Postgres dev/prod path.

Revision ID: 010
Revises: 009
Create Date: 2026-04-09
"""
from typing import Union
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "010"
down_revision: str | None = "009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "routing_decisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("stream_id", sa.String(36), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=True),
        sa.Column("workspace_id", sa.String(36), nullable=True),
        sa.Column("conversation_id", sa.String(36), nullable=True),

        # Input fingerprint
        sa.Column("message_hash", sa.String(64), nullable=False),
        sa.Column("message_preview", sa.String(255), nullable=True),
        sa.Column("message_length", sa.Integer(), nullable=False, server_default="0"),

        # Decision
        sa.Column("selected_agent_id", sa.String(100), nullable=False),
        sa.Column("routing_source", sa.String(30), nullable=False),
        sa.Column(
            "routing_confidence", sa.Float(), nullable=False, server_default="0",
        ),
        sa.Column(
            "routing_latency_ms", sa.Float(), nullable=False, server_default="0",
        ),
        sa.Column(
            "confidence_tier", sa.String(10), nullable=False, server_default="",
        ),

        # Context
        sa.Column("workspace_industry", sa.String(50), nullable=True),
        sa.Column("attachment_industry_hint", sa.String(50), nullable=True),
        sa.Column("routing_version", sa.String(64), nullable=True),

        # Top-K alternatives + phase timings + thresholds snapshot
        sa.Column(
            "candidates", sa.JSON(), nullable=False, server_default=sa.text("'[]'"),
        ),
        sa.Column(
            "phase_latencies_ms",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
        sa.Column(
            "thresholds_snapshot",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),

        # Feedback loop
        sa.Column(
            "was_overridden",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),

        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    op.create_index(
        "ix_routing_decisions_tenant_id",
        "routing_decisions",
        ["tenant_id"],
    )
    op.create_index(
        "ix_routing_decisions_stream_id",
        "routing_decisions",
        ["stream_id"],
    )
    op.create_index(
        "ix_routing_tenant_created",
        "routing_decisions",
        ["tenant_id", "created_at"],
    )
    op.create_index(
        "ix_routing_agent_id",
        "routing_decisions",
        ["selected_agent_id"],
    )
    op.create_index(
        "ix_routing_source",
        "routing_decisions",
        ["routing_source"],
    )
    op.create_index(
        "ix_routing_stream",
        "routing_decisions",
        ["stream_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_routing_stream", table_name="routing_decisions")
    op.drop_index("ix_routing_source", table_name="routing_decisions")
    op.drop_index("ix_routing_agent_id", table_name="routing_decisions")
    op.drop_index("ix_routing_tenant_created", table_name="routing_decisions")
    op.drop_index("ix_routing_decisions_stream_id", table_name="routing_decisions")
    op.drop_index("ix_routing_decisions_tenant_id", table_name="routing_decisions")
    op.drop_table("routing_decisions")
