"""Routing tuner — per-tenant thresholds + proposal queue (PR7).

CLAUDE.md described ``learning/routing_tuner.py`` as the closed-loop
component that aggregates ``RoutingDecisionRow`` audits into proposed
threshold deltas; the audit found the module didn't exist on disk.
PR7 builds it end-to-end. The two new tables back the workflow:

  * ``tenant_routing_thresholds`` — per-tenant override of the
    global ``settings.routing_*_threshold`` values. The router reads
    this row first; falls through to settings when absent. One row
    per tenant.
  * ``routing_threshold_proposals`` — append-only proposal queue
    populated by the weekly aggregate job. Admins approve or
    reject each proposal; approval writes / updates the matching
    ``tenant_routing_thresholds`` row.

Revision ID: 053
Revises: 052
Create Date: 2026-04-19
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "053"
down_revision: Union[str, None] = "052"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "tenant_routing_thresholds",
        sa.Column("tenant_id", sa.String(36), primary_key=True),
        sa.Column("high_threshold", sa.Float, nullable=True),
        sa.Column("medium_threshold", sa.Float, nullable=True),
        sa.Column("noisy_threshold", sa.Float, nullable=True),
        sa.Column("relative_margin", sa.Float, nullable=True),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column("updated_by_user_id", sa.String(36), nullable=True),
    )

    op.create_table(
        "routing_threshold_proposals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False, index=True),
        sa.Column("proposed_deltas", sa.JSON, nullable=False),
        sa.Column("evidence", sa.JSON, nullable=False),
        sa.Column(
            "status", sa.String(16), nullable=False,
            server_default="pending",
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column("decided_by", sa.String(36), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_reason", sa.String(500), nullable=True),
    )
    op.create_index(
        "ix_routing_threshold_proposals_tenant_status",
        "routing_threshold_proposals",
        ["tenant_id", "status"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_routing_threshold_proposals_tenant_status",
        table_name="routing_threshold_proposals",
    )
    op.drop_table("routing_threshold_proposals")
    op.drop_table("tenant_routing_thresholds")
