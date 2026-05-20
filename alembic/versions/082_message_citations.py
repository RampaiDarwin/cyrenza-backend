"""Add messages.citations JSONB for chat-stream citation persistence.

The streaming pipeline already emits a structured ``citation_delta``
event per resolved marker and a final ``message_delta.citations``
array carrying ``{ordinal, marker_id, kind, source_type, chunk_id,
source_file_id, page, filename, section_path, preview, orphan?}``.
Before this migration only the rendered superscript footnotes
(``[^N]``) survived in ``messages.content`` — a conversation reload
had no way to rebuild the citation drawer without replaying the
stream. The new column persists the resolved list at write-time so
``GET /v1/conversations/{id}/messages`` can return it directly.

Nullable + no server default — only assistant messages with at least
one resolved citation populate the column; user / system / legacy
rows stay NULL.

Revision ID: 082
Revises: 081
Create Date: 2026-05-19
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision: str = "082"
down_revision: Union[str, None] = "081"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column(
        "messages",
        sa.Column("citations", JSONB(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("messages", "citations")
