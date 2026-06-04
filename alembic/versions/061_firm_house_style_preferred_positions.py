"""Add firm_house_style.preferred_positions JSONB — Capability 3.

Admin-authored "firm favours X over Y" entries injected directly
into system prompts. Distinct from the LLM-synthesised POVs in
:class:`FirmKnowledgePOVRow`: those are generated weekly and require
admin approval; these are directly curated by the admin and take
effect immediately.

Revision ID: 061
Revises: 060
Create Date: 2026-04-20
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "061"
down_revision: Union[str, None] = "060"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column(
        "firm_house_style",
        sa.Column(
            "preferred_positions", postgresql.JSONB,
            nullable=False, server_default="[]",
        ),
    )


def downgrade() -> None:
    op.drop_column("firm_house_style", "preferred_positions")
