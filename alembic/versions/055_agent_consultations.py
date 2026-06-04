"""Agent consultation table + memory scope extensions (Network Effects PR-1).

Before this migration, ``delegate_to_agent`` was a one-shot primitive:
caller passed a free-form task, receiver ran, caller got opaque text
back. There was no structured record of *what was asked*, *how
confident the receiver was*, *what evidence the receiver cited*, or
*what caveats came with the answer*. Repeat consultations between the
same pair learned nothing from prior exchanges — every call started
cold.

Two schema moves land the network-effect foundation:

1. ``agent_consultations`` table. Every consultation writes one row with
   the structured envelope — sub_question, context_summary,
   expected_answer_shape, answer_text, confidence, caveats_json,
   sources_json (receiver's own PROV/WEB/FACT markers), plus timing
   and status (completed | timeout | failed). Sibling to
   ``artifact_provenance``: a dedicated structured record rather than
   JSONB stuffed into another table, because the schema is rich enough
   and downstream provenance needs a stable FK target.

2. ``memories`` gets two new columns — ``consultation_id`` (loose
   pointer, no FK so migrations stay fast) and ``consultation_pair_key``
   (``"from_agent:to_agent"``, indexed partially on scope='consultation'
   rows). These power the ``## PRIOR CONSULTATIONS`` block that
   ``build_consultation_context`` prepends to the receiver's user
   message. Same pair consulting again gets a semantically-recalled
   memory of past exchanges; that's where the network effect
   compounds.

The consultation table is tenant-scoped (RLS-eligible) and indexed by
pair for the recall path and by conversation for admin trace views.
Both new memory columns are NULL on legacy rows — the partial index
means the scan for consultation history is a point lookup even once
non-consultation memories dominate the table.

Revision ID: 055
Revises: 054
Create Date: 2026-04-19
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "055"
down_revision: Union[str, None] = "054"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    # --- agent_consultations: structured record per delegation call ---
    op.create_table(
        "agent_consultations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False, index=True),
        sa.Column("conversation_id", sa.String(36), nullable=True, index=True),
        sa.Column("message_id", sa.String(36), nullable=True),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("workspace_id", sa.String(36), nullable=True),
        sa.Column("from_agent", sa.String(100), nullable=False),
        sa.Column("to_agent", sa.String(100), nullable=False),
        sa.Column("sub_question", sa.Text, nullable=False),
        sa.Column("context_summary", sa.Text, nullable=True),
        sa.Column(
            "expected_answer_shape", sa.String(32),
            nullable=False, server_default="analysis",
        ),
        sa.Column("deadline_seconds", sa.Integer, nullable=True),
        sa.Column("answer_text", sa.Text, nullable=False, server_default=""),
        sa.Column(
            "confidence", sa.Float,
            nullable=False, server_default="0.5",
        ),
        sa.Column(
            "caveats_json", postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        # sources_json carries the receiver's own marker records
        # (PROV/WEB/FACT) so transitive citation surfacing in
        # _provenance_text.py has a structured payload to read.
        sa.Column(
            "sources_json", postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
        sa.Column(
            "tokens_used", sa.Integer,
            nullable=False, server_default="0",
        ),
        sa.Column(
            "duration_ms", sa.Integer,
            nullable=False, server_default="0",
        ),
        # completed | timeout | failed. String rather than enum so we
        # can add states (e.g. "partial") without another migration.
        sa.Column(
            "status", sa.String(16),
            nullable=False, server_default="completed",
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    # Hot path: "give me the last N consultations for this pair" — the
    # DESC ordering matters because the recall query reads most-recent
    # first.
    op.create_index(
        "ix_agent_consultations_tenant_pair",
        "agent_consultations",
        ["tenant_id", "from_agent", "to_agent", sa.text("created_at DESC")],
    )
    # Admin trace view: "all consultations in this conversation".
    op.create_index(
        "ix_agent_consultations_tenant_conversation",
        "agent_consultations",
        ["tenant_id", "conversation_id"],
    )

    # --- memories: consultation pointer + pair key ---
    op.add_column(
        "memories",
        sa.Column("consultation_id", sa.String(36), nullable=True),
    )
    op.add_column(
        "memories",
        sa.Column("consultation_pair_key", sa.String(160), nullable=True),
    )
    # Partial index: pair-scoped recall only scans consultation rows.
    # Postgres ignores NULL entries so this stays tiny relative to the
    # full memories table.
    op.create_index(
        "ix_memories_tenant_consultation",
        "memories",
        ["tenant_id", "consultation_pair_key"],
        postgresql_where=sa.text("scope = 'consultation'"),
    )


def downgrade() -> None:
    op.drop_index("ix_memories_tenant_consultation", table_name="memories")
    op.drop_column("memories", "consultation_pair_key")
    op.drop_column("memories", "consultation_id")

    op.drop_index(
        "ix_agent_consultations_tenant_conversation",
        table_name="agent_consultations",
    )
    op.drop_index(
        "ix_agent_consultations_tenant_pair",
        table_name="agent_consultations",
    )
    op.drop_table("agent_consultations")
