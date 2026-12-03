"""Engineering-onboarding scripts remain safe and product-current."""

from __future__ import annotations

from pathlib import Path

from scripts.development_doctor import (
    EXPECTED_DATABASE,
    ROLE_URLS,
    _database_contract,
    _jwt_secret_contract,
    _migration_contract,
)


def _environment() -> dict[str, str]:
    return {
        variable: (
            f"postgresql+asyncpg://{role}:a-long-local-password@"
            f"localhost:5433/{EXPECTED_DATABASE}"
        )
        for variable, role in ROLE_URLS.items()
    }


def test_database_contract_requires_five_named_roles_on_one_database():
    checks = _database_contract(_environment())
    assert checks
    assert all(check.ok for check in checks)


def test_database_contract_rejects_wrong_role_without_exposing_password():
    environment = _environment()
    environment["DATABASE_URL"] = (
        "postgresql+asyncpg://postgres:extremely-secret-password@"
        f"localhost:5433/{EXPECTED_DATABASE}"
    )
    checks = _database_contract(environment)
    runtime = next(check for check in checks if check.name == "DATABASE_URL")
    assert not runtime.ok
    assert "extremely-secret-password" not in runtime.detail


def test_database_contract_rejects_a_nonlocal_database():
    environment = _environment()
    environment["WORKER_DATABASE_URL"] = (
        "postgresql+asyncpg://cyrenza_worker:a-long-local-password@"
        f"production.example.com:5432/{EXPECTED_DATABASE}"
    )
    checks = _database_contract(environment)
    worker = next(check for check in checks if check.name == "WORKER_DATABASE_URL")
    assert not worker.ok


def test_jwt_secret_contract_enforces_length_without_printing_value():
    weak = _jwt_secret_contract({"JWT_SECRET": "short-secret"})
    assert not weak.ok
    assert "short-secret" not in weak.detail
    assert _jwt_secret_contract({"JWT_SECRET": "x" * 32}).ok


def test_additive_migration_is_allowed_and_competing_heads_are_rejected(tmp_path: Path):
    versions = tmp_path / "versions"
    versions.mkdir()
    (versions / "001_cre_baseline.py").write_text("revision = '001'\ndown_revision = None\n")
    (versions / "002_add_table.py").write_text("revision = '002'\ndown_revision = '001'\n")
    assert _migration_contract(tmp_path).ok

    (versions / "003_other_table.py").write_text("revision = '003'\ndown_revision = '001'\n")
    check = _migration_contract(tmp_path)
    assert not check.ok
    assert "one head" in check.detail
