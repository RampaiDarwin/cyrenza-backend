"""Phase H Week 8 — turn the initiative-decisions audit log into a real inbox.

The Week 5 schema captured the agent's decision (surfaced_now / queued_for_brief
/ silent_update / escalated / parked) plus a one-line ``decision_reason``, but
the actual user-facing message body — the prose the LLM produced when the
decider chose ``surfaced_now`` — was only being logged, not persisted. Without
that column there's no way for the inbox endpoint to render the message, and
no way for the FE to mark items read.

This migration adds three columns:

  * ``proactive_message_text`` — the user-facing message body emitted by the
    initiative decider when it chose ``surfaced_now``. Null otherwise.
  * ``acked_at`` — when the user dismissed the message in their inbox. Null
    until acked.
  * ``acked_by`` — user_id of the dismisser. Null until acked.

The audit row remains the single source of truth for "what did the agent
decide to surface, what was the message, and did the user see it." No
parallel notification table.

Revision ID: 076
Revises: 075
Create Date: 2026-05-10
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "076"
down_revision: Union[str, None] = "075"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column(
        "agent_initiative_decisions",
        sa.Column("proactive_message_text", sa.Text, nullable=True),
    )
    op.add_column(
        "agent_initiative_decisions",
        sa.Column("acked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "agent_initiative_decisions",
        sa.Column("acked_by", sa.String(36), nullable=True),
    )
    # Index for the inbox query (filter by tenant + only-unread).
    op.create_index(
        "ix_initiative_inbox_unread",
        "agent_initiative_decisions",
        ["tenant_id", "decision", "acked_at", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_initiative_inbox_unread",
        table_name="agent_initiative_decisions",
    )
    op.drop_column("agent_initiative_decisions", "acked_by")
    op.drop_column("agent_initiative_decisions", "acked_at")
    op.drop_column("agent_initiative_decisions", "proactive_message_text")
