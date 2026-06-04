"""Workflows — saved, parameterized procedures users can re-run.

Adds three tables for the Cyrenza Workflows feature:

  - `workflows`           : the top-level object (one row per saved workflow)
  - `workflow_revisions`  : immutable spec snapshots
  - `workflow_runs`       : per-execution audit log

The data model is documented inline on each ORM class in
`cyrenza/models.py`. The execution path reuses the existing chat
pipeline (`run_pipeline`) — workflows do not introduce a new runtime;
they construct synthetic ChatRequests from saved specs and pass them
through the pipeline.

Note: the sqlite dev DB (cyrenza_dev.db) is not alembic-managed and is
patched directly via CREATE TABLE alongside this migration using the
same pattern as prior migrations.

Revision ID: 012
Revises: 011
Create Date: 2026-04-10
"""
from typing import Union
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "012"
down_revision: str | None = "011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ----- workflows -----
    op.create_table(
        "workflows",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False,
        ),
        sa.Column(
            "workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False,
        ),
        sa.Column(
            "created_by", sa.String(36), sa.ForeignKey("users.id"), nullable=False,
        ),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("icon", sa.String(50), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("current_revision_id", sa.String(36), nullable=True),
        sa.Column("source_conversation_id", sa.String(36), nullable=True),
        sa.Column("run_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_workflows_workspace", "workflows", ["workspace_id"])
    op.create_index(
        "ix_workflows_tenant_status", "workflows", ["tenant_id", "status"],
    )
    op.create_index(
        "ix_workflows_workspace_last_run", "workflows",
        ["workspace_id", "last_run_at"],
    )
    op.create_index("ix_workflows_tenant_id", "workflows", ["tenant_id"])

    # ----- workflow_revisions -----
    op.create_table(
        "workflow_revisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "workflow_id", sa.String(36), sa.ForeignKey("workflows.id"), nullable=False,
        ),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column(
            "created_by", sa.String(36), sa.ForeignKey("users.id"), nullable=False,
        ),
        sa.Column("change_note", sa.String(500), nullable=False, server_default=""),
        sa.Column(
            "spec", sa.JSON(), nullable=False, server_default=sa.text("'{}'"),
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_wf_revisions_workflow", "workflow_revisions", ["workflow_id"],
    )
    op.create_index(
        "ix_wf_revisions_workflow_number",
        "workflow_revisions",
        ["workflow_id", "revision_number"],
        unique=True,
    )

    # ----- workflow_runs -----
    op.create_table(
        "workflow_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False,
        ),
        sa.Column(
            "workflow_id", sa.String(36), sa.ForeignKey("workflows.id"), nullable=False,
        ),
        sa.Column(
            "revision_id", sa.String(36), sa.ForeignKey("workflow_revisions.id"),
            nullable=False,
        ),
        sa.Column(
            "triggered_by", sa.String(36), sa.ForeignKey("users.id"), nullable=False,
        ),
        sa.Column(
            "trigger_type", sa.String(20), nullable=False, server_default="manual",
        ),
        sa.Column(
            "status", sa.String(20), nullable=False, server_default="queued",
        ),
        sa.Column(
            "started_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Float(), nullable=False, server_default="0"),
        sa.Column("conversation_id", sa.String(36), nullable=True),
        sa.Column("execution_id", sa.String(36), nullable=True),
        sa.Column("output_message_id", sa.String(36), nullable=True),
        sa.Column(
            "input_params", sa.JSON(), nullable=False, server_default=sa.text("'{}'"),
        ),
        sa.Column("cost_usd", sa.Float(), nullable=False, server_default="0"),
        sa.Column("total_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index(
        "ix_wf_runs_workflow_created", "workflow_runs",
        ["workflow_id", "created_at"],
    )
    op.create_index(
        "ix_wf_runs_tenant_status", "workflow_runs", ["tenant_id", "status"],
    )
    op.create_index("ix_wf_runs_workflow_id", "workflow_runs", ["workflow_id"])
    op.create_index("ix_wf_runs_tenant_id", "workflow_runs", ["tenant_id"])


def downgrade() -> None:
    op.drop_index("ix_wf_runs_tenant_id", table_name="workflow_runs")
    op.drop_index("ix_wf_runs_workflow_id", table_name="workflow_runs")
    op.drop_index("ix_wf_runs_tenant_status", table_name="workflow_runs")
    op.drop_index("ix_wf_runs_workflow_created", table_name="workflow_runs")
    op.drop_table("workflow_runs")

    op.drop_index("ix_wf_revisions_workflow_number", table_name="workflow_revisions")
    op.drop_index("ix_wf_revisions_workflow", table_name="workflow_revisions")
    op.drop_table("workflow_revisions")

    op.drop_index("ix_workflows_tenant_id", table_name="workflows")
    op.drop_index("ix_workflows_workspace_last_run", table_name="workflows")
    op.drop_index("ix_workflows_tenant_status", table_name="workflows")
    op.drop_index("ix_workflows_workspace", table_name="workflows")
    op.drop_table("workflows")
