"""Shadow-test infrastructure (PR6).

CLAUDE.md describes ``learning/shadow_tester.py`` as the
"preferred rehearsal mechanism" for prompt-override changes — but
the audit found the module didn't exist. PR6 builds it end-to-end.

The two new tables are an A/B-test ledger:

  * ``shadow_tests``   — one row per active test. Holds the
    baseline + candidate ``TenantPromptOverrideRow`` references and
    the lifecycle status (``active`` / ``promoted`` / ``abandoned``).
    Indexed on ``(tenant_id, agent_id, status)`` for the per-request
    "is there an active test?" lookup.
  * ``shadow_diffs``   — one row per dual-emitted message. Holds
    the baseline + candidate outputs, the structural diff score,
    and a tool-call diff payload. Indexed on
    ``(shadow_test_id, created_at)`` for the admin diffs view.

Revision ID: 052
Revises: 051
Create Date: 2026-04-19
"""
from __future__ import annotations

from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "052"
down_revision: Union[str, None] = "051"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "shadow_tests",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("tenant_id", sa.String(36), nullable=False, index=True),
        sa.Column("agent_id", sa.String(100), nullable=False, index=True),
        sa.Column("baseline_overrides", sa.JSON, nullable=True),
        sa.Column("candidate_overrides", sa.JSON, nullable=True),
        sa.Column(
            "status", sa.String(16), nullable=False,
            server_default="active",
        ),
        sa.Column("sample_size_target", sa.Integer, nullable=False, server_default="50"),
        sa.Column("samples_recorded", sa.Integer, nullable=False, server_default="0"),
        sa.Column("created_by_user_id", sa.String(36), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_by_user_id", sa.String(36), nullable=True),
        sa.Column("ended_reason", sa.String(500), nullable=True),
    )
    op.create_index(
        "ix_shadow_tests_tenant_agent_status",
        "shadow_tests",
        ["tenant_id", "agent_id", "status"],
    )

    op.create_table(
        "shadow_diffs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "shadow_test_id", sa.String(36),
            sa.ForeignKey("shadow_tests.id", ondelete="CASCADE"),
            nullable=False, index=True,
        ),
        sa.Column("tenant_id", sa.String(36), nullable=False, index=True),
        sa.Column("message_id", sa.String(36), nullable=True),
        sa.Column("baseline_output", sa.Text, nullable=True),
        sa.Column("candidate_output", sa.Text, nullable=True),
        sa.Column("structural_diff_score", sa.Float, nullable=False),
        sa.Column("tool_call_diff", sa.JSON, nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.func.now(), nullable=False,
        ),
    )
    op.create_index(
        "ix_shadow_diffs_test_created",
        "shadow_diffs",
        ["shadow_test_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_shadow_diffs_test_created", table_name="shadow_diffs")
    op.drop_table("shadow_diffs")
    op.drop_index("ix_shadow_tests_tenant_agent_status", table_name="shadow_tests")
    op.drop_table("shadow_tests")
