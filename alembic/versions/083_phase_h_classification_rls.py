"""Enable Row-Level Security on the Phase H classification tables.

``folder_classifications`` + ``firm_knowledge_seed_jobs`` were created in
migration 081 (Phase H firm-knowledge classification) but neither the migration
nor any later change registered them in
``cyrenza.security.rls._TENANT_SCOPED_TABLES`` or added an RLS policy. The
runtime applier therefore never touched them, and a router that forgot to
filter on ``tenant_id`` could leak cross-tenant folder-classification config or
seed-job state. Surfaced 2026-07-02 by ``tests/test_rls_coverage_drift.py``.

Same two-policy pattern every other tenant-scoped table uses, after both tables
were added to ``_TENANT_SCOPED_TABLES`` so ``apply_rls_policies`` re-applies the
policies idempotently at every startup.

Revision ID: 083
Revises: 082
Create Date: 2026-07-02
"""
from __future__ import annotations

from alembic import op

revision: str = "083"
down_revision: str | None = "082"
branch_labels: str | None = None
depends_on: str | None = None


_TABLES = ("folder_classifications", "firm_knowledge_seed_jobs")


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    for table in _TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")

        op.execute(f"DROP POLICY IF EXISTS {table}_tenant_isolation ON {table}")
        op.execute(
            f"CREATE POLICY {table}_tenant_isolation ON {table} "
            f"USING (tenant_id = current_setting('app.current_tenant_id', true))"
        )

        op.execute(f"DROP POLICY IF EXISTS {table}_admin_bypass ON {table}")
        op.execute(
            f"CREATE POLICY {table}_admin_bypass ON {table} "
            f"USING (current_setting('app.is_admin', true) = 'true')"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    for table in reversed(_TABLES):
        op.execute(f"DROP POLICY IF EXISTS {table}_admin_bypass ON {table}")
        op.execute(f"DROP POLICY IF EXISTS {table}_tenant_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
