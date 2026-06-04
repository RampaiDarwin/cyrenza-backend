"""Delete the Dormant — flip firm_knowledge ON by default, drop orchestration flag.

What this migration does
------------------------
Two opinionated cleanups that follow the "no dormant flags" rule:

1. **``tenant_quotas.firm_knowledge_auto_index`` default → TRUE.**
   Tranche 8 Loop A shipped opt-in-per-tenant (default FALSE) and
   every tenant had to flip a flag before their artifacts got
   indexed into firm knowledge. Zero tenants did. Flipping the
   default to TRUE + backfilling existing rows makes the feature
   actually live. Tenants that want to opt out can flip it via the
   admin settings endpoint — but the baseline is ON.

2. **``tenant_quotas.orchestration_enabled`` column dropped.**
   Tranche 7 added the column alongside the orchestration engine
   (``cyrenza/pipeline/orchestration/``). The engine had zero
   production traffic — no tenant ever flipped the flag. The engine
   has been deleted (16 files, ~5,500 LOC of source + tests); the
   column follows it to the grave. ``ExecutionPlanRow`` is kept
   intact so the workflow router's plan-replay path still works on
   historical rows.

Downgrade restores the column with the old FALSE default, and
flips the firm-knowledge default back to FALSE. It does NOT
reverse the row-level backfill — there's no way to tell which
rows were already TRUE before 029.

Revision ID: 029
Revises: 028
Create Date: 2026-04-16
"""
from __future__ import annotations

from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "029"
down_revision: Union[str, None] = "028"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    # --- 1. Flip firm_knowledge_auto_index default → TRUE ---
    # Change the server-side default so new tenants land with it ON.
    op.alter_column(
        "tenant_quotas",
        "firm_knowledge_auto_index",
        server_default=sa.text("true"),
    )
    # Backfill every existing tenant so today's fleet turns on
    # immediately rather than staying at their old FALSE value.
    op.execute(
        "UPDATE tenant_quotas SET firm_knowledge_auto_index = TRUE "
        "WHERE firm_knowledge_auto_index = FALSE"
    )

    # --- 2. Drop tenant_quotas.orchestration_enabled ---
    # The orchestration engine has been deleted; this per-tenant
    # override column has nothing to override.
    op.drop_column("tenant_quotas", "orchestration_enabled")


def downgrade() -> None:
    # Re-create the column with its original default.
    op.add_column(
        "tenant_quotas",
        sa.Column(
            "orchestration_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    # Revert the firm_knowledge default to FALSE. Row-level values
    # stay as-is (no way to distinguish pre-029 FALSE from post-029
    # TRUE-that-was-backfilled).
    op.alter_column(
        "tenant_quotas",
        "firm_knowledge_auto_index",
        server_default=sa.text("false"),
    )
