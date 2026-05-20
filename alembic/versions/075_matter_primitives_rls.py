"""Phase H Week 1 — RLS for matter primitives.

Companion to migration 074. Enables Row-Level Security on the five
Phase H tables created there, using the same two-policy pattern every
other tenant-scoped table uses (mirrors migration 070's walls_rls):

  * ``<table>_tenant_isolation`` —
    ``USING (tenant_id = current_setting('app.current_tenant_id', true))``
  * ``<table>_admin_bypass`` —
    ``USING (current_setting('app.is_admin', true) = 'true')``

The runtime ``apply_rls_policies`` in ``cyrenza/security/rls.py`` will
re-apply these idempotently at every startup once the new tables are
registered in ``_TENANT_SCOPED_TABLES`` (separate code change).

Revision ID: 075
Revises: 074
Create Date: 2026-05-10
"""
from __future__ import annotations

from typing import Union

from alembic import op


revision: str = "075"
down_revision: Union[str, None] = "074"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


_TABLES = (
    "matters",
    "matter_workplans",
    "agent_initiative_decisions",
    "async_work_queue",
    "matter_conversation_links",
)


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
