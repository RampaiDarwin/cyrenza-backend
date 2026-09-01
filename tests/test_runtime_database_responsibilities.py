"""The application runtime verifies schema state but never owns DDL."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_application_startup_does_not_run_migrations_or_rls_ddl():
    source = (ROOT / "cyrenza" / "app.py").read_text()

    assert "from alembic" not in source
    assert "_alembic_command" not in source
    assert "apply_rls_policies" not in source
    assert "verify_rls_policies" in source


def test_migration_url_is_separate_from_runtime_url():
    config = (ROOT / "cyrenza" / "config.py").read_text()
    env = (ROOT / "alembic" / "env.py").read_text()
    runner = (ROOT / "scripts" / "migrate.py").read_text()

    expected = "settings.migration_database_url or settings.database_url"
    assert "migration_database_url" in config
    assert expected in env
    assert "migration_database_url" in runner


def test_baseline_migration_owns_rls_policy_creation():
    baseline = (
        ROOT / "alembic" / "versions" / "001_cre_baseline.py"
    ).read_text()

    snapshot = (
        ROOT / "alembic" / "versions" / "001_cre_baseline.sql"
    ).read_text()

    assert "rls_policy_statements" not in baseline
    assert "op.execute(statement)" in baseline
    assert "ENABLE ROW LEVEL SECURITY" in snapshot
    assert "CREATE POLICY" in snapshot


def test_runtime_has_no_application_settable_rls_bypass():
    runtime = "\n".join(
        path.read_text()
        for path in (ROOT / "cyrenza").rglob("*.py")
    )
    assert "app.is_admin" not in runtime
    assert "grant_rls_system_access" not in runtime


def test_dedicated_database_session_contract_exists():
    source = (ROOT / "cyrenza" / "db.py").read_text()
    for responsibility in ("identity", "worker", "platform"):
        assert f"get_{responsibility}_session" in source
