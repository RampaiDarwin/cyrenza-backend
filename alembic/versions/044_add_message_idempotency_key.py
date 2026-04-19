"""Message idempotency key (Phase 2 — persistence-race closure).

Adds ``messages.idempotency_key`` — sha256 of
``(conversation_id|role|sequence|tenant_id|content_hash[:32])`` —
plus a unique partial index excluding NULLs so legacy rows need no
backfill. ``_persist`` populates the key on every insert and, on
IntegrityError, re-selects the existing row so a retried turn is
transparent to the caller.

Pairs with the clean-path commit reorder (commit before
message_stop): the combination means a retry after a tear-down
between message_stop and the old persist site deduplicates on the
key instead of creating a duplicate assistant message.

Revision ID: 044
Revises: 043
Create Date: 2026-04-18
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "044"
down_revision: Union[str, None] = "043"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column(
        "messages",
        sa.Column("idempotency_key", sa.String(64), nullable=True),
    )
    # Unique partial index: legacy rows are NULL, new rows carry the
    # hash. NULLs are not compared so the partial predicate keeps
    # backfill optional.
    op.create_index(
        "ux_messages_idempotency_key",
        "messages",
        ["idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ux_messages_idempotency_key", table_name="messages")
    op.drop_column("messages", "idempotency_key")
