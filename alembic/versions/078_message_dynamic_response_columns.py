"""Phase H.6 — dynamic-response columns on messages.

Adds five nullable columns to ``messages`` so chat responses can:

  * carry a ``matter_revision_at_write`` snapshot — lets the FE flag
    "may be stale" when the matter has since moved past the response;
  * thread follow-on messages under a ``parent_message_id`` for multi-
    stage and incomplete-followup deliveries;
  * record their ``stage_index`` so the FE can render
    "Stage 2 of 3 in flight" without inferring from siblings;
  * record their ``audience`` so the FE can render an audience toggle
    and the re-evaluate path knows which audience to re-render for;
  * track ``followup_status`` on the parent so the live status badge
    knows whether the promised follow-on is pending / delivered / failed.

All five columns are NULLABLE — pre-H.6 messages keep working
unchanged. The new index ``ix_messages_parent_message_id`` accelerates
"every follow-on under this parent" reads, the hot path for the
threaded-message renderer.

Revision ID: 078
Revises: 077
Create Date: 2026-05-10
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "078"
down_revision: Union[str, None] = "077"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column(
        "messages",
        sa.Column("matter_revision_at_write", sa.Integer(), nullable=True),
    )
    op.add_column(
        "messages",
        sa.Column("parent_message_id", sa.String(36), nullable=True),
    )
    op.add_column(
        "messages",
        sa.Column("stage_index", sa.Integer(), nullable=True),
    )
    op.add_column(
        "messages",
        sa.Column("audience", sa.String(32), nullable=True),
    )
    op.add_column(
        "messages",
        sa.Column("followup_status", sa.String(20), nullable=True),
    )
    op.create_index(
        "ix_messages_parent_message_id",
        "messages",
        ["parent_message_id"],
    )
    # Phase H.6 — claim_after_at on the async-work queue lets multi-stage
    # plans defer Stage 2 (e.g. ~30min after Stage 1) and incomplete-
    # followups wait on a sync ETA before becoming eligible to claim.
    op.add_column(
        "async_work_queue",
        sa.Column(
            "claim_after_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("async_work_queue", "claim_after_at")
    op.drop_index("ix_messages_parent_message_id", table_name="messages")
    op.drop_column("messages", "followup_status")
    op.drop_column("messages", "audience")
    op.drop_column("messages", "stage_index")
    op.drop_column("messages", "parent_message_id")
    op.drop_column("messages", "matter_revision_at_write")
