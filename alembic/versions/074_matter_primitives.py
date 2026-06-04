"""Phase H Week 1 — matter primitives.

Creates the five tables that anchor Phase H's dynamic-worker model:

* ``matters``                       — first-class matter entity (the unit of dynamic work)
* ``matter_workplans``              — agent's view of the matter (open items, blockers, decisions, deadlines)
* ``agent_initiative_decisions``    — audit log of every async-cycle "surface to user / don't" decision
* ``async_work_queue``              — durable queue for matter-scoped async work
* ``matter_conversation_links``     — many-to-many: conversations that touch a matter

Why these five together: they form one architectural unit. ``matters`` is the
entity, ``matter_workplans`` is its current state, ``async_work_queue`` is what
flows into it, ``agent_initiative_decisions`` is the audit trail of choices the
worker makes, and ``matter_conversation_links`` is the cross-conversation matter
view. None of them stand alone usefully; they ship together as Phase H Week 1.

RLS lives in migration 075 (paired). This migration just creates the tables.

See ``docs/architecture/phase_h_dynamic_workers.md`` for the full plan.

Revision ID: 074
Revises: 073
Create Date: 2026-05-10
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "074"
down_revision: Union[str, None] = "073"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    # -------------------------------------------------------------------
    # 1. matters — first-class matter entity
    # -------------------------------------------------------------------
    op.create_table(
        "matters",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("workspace_id", sa.String(36), nullable=True),
        # Entity identity — preserves the existing entity_type / entity_id
        # contract used across memory, vault, walls, etc.
        sa.Column("entity_type", sa.String(40), nullable=False),
        sa.Column("entity_id", sa.String(120), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        # Assignment + lifecycle
        sa.Column("assigned_agent_id", sa.String(64), nullable=True),
        sa.Column(
            "status", sa.String(20),
            nullable=False, server_default="active",
        ),
        sa.Column(
            "priority", sa.String(20),
            nullable=False, server_default="normal",
        ),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        # Async-work controls (per-matter customer-side knobs)
        sa.Column(
            "async_work_enabled", sa.Boolean,
            nullable=False, server_default=sa.text("true"),
        ),
        sa.Column(
            "proactive_surfacing_enabled", sa.Boolean,
            nullable=False, server_default=sa.text("true"),
        ),
        sa.Column("quiet_hours_start_utc", sa.Integer, nullable=True),
        sa.Column("quiet_hours_end_utc", sa.Integer, nullable=True),
        sa.Column(
            "max_proactive_messages_per_day", sa.Integer,
            nullable=False, server_default=sa.text("3"),
        ),
        # Touchpoints
        sa.Column("last_user_touch_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_agent_touch_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_proactive_message_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "tenant_id", "entity_type", "entity_id",
            name="uq_matter_entity",
        ),
    )
    op.create_index(
        "ix_matter_tenant_status",
        "matters",
        ["tenant_id", "status"],
    )
    op.create_index(
        "ix_matter_assigned_agent",
        "matters",
        ["tenant_id", "assigned_agent_id", "status"],
    )

    # -------------------------------------------------------------------
    # 2. matter_workplans — agent's view of the matter
    # -------------------------------------------------------------------
    op.create_table(
        "matter_workplans",
        sa.Column(
            "matter_id", sa.String(36),
            sa.ForeignKey("matters.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "tenant_id", sa.String(36),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # The agent's narrative state — short prose, regenerated each turn.
        sa.Column(
            "summary", sa.Text,
            nullable=False, server_default="",
        ),
        sa.Column(
            "next_planned_move", sa.Text,
            nullable=False, server_default="",
        ),
        # Structured state — JSONB lists, capped sizes documented per field.
        sa.Column(
            "open_items", postgresql.JSONB,
            nullable=False, server_default="[]",
        ),  # list of {item_id, description, status, blocker_id, deadline, owner, priority}
        sa.Column(
            "blockers", postgresql.JSONB,
            nullable=False, server_default="[]",
        ),  # list of {blocker_id, description, since, expected_resolution, source}
        sa.Column(
            "decisions", postgresql.JSONB,
            nullable=False, server_default="[]",
        ),  # capped at 50; older roll into summary
        sa.Column(
            "upcoming_deadlines", postgresql.JSONB,
            nullable=False, server_default="[]",
        ),
        sa.Column(
            "artifacts_produced", postgresql.JSONB,
            nullable=False, server_default="[]",
        ),  # capped at 20 most recent
        sa.Column(
            "delegated_work", postgresql.JSONB,
            nullable=False, server_default="[]",
        ),
        # Optimistic locking — every write reads + asserts revision.
        sa.Column(
            "revision", sa.Integer,
            nullable=False, server_default=sa.text("0"),
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_workplan_tenant",
        "matter_workplans",
        ["tenant_id"],
    )

    # -------------------------------------------------------------------
    # 3. agent_initiative_decisions — audit log of "reach out / don't"
    # -------------------------------------------------------------------
    op.create_table(
        "agent_initiative_decisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "matter_id", sa.String(36),
            sa.ForeignKey("matters.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("trigger_kind", sa.String(40), nullable=False),
        sa.Column(
            "trigger_payload", postgresql.JSONB,
            nullable=False, server_default="{}",
        ),
        sa.Column(
            "work_done_summary", sa.Text,
            nullable=False, server_default="",
        ),
        sa.Column("decision", sa.String(20), nullable=False),
        sa.Column(
            "decision_reason", sa.Text,
            nullable=False, server_default="",
        ),
        sa.Column("surfaced_via", sa.String(20), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    op.create_index(
        "ix_initiative_matter_created",
        "agent_initiative_decisions",
        ["matter_id", "created_at"],
    )
    op.create_index(
        "ix_initiative_tenant",
        "agent_initiative_decisions",
        ["tenant_id"],
    )

    # -------------------------------------------------------------------
    # 4. async_work_queue — durable queue for matter-scoped async work
    # -------------------------------------------------------------------
    op.create_table(
        "async_work_queue",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "tenant_id", sa.String(36),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "matter_id", sa.String(36),
            sa.ForeignKey("matters.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("agent_id", sa.String(64), nullable=False),
        sa.Column("trigger_kind", sa.String(40), nullable=False),
        sa.Column(
            "trigger_payload", postgresql.JSONB,
            nullable=False, server_default="{}",
        ),
        sa.Column(
            "status", sa.String(20),
            nullable=False, server_default="queued",
        ),
        sa.Column("claimed_by", sa.String(64), nullable=True),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "attempts", sa.Integer,
            nullable=False, server_default=sa.text("0"),
        ),
        sa.Column(
            "max_attempts", sa.Integer,
            nullable=False, server_default=sa.text("3"),
        ),
        sa.Column("last_error", sa.Text, nullable=True),
        sa.Column("initiative_decision_id", sa.String(36), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_queue_status_created",
        "async_work_queue",
        ["status", "created_at"],
    )
    op.create_index(
        "ix_queue_matter",
        "async_work_queue",
        ["matter_id", "status"],
    )
    op.create_index(
        "ix_queue_tenant",
        "async_work_queue",
        ["tenant_id"],
    )

    # -------------------------------------------------------------------
    # 5. matter_conversation_links — cross-conversation matter view
    # -------------------------------------------------------------------
    op.create_table(
        "matter_conversation_links",
        sa.Column(
            "matter_id", sa.String(36),
            sa.ForeignKey("matters.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "conversation_id", sa.String(36),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "tenant_id", sa.String(36),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "first_touched_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "last_touched_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "touch_count", sa.Integer,
            nullable=False, server_default=sa.text("1"),
        ),
    )
    op.create_index(
        "ix_link_matter_last",
        "matter_conversation_links",
        ["matter_id", "last_touched_at"],
    )
    op.create_index(
        "ix_link_conversation",
        "matter_conversation_links",
        ["conversation_id"],
    )
    op.create_index(
        "ix_link_tenant",
        "matter_conversation_links",
        ["tenant_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_link_tenant", table_name="matter_conversation_links")
    op.drop_index("ix_link_conversation", table_name="matter_conversation_links")
    op.drop_index("ix_link_matter_last", table_name="matter_conversation_links")
    op.drop_table("matter_conversation_links")

    op.drop_index("ix_queue_tenant", table_name="async_work_queue")
    op.drop_index("ix_queue_matter", table_name="async_work_queue")
    op.drop_index("ix_queue_status_created", table_name="async_work_queue")
    op.drop_table("async_work_queue")

    op.drop_index("ix_initiative_tenant", table_name="agent_initiative_decisions")
    op.drop_index("ix_initiative_matter_created", table_name="agent_initiative_decisions")
    op.drop_table("agent_initiative_decisions")

    op.drop_index("ix_workplan_tenant", table_name="matter_workplans")
    op.drop_table("matter_workplans")

    op.drop_index("ix_matter_assigned_agent", table_name="matters")
    op.drop_index("ix_matter_tenant_status", table_name="matters")
    op.drop_table("matters")
