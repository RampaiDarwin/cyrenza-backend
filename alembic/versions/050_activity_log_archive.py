"""ActivityLogRow retention archive (PR5.F1).

Pre-fix the ``activity_log`` table grew unbounded — only the GDPR
purge endpoint trimmed it, and only for the affected user. The audit
flagged this as a long-tail storage cost issue.

This migration adds:
  * ``activity_log.archived_at`` — set when the daily retention job
    moves a row to the archive table.
  * ``activity_log_archive`` — new table that mirrors the schema of
    ``activity_log`` and receives ``immutable=true`` rows that age out
    of the live table (so the GDPR / compliance audit trail survives
    even after the operational rows are purged).

The actual deletion + archive job is in
``cyrenza/scheduler/runner.py`` (``purge_activity_logs``); it runs
daily at 03:00 UTC and is gated by ``settings.activity_log_retention_days``
(default 365).

Revision ID: 050
Revises: 049
Create Date: 2026-04-19
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "050"
down_revision: Union[str, None] = "049"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column(
        "activity_log",
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_activity_log_archived_at",
        "activity_log",
        ["archived_at"],
    )

    op.create_table(
        "activity_log_archive",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False, index=True),
        sa.Column("actor_id", sa.String(36), nullable=False),
        sa.Column("actor_email", sa.String(255), server_default=""),
        sa.Column("action", sa.String(50), nullable=False),
        sa.Column("resource_type", sa.String(50), server_default=""),
        sa.Column("resource_id", sa.String(36), nullable=True),
        sa.Column("details", sa.JSON, nullable=True),
        sa.Column("immutable", sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "archived_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    op.create_index(
        "ix_activity_log_archive_tenant_created",
        "activity_log_archive",
        ["tenant_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_activity_log_archive_tenant_created", table_name="activity_log_archive")
    op.drop_table("activity_log_archive")
    op.drop_index("ix_activity_log_archived_at", table_name="activity_log")
    op.drop_column("activity_log", "archived_at")
