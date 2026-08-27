"""The local database rebuild remains deliberately destructive and narrow."""

from __future__ import annotations

import pytest

from scripts.postgres.rebuild_local_development import (
    DEVELOPMENT_DATABASE,
    validate_rebuild_request,
)


def test_accepts_only_the_canonical_local_development_target() -> None:
    parsed = validate_rebuild_request(
        "postgresql+asyncpg://postgres:secret@localhost:5433/postgres",
        DEVELOPMENT_DATABASE,
        DEVELOPMENT_DATABASE,
    )
    assert parsed.host == "localhost"
    assert parsed.database == "postgres"


@pytest.mark.parametrize(
    ("admin_url", "database", "confirmation"),
    [
        (
            "postgresql+asyncpg://postgres:secret@db.example.com:5432/postgres",
            DEVELOPMENT_DATABASE,
            DEVELOPMENT_DATABASE,
        ),
        (
            "postgresql+asyncpg://postgres:secret@localhost:5433/postgres",
            "cyrenza_production",
            "cyrenza_production",
        ),
        (
            "postgresql+asyncpg://postgres:secret@localhost:5433/postgres",
            DEVELOPMENT_DATABASE,
            "yes",
        ),
        (
            "postgresql+asyncpg://cyrenza_runtime:secret@localhost:5433/postgres",
            DEVELOPMENT_DATABASE,
            DEVELOPMENT_DATABASE,
        ),
        (
            "postgresql+asyncpg://postgres:secret@localhost:5433/"
            f"{DEVELOPMENT_DATABASE}",
            DEVELOPMENT_DATABASE,
            DEVELOPMENT_DATABASE,
        ),
    ],
)
def test_rejects_every_broader_or_ambiguous_target(
    admin_url: str,
    database: str,
    confirmation: str,
) -> None:
    with pytest.raises(SystemExit):
        validate_rebuild_request(admin_url, database, confirmation)
