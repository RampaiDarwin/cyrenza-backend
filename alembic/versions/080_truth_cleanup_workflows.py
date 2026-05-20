"""Phase A truth cleanup for workflows.

Removes the legacy orchestration replay tables from the live schema,
strips the dead ``execution_phases`` key from workflow revision specs,
and adds a dedicated catalog-fork lineage column so
``source_conversation_id`` only means chat-origin lineage.

Revision ID: 080
Revises: 079
Create Date: 2026-05-14
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "080"
down_revision: Union[str, None] = "079"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    op.add_column(
        "workflows",
        sa.Column("forked_from_workflow_id", sa.String(128), nullable=True),
    )
    op.create_index(
        "ix_workflows_forked_from_workflow_id",
        "workflows",
        ["forked_from_workflow_id"],
    )

    if dialect == "postgresql":
        # workflow_revisions.spec is `json` (not `jsonb`); the `?` and `-`
        # operators only work on jsonb. Cast at the boundaries so the
        # migration runs on either column type.
        op.execute(
            "UPDATE workflow_revisions "
            "SET spec = (spec::jsonb - 'execution_phases')::json "
            "WHERE spec::jsonb ? 'execution_phases'"
        )
    elif dialect == "sqlite":
        op.execute(
            "UPDATE workflow_revisions "
            "SET spec = json_remove(spec, '$.execution_phases') "
            "WHERE json_extract(spec, '$.execution_phases') IS NOT NULL"
        )

    # Historical orchestration replay was pre-production scaffolding.
    # Use IF EXISTS because older local databases were not all created
    # from the same early migration sequence.
    op.execute("DROP TABLE IF EXISTS execution_phase_logs")
    op.execute("DROP TABLE IF EXISTS execution_plans")


def downgrade() -> None:
    op.create_table(
        "execution_plans",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("conversation_id", sa.String(36), sa.ForeignKey("conversations.id"), nullable=False),
        sa.Column("agent_id", sa.String(100), nullable=False),
        sa.Column("request_text", sa.Text(), nullable=False),
        sa.Column("complexity_score", sa.Float(), nullable=False),
        sa.Column("phases_json", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(20), nullable=True),
        sa.Column("current_phase_id", sa.String(50), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=True),
        sa.Column("duration_ms", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_plans_conversation", "execution_plans", ["conversation_id"])
    op.create_index("ix_execution_plans_tenant_id", "execution_plans", ["tenant_id"])

    op.create_table(
        "execution_phase_logs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("conversation_id", sa.String(36), sa.ForeignKey("conversations.id"), nullable=False),
        sa.Column("execution_id", sa.String(36), sa.ForeignKey("execution_plans.id"), nullable=False),
        sa.Column("phase_id", sa.String(50), nullable=False),
        sa.Column("phase_type", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("output", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("tool_calls", sa.JSON(), nullable=True),
        sa.Column("tokens_used", sa.Integer(), nullable=True),
        sa.Column("duration_ms", sa.Float(), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=True),
        sa.Column("compensation_applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_phase_logs_execution", "execution_phase_logs", ["execution_id"])
    op.create_index("ix_execution_phase_logs_tenant_id", "execution_phase_logs", ["tenant_id"])

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            "UPDATE workflow_revisions "
            "SET spec = jsonb_set(spec, '{execution_phases}', 'null'::jsonb, true) "
            "WHERE NOT (spec ? 'execution_phases')"
        )
    elif bind.dialect.name == "sqlite":
        op.execute(
            "UPDATE workflow_revisions "
            "SET spec = json_set(spec, '$.execution_phases', NULL) "
            "WHERE json_extract(spec, '$.execution_phases') IS NULL"
        )

    op.drop_index("ix_workflows_forked_from_workflow_id", table_name="workflows")
    op.drop_column("workflows", "forked_from_workflow_id")
