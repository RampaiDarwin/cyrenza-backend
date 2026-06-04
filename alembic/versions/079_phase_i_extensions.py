"""Phase I — five extensions on top of Phase H matter primitives.

  * Engagement KPIs (capability A)        — adds ``matter_kpi_snapshots``
    for daily rollups; reads from the audit log so live KPIs don't
    require any column on the matter row itself.

  * Customer-facing matter sharing (B)    — adds ``matter_shares`` for
    time-bounded, revocable external links. The token + redaction
    contract live on this row.

  * Predictive surfacing (C)              — adds
    ``tenant_surfacing_thresholds`` so the initiative decider can
    read per-tenant learned ceilings instead of hand-coded constants.
    Hand-coded values stay the default; rows here override.

  * Multi-agent co-owners (D)             — adds ``matter_owners`` as a
    sidecar (matter_id, agent_id, role). The existing
    ``MatterRow.assigned_agent_id`` stays as the *primary* owner.
    Co-owner rows extend it without breaking the single-owner contract
    that Phase H.5 built. Roles: primary | co_owner | observer.

  * Cross-matter intelligence (E)         — no new table. Reads matters
    + workplans in aggregate and writes findings as
    ``MemoryRow(memory_type='cross_matter_finding', scope='workspace')``
    so the recall surface picks them up naturally.

Revision ID: 079
Revises: 078
Create Date: 2026-05-10
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "079"
down_revision: Union[str, None] = "078"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    # ---------------------------------------------------------------
    # A — matter_kpi_snapshots: daily KPI rollups per matter.
    # ---------------------------------------------------------------
    op.create_table(
        "matter_kpi_snapshots",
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
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cycles_run", sa.Integer, nullable=False, server_default="0"),
        sa.Column("surfaces_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column(
            "surfaces_acked_count", sa.Integer, nullable=False, server_default="0",
        ),
        sa.Column(
            "surfaces_dismissed_under_60s", sa.Integer,
            nullable=False, server_default="0",
        ),
        sa.Column(
            "followons_promised", sa.Integer, nullable=False, server_default="0",
        ),
        sa.Column(
            "followons_delivered", sa.Integer, nullable=False, server_default="0",
        ),
        sa.Column(
            "followons_failed", sa.Integer, nullable=False, server_default="0",
        ),
        sa.Column("cost_chat_usd", sa.Float, nullable=False, server_default="0.0"),
        sa.Column(
            "cost_async_work_usd", sa.Float, nullable=False, server_default="0.0",
        ),
        sa.Column(
            "delegations_count", sa.Integer, nullable=False, server_default="0",
        ),
        sa.Column(
            "errors_count", sa.Integer, nullable=False, server_default="0",
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    op.create_index(
        "ix_kpi_matter_period",
        "matter_kpi_snapshots",
        ["matter_id", "period_start"],
    )
    op.create_index(
        "ix_kpi_tenant_period",
        "matter_kpi_snapshots",
        ["tenant_id", "period_start"],
    )

    # ---------------------------------------------------------------
    # B — matter_shares: time-bounded external read access.
    # ---------------------------------------------------------------
    op.create_table(
        "matter_shares",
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
        # SHA-256 hash of the raw token. Raw token shown to creator
        # exactly once at create time; never stored.
        sa.Column("token_hash", sa.String(64), unique=True, nullable=False),
        # 'client' | 'opposing_counsel' | 'regulator' | 'partner_firm' | 'other'
        sa.Column("audience_label", sa.String(40), nullable=False),
        # Optional human-friendly label of who's invited.
        sa.Column("invited_label", sa.String(200), nullable=True),
        # Permissions JSONB. Keys: include_workplan, include_artifacts,
        # include_recent_activity, include_decisions, include_memories.
        # Default: workplan + artifacts only; everything else opt-in.
        sa.Column(
            "permissions", sa.dialects.postgresql.JSONB().with_variant(
                sa.JSON(), "sqlite",
            ),
            nullable=False, server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_by_user_id", sa.String(36), nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "revoked_at", sa.DateTime(timezone=True), nullable=True,
        ),
        sa.Column(
            "revoked_by_user_id", sa.String(36), nullable=True,
        ),
        sa.Column(
            "last_viewed_at", sa.DateTime(timezone=True), nullable=True,
        ),
        sa.Column(
            "view_count", sa.Integer, nullable=False, server_default="0",
        ),
    )
    op.create_index(
        "ix_matter_shares_matter",
        "matter_shares",
        ["matter_id"],
    )
    op.create_index(
        "ix_matter_shares_tenant",
        "matter_shares",
        ["tenant_id"],
    )

    # ---------------------------------------------------------------
    # C — tenant_surfacing_thresholds: learned per-tenant ceilings.
    # ---------------------------------------------------------------
    op.create_table(
        "tenant_surfacing_thresholds",
        sa.Column(
            "tenant_id", sa.String(36),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        # The three ceilings the decider currently hand-codes. NULL =
        # use the global default; a value here overrides per-tenant.
        sa.Column("surface_rate_ceiling", sa.Float, nullable=True),
        sa.Column("auto_dismiss_ceiling", sa.Float, nullable=True),
        sa.Column(
            "max_surfaces_per_matter_ceiling", sa.Integer, nullable=True,
        ),
        # Observed-rate snapshot from the last nightly recompute.
        sa.Column("observed_surface_rate", sa.Float, nullable=True),
        sa.Column("observed_auto_dismiss_rate", sa.Float, nullable=True),
        sa.Column(
            "observed_max_surfaces_per_matter", sa.Integer, nullable=True,
        ),
        sa.Column(
            "ack_count_window", sa.Integer, nullable=False, server_default="0",
        ),
        sa.Column(
            "last_recomputed_at", sa.DateTime(timezone=True), nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )

    # ---------------------------------------------------------------
    # D — matter_owners: sidecar for co-ownership.
    # ---------------------------------------------------------------
    op.create_table(
        "matter_owners",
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
        # primary | co_owner | observer
        # primary mirrors MatterRow.assigned_agent_id (one per matter).
        # co_owner is a peer of primary on cross-domain matters.
        # observer reads matter state but doesn't run cycles.
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    op.create_index(
        "ix_matter_owners_unique",
        "matter_owners",
        ["matter_id", "agent_id"],
        unique=True,
    )
    op.create_index(
        "ix_matter_owners_tenant",
        "matter_owners",
        ["tenant_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_matter_owners_tenant", table_name="matter_owners")
    op.drop_index("ix_matter_owners_unique", table_name="matter_owners")
    op.drop_table("matter_owners")

    op.drop_table("tenant_surfacing_thresholds")

    op.drop_index("ix_matter_shares_tenant", table_name="matter_shares")
    op.drop_index("ix_matter_shares_matter", table_name="matter_shares")
    op.drop_table("matter_shares")

    op.drop_index("ix_kpi_tenant_period", table_name="matter_kpi_snapshots")
    op.drop_index("ix_kpi_matter_period", table_name="matter_kpi_snapshots")
    op.drop_table("matter_kpi_snapshots")
