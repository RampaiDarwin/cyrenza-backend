"""Add daily_spend_usd_limit column to tenant_quotas (Phase A5).

Phase A5 introduces a per-tenant daily LLM-spend circuit breaker. The
pre-flight check raises HTTP 402 once rolling-24h spend on
``UsageEventRow.cost_usd`` hits this value. NULL means "use the
global default" from ``settings.tenant_daily_spend_usd_default``.

The rolling 24h aggregation uses the existing
``ix_usage_tenant_created`` index on ``usage_events`` so no new
secondary index is needed here.

Revision ID: 033
Revises: 032
Create Date: 2026-04-16
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "033"
down_revision: Union[str, None] = "032"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column(
        "tenant_quotas",
        sa.Column(
            "daily_spend_usd_limit", sa.Float(),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("tenant_quotas", "daily_spend_usd_limit")
