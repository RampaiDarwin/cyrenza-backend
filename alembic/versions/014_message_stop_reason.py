"""Add stop_reason column to messages table.

Tracks why a message ended: end_turn (normal), max_tokens, disconnect,
timeout, or error. Enables the pipeline to detect interrupted responses
and inject continuation context when the user retries.

Revision ID: 014
Revises: 013
Create Date: 2026-04-12
"""
from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "014"
down_revision: Union[str, None] = "013"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column(
        "messages",
        sa.Column("stop_reason", sa.String(20), server_default="end_turn", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("messages", "stop_reason")
