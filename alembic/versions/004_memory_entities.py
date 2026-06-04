"""Add entities JSONB column to memories table.

Revision ID: 004
Revises: 003
Create Date: 2026-04-04
"""
from typing import Union
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "004"
down_revision: str | None = "003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("memories", sa.Column("entities", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb")))
    # GIN index for fast entity containment queries (@> operator)
    op.create_index("ix_memories_entities", "memories", ["entities"], postgresql_using="gin")


def downgrade() -> None:
    op.drop_index("ix_memories_entities", "memories")
    op.drop_column("memories", "entities")
