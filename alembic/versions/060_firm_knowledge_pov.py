"""Add firm_knowledge_pov table — Capability 3.

The audit diagnosed that firm-knowledge is retrieval-only: every
artifact is auto-ingested into the tenant RAG index with a 1.25×
retrieval boost, but there is no SYNTHESIS layer that produces a
"firm POV" summary. A firm's institutional memory should compound;
a search index on its own doesn't.

This table stores the weekly-synthesised POVs the pipeline produces
from a tenant's own artifacts + edits + memories. Rows are draft by
default (``approved_at IS NULL``) and admin-approved before they
become retrieval-eligible — a deliberate guard against the LLM
inventing firm positions that nobody holds.

Revision ID: 060
Revises: 059
Create Date: 2026-04-20
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "060"
down_revision: Union[str, None] = "059"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "firm_knowledge_pov",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36),
            sa.ForeignKey("tenants.id"), nullable=False,
        ),
        sa.Column("industry", sa.String(64), nullable=False),
        sa.Column("topic", sa.String(128), nullable=False),
        sa.Column("pov_text", sa.Text, nullable=False),
        sa.Column(
            "supporting_artifact_ids", postgresql.JSONB,
            nullable=False, server_default="[]",
        ),
        sa.Column(
            "confidence", sa.Float, nullable=False, server_default="0.0",
        ),
        sa.Column(
            "generated_at", sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False,
        ),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by", sa.String(36), nullable=True),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("supersedes_id", sa.String(36), nullable=True),
        sa.Column("admin_note", sa.Text, nullable=True),
    )
    op.create_index(
        "ix_firm_knowledge_pov_tenant_id",
        "firm_knowledge_pov", ["tenant_id"],
    )
    op.create_index(
        "ix_firm_knowledge_pov_tenant_industry_topic",
        "firm_knowledge_pov",
        ["tenant_id", "industry", "topic"],
    )
    op.create_index(
        "ix_firm_knowledge_pov_approved",
        "firm_knowledge_pov",
        ["tenant_id", "industry", "approved_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_firm_knowledge_pov_approved", table_name="firm_knowledge_pov",
    )
    op.drop_index(
        "ix_firm_knowledge_pov_tenant_industry_topic",
        table_name="firm_knowledge_pov",
    )
    op.drop_index(
        "ix_firm_knowledge_pov_tenant_id", table_name="firm_knowledge_pov",
    )
    op.drop_table("firm_knowledge_pov")
