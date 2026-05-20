"""Enable Row-Level Security on the walls table.

Phase 11 follow-up. The ``walls`` table was created in migration 067
(ethical_walls) but neither the migration nor any subsequent change
registered the table in ``cyrenza.security.rls._TENANT_SCOPED_TABLES``
or added an RLS policy. The runtime applier therefore never touched
the table, and a router that forgot to filter on ``tenant_id`` could
leak cross-tenant ethical-wall configuration.

This migration adds the same two-policy pattern every other
tenant-scoped table uses, after Wave 1 of the artifacts × agents audit
added the table to ``_TENANT_SCOPED_TABLES`` so ``apply_rls_policies``
will idempotently re-apply the policies at every startup.

Policy shape (identical to migrations 069 and the runtime applier):

  * ``walls_tenant_isolation`` —
    ``USING (tenant_id = current_setting('app.current_tenant_id', true))``
  * ``walls_admin_bypass`` —
    ``USING (current_setting('app.is_admin', true) = 'true')``

Revision ID: 070
Revises: 069
Create Date: 2026-05-05
"""
from __future__ import annotations

from typing import Union

from alembic import op


revision: str = "070"
down_revision: Union[str, None] = "069"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


_TABLES = ("walls",)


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
