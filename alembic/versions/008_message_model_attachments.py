"""Add model, attachments, and thinking columns to messages table.

- model: tracks which LLM model produced the assistant response
- attachments: stores vault_file_ids, vault_folder_ids, inline_files metadata on user messages
- thinking_content: stores the agent's reasoning/thinking content (extended thinking)
- thinking_tokens: token count for the thinking block

Revision ID: 008
Revises: 007
Create Date: 2026-04-07
"""
from typing import Union
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "008"
down_revision: str | None = "007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("messages", sa.Column("model", sa.String(100), nullable=True))
    op.add_column("messages", sa.Column("attachments", sa.JSON(), nullable=True))
    op.add_column("messages", sa.Column("thinking_content", sa.Text(), nullable=True))
    op.add_column("messages", sa.Column("thinking_tokens", sa.Integer(), server_default="0", nullable=False))


def downgrade() -> None:
    op.drop_column("messages", "thinking_tokens")
    op.drop_column("messages", "thinking_content")
    op.drop_column("messages", "attachments")
    op.drop_column("messages", "model")
