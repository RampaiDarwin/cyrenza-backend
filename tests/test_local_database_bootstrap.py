"""Preparing another local database must not rotate shared role credentials."""
from types import SimpleNamespace

import pytest

from scripts.postgres import bootstrap_roles


@pytest.mark.asyncio
async def test_reusing_roles_migrates_and_grants_only_the_requested_database(monkeypatch):
    statements = []
    urls = []
    migrations = []

    class Connection:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def execute(self, statement, params=None):
            statements.append(str(statement))
            return SimpleNamespace(scalar_one_or_none=lambda: 1)

    class Engine:
        def connect(self):
            return Connection()

        async def dispose(self):
            pass

    def engine(url, **kwargs):
        urls.append(url)
        return Engine()

    monkeypatch.setattr(bootstrap_roles, "create_async_engine", engine)
    monkeypatch.setattr(bootstrap_roles, "_role_passwords_from_environment",
        lambda: {role: "fixture-password-only" for role in bootstrap_roles.LOGIN_ROLES})
    monkeypatch.setattr(bootstrap_roles.subprocess, "run",
        lambda *args, **kwargs: migrations.append(kwargs["env"]["MIGRATION_DATABASE_URL"]) or SimpleNamespace(returncode=0))
    await bootstrap_roles._run("postgresql+asyncpg://localadmin@localhost:5433/postgres",
        "cyrenza_release_test_fixture", reuse_existing_roles=True)
    assert not any("ALTER ROLE" in statement or "CREATE ROLE" in statement for statement in statements)
    assert not any("DROP " in statement for statement in statements)
    assert all("cyrenza_release_test_fixture" in url for url in urls[1:])
    assert len(migrations) == 1 and "/cyrenza_release_test_fixture" in migrations[0]
    assert any("GRANT" in statement for statement in statements)
