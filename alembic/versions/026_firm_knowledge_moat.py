"""Firm Knowledge Moat — Tranche 8 schema.

Adds the three-loop infrastructure for the firm knowledge moat:

Loop A (Artifact → Knowledge)
  * ``tenant_quotas`` gains per-tenant firm-knowledge settings:
    ``firm_knowledge_auto_index``, ``firm_knowledge_retention_days``,
    ``firm_knowledge_discoverable_by``.

Loop B (Edit → Refinement)
  * New table ``tenant_prompt_overrides`` — clustered edit patterns
    become prompt-override candidates; approved candidates get
    injected into matching agents' system prompts.

Loop C (Correction → Memory)
  * ``memories`` gains ``scope`` (conversation/workspace/tenant),
    ``trigger`` (source of the memory — user_correction, extraction,
    consolidation, remember_tool), and ``auto_generated`` (True when
    the memory was created by the automatic extraction pipeline
    rather than an explicit agent/tool call).

Everything additive — no destructive changes. Downgrade drops the
new columns + table.

Revision ID: 026
Revises: 025
Create Date: 2026-04-16
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "026"
down_revision: Union[str, None] = "025"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    # --- Loop A — tenant_quotas.firm_knowledge_* ---
    op.add_column(
        "tenant_quotas",
        sa.Column(
            "firm_knowledge_auto_index", sa.Boolean(),
            nullable=False, server_default=sa.false(),
        ),
    )
    op.add_column(
        "tenant_quotas",
        sa.Column(
            "firm_knowledge_retention_days", sa.Integer(),
            nullable=False, server_default="365",
        ),
    )
    op.add_column(
        "tenant_quotas",
        sa.Column(
            "firm_knowledge_discoverable_by", sa.String(length=32),
            nullable=False, server_default="tenant_wide",
        ),
    )

    # --- Loop B — tenant_prompt_overrides ---
    op.create_table(
        "tenant_prompt_overrides",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36),
            sa.ForeignKey("tenants.id"),
            nullable=False, index=True,
        ),
        sa.Column("agent_id_pattern", sa.String(100), nullable=True),
        sa.Column("pattern", sa.String(500), nullable=False),
        sa.Column("override_text", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0.5"),
        sa.Column(
            "status", sa.String(16),
            nullable=False, server_default="candidate",
        ),
        sa.Column("supporting_edit_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("source_cluster_id", sa.String(64), nullable=True),
        sa.Column("approved_by", sa.String(36), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejected_reason", sa.String(500), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    op.create_index(
        "ix_tenant_prompt_overrides_tenant_status",
        "tenant_prompt_overrides", ["tenant_id", "status"],
    )
    op.create_index(
        "ix_tenant_prompt_overrides_cluster",
        "tenant_prompt_overrides", ["source_cluster_id"],
    )

    # --- Loop C — memories table extensions ---
    op.add_column(
        "memories",
        sa.Column(
            "scope", sa.String(16),
            nullable=False, server_default="workspace",
        ),
    )
    op.add_column(
        "memories",
        sa.Column("trigger", sa.String(32), nullable=True),
    )
    op.add_column(
        "memories",
        sa.Column(
            "auto_generated", sa.Boolean(),
            nullable=False, server_default=sa.false(),
        ),
    )
    op.create_index(
        "ix_memories_tenant_scope",
        "memories", ["tenant_id", "scope"],
    )


def downgrade() -> None:
    op.drop_index("ix_memories_tenant_scope", table_name="memories")
    op.drop_column("memories", "auto_generated")
    op.drop_column("memories", "trigger")
    op.drop_column("memories", "scope")

    op.drop_index(
        "ix_tenant_prompt_overrides_cluster",
        table_name="tenant_prompt_overrides",
    )
    op.drop_index(
        "ix_tenant_prompt_overrides_tenant_status",
        table_name="tenant_prompt_overrides",
    )
    op.drop_table("tenant_prompt_overrides")

    op.drop_column("tenant_quotas", "firm_knowledge_discoverable_by")
    op.drop_column("tenant_quotas", "firm_knowledge_retention_days")
    op.drop_column("tenant_quotas", "firm_knowledge_auto_index")
