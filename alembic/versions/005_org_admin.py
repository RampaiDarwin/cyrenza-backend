"""Add enabled_industries, invitations, activity_log.

Revision ID: 005
Revises: 004
Create Date: 2026-04-04
"""
from typing import Union
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "005"
down_revision: str | None = "004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Add enabled_industries to tenants
    op.add_column("tenants", sa.Column("enabled_industries", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb")))

    # Invitations table
    op.create_table(
        "invitations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("role", sa.String(20), server_default="member"),
        sa.Column("invited_by", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("token", sa.String(100), unique=True, nullable=False),
        sa.Column("status", sa.String(20), server_default="pending"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_invitations_tenant_email", "invitations", ["tenant_id", "email"])
    op.create_index("ix_invitations_token", "invitations", ["token"], unique=True)

    # Activity log table
    op.create_table(
        "activity_log",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("actor_id", sa.String(36), nullable=False),
        sa.Column("actor_email", sa.String(255), server_default=""),
        sa.Column("action", sa.String(50), nullable=False),
        sa.Column("resource_type", sa.String(50), server_default=""),
        sa.Column("resource_id", sa.String(36), nullable=True),
        sa.Column("details", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_activity_tenant_created", "activity_log", ["tenant_id", "created_at"])
    op.create_index("ix_activity_tenant_action", "activity_log", ["tenant_id", "action"])


def downgrade() -> None:
    op.drop_table("activity_log")
    op.drop_table("invitations")
    op.drop_column("tenants", "enabled_industries")
