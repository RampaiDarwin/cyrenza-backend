"""scripts/migrate.py contract (remediation Phase 1.3).

The standalone migration runner must REFUSE a non-Postgres DATABASE_URL and
exit non-zero, so a deploy step never silently runs migrations against sqlite —
or, worse, starts a service against an unmigrated schema thinking it succeeded.
"""
from __future__ import annotations

from types import SimpleNamespace


def test_migrate_refuses_non_postgres(monkeypatch):
    from scripts import migrate

    monkeypatch.setattr(
        "cyrenza.config.get_settings",
        lambda: SimpleNamespace(database_url="sqlite+aiosqlite:///x.db"),
    )
    # Returns 2 (loud failure) and never reaches the alembic upgrade.
    assert migrate.main([]) == 2
