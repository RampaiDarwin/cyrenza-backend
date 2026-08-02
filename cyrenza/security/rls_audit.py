"""Read-only startup integrity check for PostgreSQL Row-Level Security.

The application verifies migration-owned policy names, RLS enablement, FORCE
RLS, command coverage, and predicate shape. It performs no DDL.
"""

from __future__ import annotations

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from cyrenza.exceptions import RLSConfigError
from cyrenza.security.rls import (
    _IDENTITY_TABLES,
    _PLATFORM_TABLES,
    _RLS_PROTECTED_TABLES,
    _SYSTEM_DATABASE_ROLES,
    _TENANT_ROOT_TABLES,
    expected_rls_policies,
)

logger = structlog.get_logger(__name__)


async def verify_rls_policies(engine: AsyncEngine) -> None:
    """Fail startup when tenant policy structure is absent or malformed."""
    if "postgresql" not in str(engine.url):
        logger.debug("rls_audit_skipped_not_postgresql")
        return

    expected = expected_rls_policies()

    async with engine.begin() as conn:
        result = await conn.execute(text(
            "SELECT c.relname AS tablename, c.relrowsecurity, "
            "c.relforcerowsecurity, p.policyname, p.cmd, p.qual, p.with_check "
            "FROM pg_class c "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "LEFT JOIN pg_policies p "
            "ON p.schemaname = n.nspname AND p.tablename = c.relname "
            "WHERE n.nspname = 'public' AND c.relname = ANY(:tables)"
        ), {"tables": list(_RLS_PROTECTED_TABLES)})
        rows = list(result)

    present = {
        (row.tablename, row.policyname)
        for row in rows
        if row.policyname is not None
    }
    missing = sorted(expected - present)
    if missing:
        sample = ", ".join(f"{table}.{policy}" for table, policy in missing[:5])
        raise RLSConfigError(
            f"RLS audit failed: {len(missing)} policies missing "
            f"(first {min(5, len(missing))}: {sample}). "
            "Run the migration command before starting Cyrenza."
        )

    disabled = sorted({
        row.tablename
        for row in rows
        if not row.relrowsecurity or not row.relforcerowsecurity
    })
    if disabled:
        raise RLSConfigError(
            "RLS audit failed: RLS/FORCE RLS disabled for "
            + ", ".join(disabled[:5])
        )

    malformed: list[str] = []
    for row in rows:
        if row.policyname is None:
            continue
        qual = str(row.qual or "")
        check = str(row.with_check or "")
        if row.policyname.endswith("_tenant_isolation"):
            if str(row.cmd).upper() != "ALL":
                malformed.append(f"{row.tablename}.{row.policyname}:cmd")
            tenant_column = _TENANT_ROOT_TABLES.get(
                row.tablename, "tenant_id",
            )
            if (
                tenant_column not in qual
                or "app.current_tenant_id" not in qual
                or tenant_column not in check
                or "app.current_tenant_id" not in check
            ):
                malformed.append(f"{row.tablename}.{row.policyname}:predicate")
        elif row.policyname.endswith("_worker_access"):
            if str(row.cmd).upper() != "ALL" or (
                _SYSTEM_DATABASE_ROLES["worker"] not in qual
                or _SYSTEM_DATABASE_ROLES["worker"] not in check
            ):
                malformed.append(f"{row.tablename}.{row.policyname}:predicate")
        elif row.policyname.endswith("_identity_lookup"):
            if (
                row.tablename not in _IDENTITY_TABLES
                or str(row.cmd).upper() != "SELECT"
                or _SYSTEM_DATABASE_ROLES["identity"] not in qual
                or check
            ):
                malformed.append(f"{row.tablename}.{row.policyname}:predicate")
        elif row.policyname.endswith("_platform_access"):
            if (
                row.tablename not in _PLATFORM_TABLES
                or str(row.cmd).upper() != "ALL"
                or _SYSTEM_DATABASE_ROLES["platform"] not in qual
                or _SYSTEM_DATABASE_ROLES["platform"] not in check
            ):
                malformed.append(f"{row.tablename}.{row.policyname}:predicate")
    if malformed:
        raise RLSConfigError(
            "RLS audit failed: malformed policies: "
            + ", ".join(malformed[:5])
        )

    logger.info(
        "rls_audit_passed",
        tables=len(_RLS_PROTECTED_TABLES),
        policies=len(expected),
    )
