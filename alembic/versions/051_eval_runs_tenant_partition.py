"""Eval runs tenant-partition composite index (PR5.F2 + F3).

The audit's #14 / #15 finding: ``AgentEvalRunRow`` already had a
nullable ``tenant_id`` column (good) but the regression-detection
query at ``eval/runner.py:_compute_regression`` neither filtered by
tenant nor used a composite index on the access pattern. Cross-tenant
baseline contamination meant one tenant's eval improvement could
flatten another's regression baseline.

This migration adds the ``(tenant_id, agent_id, prompt_hash, run_at)``
composite index so the now-tenant-scoped query is a single index
seek. The runner code change (filter by tenant_id when present) ships
alongside.

The audit also called out logging the ``judge_model_id`` so a switch
in judge-model-family is visible in the regression diff. The existing
``judge_model: String(64)`` column already serves this — F3 is a
docs-only fix on the runner side (ensure the column is always
populated).

Revision ID: 051
Revises: 050
Create Date: 2026-04-19
"""
from __future__ import annotations

from typing import Union

from alembic import op


revision: str = "051"
down_revision: Union[str, None] = "050"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_index(
        "ix_agent_eval_runs_tenant_agent_prompt_run_at",
        "agent_eval_runs",
        ["tenant_id", "agent_id", "prompt_hash", "run_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_agent_eval_runs_tenant_agent_prompt_run_at",
        table_name="agent_eval_runs",
    )
