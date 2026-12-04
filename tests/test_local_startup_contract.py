from pathlib import Path

import pytest

from cyrenza.config import Settings
from cyrenza.security.secret_guard import assert_development_auth0_database_roles
from scripts import run_local
from scripts.run_local import load_repository_environment


def test_repository_environment_overrides_inherited_values(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text("DATABASE_URL=postgresql://repository\n")
    monkeypatch.setenv("DATABASE_URL", "postgresql://inherited")

    load_repository_environment(env_path)

    assert __import__("os").environ["DATABASE_URL"] == "postgresql://repository"


def test_development_auth0_rejects_collapsed_database_roles() -> None:
    settings = Settings(
        environment="development",
        auth_provider="auth0",
        database_url="postgresql://shared",
        identity_database_url="postgresql://shared",
        worker_database_url="postgresql://shared",
        platform_database_url="postgresql://shared",
        migration_database_url="postgresql://shared",
    )

    with pytest.raises(RuntimeError, match="inherited legacy database settings"):
        assert_development_auth0_database_roles(settings)


def test_development_auth0_accepts_distinct_database_roles() -> None:
    settings = Settings(
        environment="development",
        auth_provider="auth0",
        database_url="postgresql://runtime",
        identity_database_url="postgresql://identity",
        worker_database_url="postgresql://worker",
        platform_database_url="postgresql://platform",
        migration_database_url="postgresql://migration",
    )

    assert_development_auth0_database_roles(settings)


def _local_role_environment(monkeypatch):
    for key, role in (("DATABASE_URL", "runtime"), ("WORKER_DATABASE_URL", "worker"),
                      ("IDENTITY_DATABASE_URL", "identity"), ("PLATFORM_DATABASE_URL", "platform"),
                      ("MIGRATION_DATABASE_URL", "migration")):
        monkeypatch.setenv(key, f"postgresql+asyncpg://{role}:test-secret@localhost:5433/original_database")
    monkeypatch.setattr(run_local, "load_repository_environment", lambda: None)


def test_isolated_rehearsal_keeps_roles_and_ordinary_database_configuration(monkeypatch, tmp_path):
    from sqlalchemy.engine import make_url

    _local_role_environment(monkeypatch)
    monkeypatch.setattr(run_local.sys, "argv", ["run_local", "--database", "cyrenza_release_test_fixture",
        "--port", "8003", "--storage-directory", str(tmp_path / "isolated-storage")])
    launches = []
    monkeypatch.setattr(run_local.os, "execv", lambda executable, arguments: launches.append(arguments))
    monkeypatch.setattr(run_local.os, "chdir", lambda directory: None)
    run_local.main()
    for key, role in (("DATABASE_URL", "runtime"), ("WORKER_DATABASE_URL", "worker"),
                      ("IDENTITY_DATABASE_URL", "identity"), ("PLATFORM_DATABASE_URL", "platform"),
                      ("MIGRATION_DATABASE_URL", "migration")):
        url = make_url(run_local.os.environ[key])
        assert (url.username, url.password, url.database) == (role, "test-secret", "cyrenza_release_test_fixture")
    assert run_local.os.environ["LOCAL_STORAGE_PATH"] == str(tmp_path / "isolated-storage")
    assert run_local.os.environ["AUTH_PROVIDER"] == "local"
    assert run_local.os.environ["LOCAL_DEVELOPMENT_NAMESPACE"] == "cyrenza_release_test_fixture"
    assert launches[0][-2:] == ["--port", "8003"]


@pytest.mark.parametrize("arguments", [
    ["--database", "cyrenza_cre_enterprise", "--port", "8003"],
    ["--database", "cyrenza_release_test_fixture", "--port", "8000"],
    ["--database", "cyrenza_release_test_fixture", "--port", "8003"],
    ["--storage-directory", "unused"],
])
def test_isolated_rehearsal_refuses_ordinary_database_or_incomplete_scope(monkeypatch, arguments):
    _local_role_environment(monkeypatch)
    monkeypatch.setattr(run_local.sys, "argv", ["run_local", *arguments])
    monkeypatch.setattr(run_local.os, "execv", lambda *args: pytest.fail("Unsafe rehearsal launched"))
    with pytest.raises(SystemExit) as error:
        run_local.main()
    assert error.value.code == 2


def test_isolated_rehearsal_refuses_remote_database_before_creating_storage(monkeypatch, tmp_path):
    _local_role_environment(monkeypatch)
    monkeypatch.setenv("WORKER_DATABASE_URL", "postgresql+asyncpg://worker:test-secret@remote.example/test")
    storage = tmp_path / "unused"
    monkeypatch.setattr(run_local.sys, "argv", ["run_local", "--database", "cyrenza_release_test_fixture",
        "--port", "8003", "--storage-directory", str(storage)])
    with pytest.raises(SystemExit):
        run_local.main()
    assert not storage.exists()


def test_local_rehearsal_identity_is_stable_and_different_from_ordinary_development():
    ordinary = Settings(local_development_namespace="")
    first = Settings(local_development_namespace="cyrenza_release_test_fixture")
    same = Settings(local_development_namespace="cyrenza_release_test_fixture")
    other = Settings(local_development_namespace="cyrenza_other_test_fixture")
    assert (ordinary.development_tenant_id, ordinary.development_user_id) == ("dev-tenant", "dev-user")
    assert first.development_tenant_id == same.development_tenant_id
    assert len({first.development_tenant_id, other.development_tenant_id, ordinary.development_tenant_id}) == 3
    assert first.development_user_id != ordinary.development_user_id
    assert first.development_email != ordinary.development_email
    assert first.development_email.endswith("@example.test")
    assert len(first.development_user_id) <= 36
