"""Phase H Week 10 — usage_events.source for authoritative cost tagging.

Adds a ``source`` column to ``usage_events`` so async-work LLM calls
(initiative decider + sub-task runner) can be tagged separately from
chat traffic. Lets the per-tenant async-cost endpoint read real
billing instead of estimating from cycle count × baseline.

Source values today:

  * ``chat``           — user-facing chat turn (default; backwards-compat for existing rows)
  * ``async_work``     — Phase H async-work cycle (sub-task or initiative decider)
  * ``eval``           — eval-harness runs (offline + competitive)
  * ``shadow_test``    — A/B prompt-override shadow runs

NULL is treated as ``chat`` for back-compat. The column is indexed
alongside (tenant_id, created_at) for the rollup query the cost
endpoint uses.

Revision ID: 077
Revises: 076
Create Date: 2026-05-10
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "077"
down_revision: Union[str, None] = "076"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column(
        "usage_events",
        sa.Column("source", sa.String(20), nullable=True),
    )
    op.create_index(
        "ix_usage_tenant_source_created",
        "usage_events",
        ["tenant_id", "source", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_usage_tenant_source_created",
        table_name="usage_events",
    )
    op.drop_column("usage_events", "source")
