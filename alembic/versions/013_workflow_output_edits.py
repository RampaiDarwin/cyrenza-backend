"""Workflow output edits — data capture for Slice 4 (edit-as-feedback).

Adds `workflow_output_edits` table that captures when a user edits the
content of an assistant message produced by a workflow run. No learning
logic — just records THAT an edit happened and lightweight diff stats.

Revision ID: 013
Revises: 012
"""
from typing import Union

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision: str = "013"
down_revision: Union[str, None] = "012"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "workflow_output_edits",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.String(36),
            sa.ForeignKey("tenants.id"),
            nullable=False,
        ),
        sa.Column(
            "workflow_id",
            sa.String(36),
            sa.ForeignKey("workflows.id"),
            nullable=False,
        ),
        sa.Column(
            "run_id",
            sa.String(36),
            sa.ForeignKey("workflow_runs.id"),
            nullable=False,
        ),
        sa.Column(
            "message_id",
            sa.String(36),
            sa.ForeignKey("messages.id"),
            nullable=False,
        ),
        sa.Column("edited_by", sa.String(36), nullable=False),
        sa.Column("original_length", sa.Integer, server_default="0"),
        sa.Column("edited_length", sa.Integer, server_default="0"),
        sa.Column("diff_summary", JSONB, server_default="{}"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_wf_edits_tenant_id",
        "workflow_output_edits",
        ["tenant_id"],
    )
    op.create_index(
        "ix_wf_edits_workflow",
        "workflow_output_edits",
        ["workflow_id"],
    )
    op.create_index(
        "ix_wf_edits_run",
        "workflow_output_edits",
        ["run_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_wf_edits_run", table_name="workflow_output_edits")
    op.drop_index("ix_wf_edits_workflow", table_name="workflow_output_edits")
    op.drop_index("ix_wf_edits_tenant_id", table_name="workflow_output_edits")
    op.drop_table("workflow_output_edits")
