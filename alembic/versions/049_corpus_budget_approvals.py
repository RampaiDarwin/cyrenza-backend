"""Corpus-budget approval table (Tier E5).

A corpus-scale ``vault_analyze_corpus`` run on 10K+ documents projects
thousands of dollars of LLM spend, which the default per-tenant daily
cap rejects 50–200× over. Before this migration the only workaround
was raising the tenant's ``daily_spend_usd_limit`` wholesale — which
leaves the elevated cap live indefinitely.

The new ``corpus_budget_approvals`` table is the targeted override:
an admin posts a single-use approval for ``$X``, the admission gate
honours it in place of the daily cap on the next corpus run, and the
row flips ``status='consumed'`` so it can't be reused. Expires in 7
days by default.

Schema matches the admission-path access pattern: indexed on
``(tenant_id, status, expires_at)`` so the common gate read is a
point lookup. No FK to ``corpus_runs`` on ``corpus_run_id`` — we
allow admin to pre-approve a budget before the corpus row exists,
which mirrors how ``CorpusRunRow.stream_id`` handles "row created
ahead of the resource".

Revision ID: 049
Revises: 048
Create Date: 2026-04-18
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "049"
# E5 shipped first operationally but E1's 048_corpus_runs now sits
# in the chain — re-parented here so alembic applies 047 → 048 → 049
# in order.
down_revision: Union[str, None] = "048"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "corpus_budget_approvals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False, index=True),
        sa.Column("corpus_run_id", sa.String(36), nullable=True),
        sa.Column("budget_usd", sa.Float, nullable=False),
        sa.Column("approved_by_user_id", sa.String(36), nullable=False),
        sa.Column(
            "status", sa.String(20),
            nullable=False, server_default="active",
        ),
        sa.Column(
            "expires_at", sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column(
            "consumed_at", sa.DateTime(timezone=True),
            nullable=True,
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
    op.create_index(
        "ix_corpus_budget_approvals_active",
        "corpus_budget_approvals",
        ["tenant_id", "status", "expires_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_corpus_budget_approvals_active",
        table_name="corpus_budget_approvals",
    )
    op.drop_table("corpus_budget_approvals")
