"""Local database bootstrap accepts Cyrenza's canonical role URLs."""

from __future__ import annotations

import pytest

from cyrenza.security.database_roles import LOGIN_ROLES
from scripts.postgres.bootstrap_roles import (
    _DATABASE_URL_ENV,
    _PASSWORD_ENV,
    _role_passwords_from_environment,
)


def test_role_passwords_resolve_from_database_urls(monkeypatch):
    for role in LOGIN_ROLES:
        monkeypatch.delenv(_PASSWORD_ENV[role], raising=False)
        monkeypatch.setenv(
            _DATABASE_URL_ENV[role],
            f"postgresql+asyncpg://{role}:a-long-local-password@localhost/cyrenza",
        )

    assert _role_passwords_from_environment() == {
        role: "a-long-local-password" for role in LOGIN_ROLES
    }


def test_explicit_role_password_overrides_database_url(monkeypatch):
    for role in LOGIN_ROLES:
        monkeypatch.setenv(_PASSWORD_ENV[role], "an-explicit-password")
        monkeypatch.delenv(_DATABASE_URL_ENV[role], raising=False)

    assert _role_passwords_from_environment() == {
        role: "an-explicit-password" for role in LOGIN_ROLES
    }


def test_role_url_cannot_impersonate_another_database_role(monkeypatch):
    for role in LOGIN_ROLES:
        monkeypatch.delenv(_PASSWORD_ENV[role], raising=False)
        monkeypatch.setenv(
            _DATABASE_URL_ENV[role],
            "postgresql+asyncpg://wrong_role:a-long-local-password@localhost/cyrenza",
        )

    with pytest.raises(SystemExit, match="must use the"):
        _role_passwords_from_environment()
