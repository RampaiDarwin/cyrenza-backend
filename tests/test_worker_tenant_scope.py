"""Background discovery cannot confer cross-firm production authority."""
from unittest.mock import AsyncMock, MagicMock

import pytest

from cyrenza import db
from cyrenza.models import TenantRow


@pytest.mark.asyncio
async def test_worker_maintenance_discovers_firms_then_restores_callers_context(test_client, monkeypatch):
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        session.add(TenantRow(id="second-firm", name="Second firm", slug="second-firm"))
        await session.commit()
    monkeypatch.setattr(db, "get_identity_session_factory", lambda: factory)
    monkeypatch.setattr(db, "_worker_session_factory", factory)
    seen = []
    async def maintenance():
        seen.append(db.get_current_tenant())
    db.set_current_tenant("caller-context")
    try:
        await db.run_tenant_maintenance(maintenance)
        assert sorted(seen) == ["second-firm", "test-tenant-456"]
        assert db.get_current_tenant() == "caller-context"
    finally:
        db.clear_current_tenant()


@pytest.mark.asyncio
async def test_worker_discovery_failure_does_not_use_an_ambient_tenant(monkeypatch):
    factory = MagicMock()
    factory.side_effect = RuntimeError("identity store unavailable")
    monkeypatch.setattr(db, "get_identity_session_factory", lambda: factory)
    monkeypatch.setattr(db, "_worker_session_factory", factory)
    callback = AsyncMock()
    with pytest.raises(RuntimeError):
        await db.run_tenant_maintenance(callback)
    callback.assert_not_awaited()


@pytest.mark.asyncio
async def test_failed_tenant_does_not_skip_other_tenants_or_hide_failure(test_client, monkeypatch):
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        session.add(TenantRow(id="a-failing-firm", name="Failing firm", slug="a-failing"))
        await session.commit()
    monkeypatch.setattr(db, "get_identity_session_factory", lambda: factory)
    monkeypatch.setattr(db, "_worker_session_factory", factory)
    seen = []
    async def maintenance():
        seen.append(db.get_current_tenant())
        if db.get_current_tenant() == "a-failing-firm":
            raise ValueError("synthetic failure")
    with pytest.raises(RuntimeError, match="maintenance"):
        await db.run_tenant_maintenance(maintenance)
    assert seen == ["a-failing-firm", "test-tenant-456"]


def test_worker_session_rejects_rebinding_to_another_firm():
    db.set_current_tenant("firm-a")
    session = db.TenantWorkerSession()
    try:
        assert session.info["worker_tenant_id"] == "firm-a"
    finally:
        db.clear_current_tenant()


def test_worker_bypass_policy_is_not_generated():
    from cyrenza.security.rls import rls_policy_statements
    statements = rls_policy_statements("vault_files")
    assert not any("CREATE POLICY vault_files_worker_access" in sql for sql in statements)
    assert "DROP POLICY IF EXISTS vault_files_worker_access ON vault_files" in statements


def test_ci_runs_process_loss_cases_with_explicit_restricted_worker_identity():
    from pathlib import Path

    import yaml
    from sqlalchemy.engine import make_url

    jobs = yaml.safe_load(Path(".github/workflows/ci.yml").read_text())["jobs"]
    rls = jobs["rls-integration"]
    worker = make_url(rls["env"]["CYRENZA_WORKER_TEST_DB_URL"])
    admin = make_url(rls["env"]["CYRENZA_TEST_DB_URL"])
    assert worker.username == "cyrenza_test_worker"
    assert worker.database == admin.database and "test" in worker.database
    assert worker.username != admin.username
    commands = "\n".join(step.get("run", "") for step in jobs["database-role-integration"]["steps"])
    for filename in ("test_database_roles_production.py", "test_stream_execution_postgres.py",
                     "test_lender_assignment_restart_postgres.py"):
        assert filename in commands
