"""Add daily_briefs + daily_brief_preferences tables — Capability 5.

The audit diagnosed that Cyrenza has every primitive a proactive
assistant needs (watchers, connectors, firm knowledge, memory) but
the system never initiates. A real team member emails you before
you ask. This migration lands the persistence shape for that — one
preferences row per user (opt-in / channels / materiality floor /
suppression counters) and one brief row per delivery.

Revision ID: 062
Revises: 061
Create Date: 2026-04-20
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "062"
down_revision: Union[str, None] = "061"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "daily_brief_preferences",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36),
            sa.ForeignKey("tenants.id"), nullable=False,
        ),
        sa.Column(
            "user_id", sa.String(36),
            sa.ForeignKey("users.id"), nullable=False,
        ),
        sa.Column(
            "enabled", sa.Boolean,
            nullable=False, server_default="true",
        ),
        sa.Column(
            "channels", postgresql.JSONB,
            nullable=False, server_default='["email"]',
        ),
        sa.Column(
            "materiality_floor", sa.Integer,
            nullable=False, server_default="2",
        ),
        sa.Column(
            "consecutive_unopened", sa.Integer,
            nullable=False, server_default="0",
        ),
        sa.Column("snoozed_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("unsubscribed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False,
        ),
    )
    op.create_index(
        "ix_daily_brief_prefs_tenant_id",
        "daily_brief_preferences", ["tenant_id"],
    )
    op.create_index(
        "ix_daily_brief_prefs_unique",
        "daily_brief_preferences",
        ["tenant_id", "user_id"],
        unique=True,
    )

    op.create_table(
        "daily_briefs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36),
            sa.ForeignKey("tenants.id"), nullable=False,
        ),
        sa.Column(
            "user_id", sa.String(36),
            sa.ForeignKey("users.id"), nullable=False,
        ),
        sa.Column("workspace_id", sa.String(36), nullable=True),
        sa.Column(
            "generated_at", sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False,
        ),
        sa.Column(
            "items", postgresql.JSONB,
            nullable=False, server_default="[]",
        ),
        sa.Column("headline", sa.Text, nullable=False, server_default=""),
        sa.Column(
            "delivery_status", postgresql.JSONB,
            nullable=False, server_default="{}",
        ),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("opened_via", sa.String(16), nullable=True),
    )
    op.create_index(
        "ix_daily_briefs_tenant_id",
        "daily_briefs", ["tenant_id"],
    )
    op.create_index(
        "ix_daily_briefs_tenant_user_generated",
        "daily_briefs",
        ["tenant_id", "user_id", "generated_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_daily_briefs_tenant_user_generated", table_name="daily_briefs")
    op.drop_index("ix_daily_briefs_tenant_id", table_name="daily_briefs")
    op.drop_table("daily_briefs")
    op.drop_index("ix_daily_brief_prefs_unique", table_name="daily_brief_preferences")
    op.drop_index("ix_daily_brief_prefs_tenant_id", table_name="daily_brief_preferences")
    op.drop_table("daily_brief_preferences")
