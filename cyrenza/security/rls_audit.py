"""Startup integrity check for Row-Level Security policies.

Runs once at startup after :func:`cyrenza.security.rls.apply_rls_policies`.
Queries ``pg_policies`` to confirm every table in
:data:`cyrenza.security.rls._TENANT_SCOPED_TABLES` has both the
``_tenant_isolation`` policy and the ``_admin_bypass`` policy that
``apply_rls_policies`` is supposed to create.

Raises :class:`cyrenza.exceptions.RLSConfigError` if any table is
missing a policy. In production this fails the boot so a deploy can
never silently come up without RLS.

No-op for SQLite — RLS is a PostgreSQL feature.
"""

from __future__ import annotations

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from cyrenza.exceptions import RLSConfigError
from cyrenza.security.rls import _TENANT_SCOPED_TABLES

logger = structlog.get_logger(__name__)


async def verify_rls_policies(engine: AsyncEngine) -> None:
    """Verify expected RLS policies exist on every tenant-scoped table.

    Raises :class:`RLSConfigError` on any missing policy.
    No-op for SQLite (RLS is PostgreSQL-only).
    """
    if "postgresql" not in str(engine.url):
        logger.debug("rls_audit_skipped_not_postgresql")
        return

    expected = {
        (table, f"{table}_tenant_isolation") for table in _TENANT_SCOPED_TABLES
    } | {
        (table, f"{table}_admin_bypass") for table in _TENANT_SCOPED_TABLES
    }

    async with engine.begin() as conn:
        result = await conn.execute(text(
            "SELECT tablename, policyname FROM pg_policies "
            "WHERE schemaname = 'public' "
            "AND tablename = ANY(:tables)"
        ), {"tables": list(_TENANT_SCOPED_TABLES)})
        present = {(row.tablename, row.policyname) for row in result}

    missing = sorted(expected - present)
    if missing:
        sample = ", ".join(f"{t}.{p}" for t, p in missing[:5])
        raise RLSConfigError(
            f"RLS audit failed: {len(missing)} policies missing "
            f"(first {min(5, len(missing))}: {sample}). "
            "apply_rls_policies must run successfully before serving traffic."
        )

    logger.info(
        "rls_audit_passed",
        tables=len(_TENANT_SCOPED_TABLES),
        policies=len(expected),
    )
