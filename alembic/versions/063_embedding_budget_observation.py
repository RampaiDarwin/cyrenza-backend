"""Extend tenant_embedding_budgets with observation + per-tenant override.

Capability 1 follow-up — ship the surfaces operators need to judge
readiness for the ``vault_embedding_budget_enforced`` flag flip
without waiting for the global flip.

Adds:
  * ``enforcement_enabled`` — per-tenant override. NULL defers to
    the global setting. True/False lets ops flip a design-partner
    ahead of, or leave a heavy user behind, the global transition.
  * ``would_have_rejected_count`` — shadow-mode rejection counter.
    Incremented on every over-cap request regardless of enforcement
    state, so the admin dashboard shows real blocking volume before
    enforcement fires.

Revision ID: 063
Revises: 062
Create Date: 2026-04-20
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "063"
down_revision: Union[str, None] = "062"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column(
        "tenant_embedding_budgets",
        sa.Column("enforcement_enabled", sa.Boolean, nullable=True),
    )
    op.add_column(
        "tenant_embedding_budgets",
        sa.Column(
            "would_have_rejected_count", sa.Integer,
            nullable=False, server_default="0",
        ),
    )


def downgrade() -> None:
    op.drop_column("tenant_embedding_budgets", "would_have_rejected_count")
    op.drop_column("tenant_embedding_budgets", "enforcement_enabled")
