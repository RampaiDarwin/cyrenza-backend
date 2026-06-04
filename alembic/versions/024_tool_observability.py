"""Tool observability — Tranche 6 foundation.

Adds the ``tool_invocation_audit`` table: a per-invocation record for
every high-risk agent tool (``create_artifact``, ``vault_search``,
``vault_fetch``, ``rag_query``, ``batch_process``, ``vault_analyze_folder``).

Used for:

* Diagnosing "announces but produces nothing" artifact bugs (Phase A
  instrumentation writes ``synthesis_used``, ``synthesis_attempts``,
  ``final_bytes``, ``outcome`` into ``input_summary``).
* Detecting loop patterns in ``cyrenza/pipeline/stream.py`` — the
  stream counts per-turn calls by joining live ``round_tool_calls``
  with historical audit rows.
* Per-tenant / per-agent metrics dashboards.

Observability-only: rows are **not** business data. The scheduler
sweep drops rows older than 48h on a 5-min cadence, so the table
stays bounded.

Revision ID: 024
Revises: 023
Create Date: 2026-04-15
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "024"
down_revision: Union[str, None] = "023"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "tool_invocation_audit",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False, index=True),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("conversation_id", sa.String(36), nullable=True, index=True),
        sa.Column("message_id", sa.String(36), nullable=True),
        sa.Column("agent_id", sa.String(100), nullable=True),
        sa.Column("tool_name", sa.String(64), nullable=False, index=True),
        # input_summary is a small JSON blob with the tool-specific
        # fields a human would care about on replay — NOT the raw input
        # (which can be huge) and NOT the raw output.
        sa.Column("input_summary", sa.JSON(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("outcome", sa.String(20), nullable=False),
        # "ok" | "soft_fail" | "hard_fail" | "redirected_to_batch"
        sa.Column("error", sa.String(2000), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_tool_audit_conv_tool",
        "tool_invocation_audit", ["conversation_id", "tool_name"],
    )
    op.create_index(
        "ix_tool_audit_agent_tool_created",
        "tool_invocation_audit", ["agent_id", "tool_name", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_tool_audit_agent_tool_created",
        table_name="tool_invocation_audit",
    )
    op.drop_index(
        "ix_tool_audit_conv_tool",
        table_name="tool_invocation_audit",
    )
    op.drop_table("tool_invocation_audit")
