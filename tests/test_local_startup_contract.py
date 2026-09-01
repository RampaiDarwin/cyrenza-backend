from pathlib import Path

import pytest

from cyrenza.config import Settings
from cyrenza.security.secret_guard import assert_development_auth0_database_roles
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


def test_repository_environment_preserves_semantic_routing_configuration(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text("PRECOMPUTE_AGENT_EMBEDDINGS=true\n")
    monkeypatch.setenv("PRECOMPUTE_AGENT_EMBEDDINGS", "false")

    load_repository_environment(env_path)

    assert __import__("os").environ["PRECOMPUTE_AGENT_EMBEDDINGS"] == "true"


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
