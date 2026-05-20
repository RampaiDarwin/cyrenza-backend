"""Enable Row-Level Security on artifacts and artifact_provenance.

Phase 11 audit parity work — these two tenant-scoped tables previously
relied on app-layer filtering only. The other 56 tenant-scoped tables
already have RLS enabled by ``cyrenza.security.rls.apply_rls_policies``
at startup; this migration makes the schema agree with that runtime
state so a fresh database is RLS-protected on first ``alembic upgrade
head`` even before the application boots.

Both tables are already registered in
``cyrenza.security.rls._TENANT_SCOPED_TABLES`` (and therefore in the
boot-time integrity check at
``cyrenza.security.rls_audit.verify_rls_policies``); ``apply_rls_policies``
will continue to (re-)apply these policies idempotently at every startup.
The migration's job is purely to make the post-migrate schema match the
post-startup schema.

Policy shape (matches every other tenant-scoped table):

  * ``<table>_tenant_isolation`` —
    ``USING (tenant_id = current_setting('app.current_tenant_id', true))``
  * ``<table>_admin_bypass`` —
    ``USING (current_setting('app.is_admin', true) = 'true')``

``current_setting('app.current_tenant_id', true)`` is bound by the
request-scoped ``set_config(...)`` call in
``cyrenza.security.rls`` / ``cyrenza.db`` — never via f-string
interpolation. ``tenant_id`` is ``VARCHAR(36)`` on both tables, which
is directly comparable to the text returned by ``current_setting``;
no cast is required (and adding one would diverge from the runtime
policy applied to every other table).

Revision ID: 069
Revises: 068
Create Date: 2026-05-05
"""
from __future__ import annotations

from typing import Union

from alembic import op


revision: str = "069"
down_revision: Union[str, None] = "068"
branch_labels: Union[str, None] = None
depends_on: Union[str, None] = None


_TABLES = ("artifacts", "artifact_provenance")


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        # RLS is PostgreSQL-only. SQLite test fixtures skip this migration's
        # SQL the same way ``apply_rls_policies`` skips at runtime.
        return

    for table in _TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")

        # Idempotent — the runtime applier may have already created these.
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

    # Drop in reverse order — policies first, then disable RLS.
    for table in reversed(_TABLES):
        op.execute(f"DROP POLICY IF EXISTS {table}_admin_bypass ON {table}")
        op.execute(f"DROP POLICY IF EXISTS {table}_tenant_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
