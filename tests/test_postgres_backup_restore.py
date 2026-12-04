"""Safety and normalization contract for the PostgreSQL recovery drill."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.postgres.verify_backup_restore import (
    _normalized_dump,
    _postgres_environment,
    validate_recovery_drill_request,
)


def _valid_request(**overrides: str):
    values = {
        "admin_url": "postgresql+asyncpg://postgres:secret@localhost:5432/postgres",
        "source_url": "postgresql+asyncpg://postgres:secret@localhost:5432/cyrenza_source",
        "restore_database": "cyrenza_restore_drill_test",
        "confirmation": "cyrenza_restore_drill_test",
    }
    values.update(overrides)
    return validate_recovery_drill_request(**values)


def test_recovery_drill_requires_narrow_confirmed_restore_database() -> None:
    request = _valid_request()
    assert request.source_url.database == "cyrenza_source"
    assert request.restore_database == "cyrenza_restore_drill_test"

    with pytest.raises(SystemExit, match="must start with"):
        _valid_request(
            restore_database="customer_production",
            confirmation="customer_production",
        )
    with pytest.raises(SystemExit, match="exactly repeat"):
        _valid_request(confirmation="wrong")
    with pytest.raises(SystemExit, match="must be different"):
        _valid_request(
            source_url=(
                "postgresql+asyncpg://postgres:secret@localhost:5432/"
                "cyrenza_restore_drill_test"
            )
        )


def test_recovery_drill_rejects_cross_server_destructive_authority() -> None:
    with pytest.raises(SystemExit, match="same PostgreSQL server"):
        _valid_request(
            admin_url="postgresql+asyncpg://postgres:secret@db-admin:5432/postgres"
        )
    with pytest.raises(SystemExit, match="must use PostgreSQL"):
        _valid_request(admin_url="sqlite+aiosqlite:///tmp/admin.db")


def test_postgres_environment_keeps_password_out_of_command_arguments() -> None:
    request = _valid_request()
    environment = _postgres_environment(request.source_url)
    assert environment["PGHOST"] == "localhost"
    assert environment["PGPORT"] == "5432"
    assert environment["PGUSER"] == "postgres"
    assert environment["PGPASSWORD"] == "secret"
    assert environment["PGDATABASE"] == "cyrenza_source"


def test_normalized_dump_removes_only_non_semantic_wrapper_lines(
    tmp_path: Path,
) -> None:
    dump = tmp_path / "dump.sql"
    dump.write_text(
        "-- PostgreSQL database dump\n"
        "\\restrict random-token\n"
        "\n"
        "CREATE TABLE public.example (id integer);\n"
        "INSERT INTO public.example (id) VALUES (1);\n"
        "\\unrestrict random-token\n"
        "-- PostgreSQL database dump complete\n"
    )
    assert _normalized_dump(dump) == (
        b"CREATE TABLE public.example (id integer);\n"
        b"INSERT INTO public.example (id) VALUES (1);\n"
    )
