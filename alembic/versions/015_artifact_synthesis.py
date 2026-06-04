"""Artifact synthesis instrumentation columns.

Phase 1 introduces a dedicated LLM synthesis pass between the agent's chat
response and the document renderer. This migration adds the columns needed
to record what each artifact went through.

All columns are nullable so artifacts produced by the legacy renderer path
(before the synthesis engine is enabled) continue to work.

Revision ID: 015
Revises: 014
Create Date: 2026-04-14
"""
from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "015"
down_revision: Union[str, None] = "014"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column(
        "artifacts",
        sa.Column("artifact_type", sa.String(64), nullable=True),
    )
    op.add_column(
        "artifacts",
        sa.Column("audience", sa.String(32), nullable=True),
    )
    op.add_column(
        "artifacts",
        sa.Column("synthesis_model", sa.String(64), nullable=True),
    )
    op.add_column(
        "artifacts",
        sa.Column("synthesis_input_tokens", sa.Integer(), nullable=True),
    )
    op.add_column(
        "artifacts",
        sa.Column("synthesis_output_tokens", sa.Integer(), nullable=True),
    )
    op.add_column(
        "artifacts",
        sa.Column("quality_score", sa.Float(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("artifacts", "quality_score")
    op.drop_column("artifacts", "synthesis_output_tokens")
    op.drop_column("artifacts", "synthesis_input_tokens")
    op.drop_column("artifacts", "synthesis_model")
    op.drop_column("artifacts", "audience")
    op.drop_column("artifacts", "artifact_type")
