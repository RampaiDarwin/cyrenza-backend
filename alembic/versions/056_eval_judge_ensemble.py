"""Eval judge ensemble — store per-judge breakdowns (Plan-3 Item #5).

The audit's Finding #15 surfaced single-judge bias: the eval harness
runs one judge model (default ``claude-opus-4-6``) per response. When
that judge gets retrained or replaced, the entire leaderboard shifts
in ways indistinguishable from real agent regressions.

PR5 (migration 051) added ``judge_model`` for *visibility* into which
judge produced each row. This migration adds ``judge_models JSONB`` so
the runner can persist the per-judge breakdown when running the trio
(Anthropic + OpenAI + Google), and the existing ``composite_score``
becomes the median of the trio's per-judge composites that did not
raise ``parse_issue``.

Old rows have ``judge_model`` set + ``judge_models = NULL``; reports
handle both shapes. No backfill required.

Revision ID: 056
Revises: 055
Create Date: 2026-04-19
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "056"
down_revision: Union[str, None] = "055"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.add_column(
        "agent_eval_runs",
        sa.Column("judge_models", postgresql.JSONB, nullable=True),
    )


def downgrade() -> None:
    op.drop_column("agent_eval_runs", "judge_models")
