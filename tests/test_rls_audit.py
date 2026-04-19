"""Startup integrity check for RLS policy coverage.

verify_rls_policies queries pg_policies and raises RLSConfigError if
any expected policy is missing. The boot is supposed to fail before
serving traffic — these tests prove that.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from cyrenza.exceptions import RLSConfigError
from cyrenza.security.rls import _TENANT_SCOPED_TABLES
from cyrenza.security.rls_audit import verify_rls_policies


def _build_engine_mock(rows: list, url: str = "postgresql+asyncpg://test") -> MagicMock:
    """Construct a mock AsyncEngine whose conn.execute() yields ``rows``."""
    engine = MagicMock()
    engine.url = url

    result = MagicMock()
    result.__iter__ = lambda self: iter(rows)

    conn = MagicMock()
    conn.execute = AsyncMock(return_value=result)

    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=conn)
    cm.__aexit__ = AsyncMock(return_value=None)

    engine.begin = MagicMock(return_value=cm)
    return engine


def _row(table: str, policy: str) -> MagicMock:
    r = MagicMock()
    r.tablename = table
    r.policyname = policy
    return r


def _full_policy_set() -> list:
    rows = []
    for table in _TENANT_SCOPED_TABLES:
        rows.append(_row(table, f"{table}_tenant_isolation"))
        rows.append(_row(table, f"{table}_admin_bypass"))
    return rows


@pytest.mark.asyncio
async def test_passes_when_all_policies_present():
    engine = _build_engine_mock(_full_policy_set())
    await verify_rls_policies(engine)  # no raise


@pytest.mark.asyncio
async def test_raises_when_one_isolation_policy_missing():
    rows = _full_policy_set()
    rows = [r for r in rows if r.policyname != "users_tenant_isolation"]
    engine = _build_engine_mock(rows)
    with pytest.raises(RLSConfigError) as exc:
        await verify_rls_policies(engine)
    assert "users_tenant_isolation" in str(exc.value)


@pytest.mark.asyncio
async def test_raises_when_admin_bypass_missing():
    rows = _full_policy_set()
    rows = [r for r in rows if r.policyname != "memories_admin_bypass"]
    engine = _build_engine_mock(rows)
    with pytest.raises(RLSConfigError) as exc:
        await verify_rls_policies(engine)
    assert "memories_admin_bypass" in str(exc.value)


@pytest.mark.asyncio
async def test_raises_when_many_missing_with_truncated_message():
    """Error message lists only the first 5 missing policies, but the count
    reflects the total."""
    rows = _full_policy_set()[:4]  # drop almost everything
    engine = _build_engine_mock(rows)
    with pytest.raises(RLSConfigError) as exc:
        await verify_rls_policies(engine)
    msg = str(exc.value)
    assert "policies missing" in msg
    # Count should be (2 * len(_TENANT_SCOPED_TABLES)) - 4
    expected_missing = 2 * len(_TENANT_SCOPED_TABLES) - 4
    assert str(expected_missing) in msg


@pytest.mark.asyncio
async def test_noop_for_sqlite():
    engine = MagicMock()
    engine.url = "sqlite+aiosqlite:///:memory:"
    await verify_rls_policies(engine)  # no raise
    # Crucially, never opens a connection on SQLite
    engine.begin.assert_not_called()
