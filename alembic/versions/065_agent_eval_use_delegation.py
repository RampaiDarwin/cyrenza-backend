"""Add use_delegation column to agent_eval_runs for delegate_agent A/B.

T-AE Phase 0 P0.6 — scaffolding to measure whether the
``delegate_agent`` tool (agent-to-agent consultation) actually
improves artifact quality vs a single-agent + long-context
baseline. Harvey explicitly rejected sub-agent architectures; our
CONSULT-marker + delegation design is architecturally clever but
unvalidated. Without data, keeping the tool default-on across all
verticals is speculative.

The new column records which branch produced each persisted eval
score:

  * ``True``  — this run had delegation ENABLED; delegate_agent
                could be called by the eval agent.
  * ``False`` — this run had delegation DISABLED via a ContextVar
                kill-switch; delegate_agent returned a no-op.
  * NULL     — back-compat. Rows written before this migration
                never tracked the branch; reporting treats them as
                "unknown" and excludes them from the A/B delta.

The reporting path aggregates per (tenant, agent, prompt_hash)
within a rolling window and computes the median composite delta
(with-delegation minus without-delegation). When the delta is
<5% for a vertical, the kill criteria in docs/architecture/…
mandate disabling delegation for that vertical.

Revision ID: 065
Revises: 064
Create Date: 2026-04-24
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "065"
down_revision: Union[str, None] = "064"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column(
        "agent_eval_runs",
        sa.Column("use_delegation", sa.Boolean, nullable=True),
    )
    # Index supports the A/B aggregation query in
    # cyrenza.eval.reports.compute_delegation_ab_delta which filters
    # by (agent_id, use_delegation, run_at) and computes median
    # composites per branch.
    op.create_index(
        "ix_agent_eval_runs_agent_delegation_run_at",
        "agent_eval_runs",
        ["agent_id", "use_delegation", "run_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_agent_eval_runs_agent_delegation_run_at",
        table_name="agent_eval_runs",
    )
    op.drop_column("agent_eval_runs", "use_delegation")
