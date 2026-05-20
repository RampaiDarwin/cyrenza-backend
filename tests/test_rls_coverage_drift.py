"""Drift detector: every ORM table with a tenant_id column must appear
in cyrenza.security.rls._TENANT_SCOPED_TABLES.

The original audit (April 2026) surfaced 6 tables with tenant_id columns
that had no RLS policy. This test catches the next drift at CI time.
"""

from __future__ import annotations

from cyrenza import models  # noqa: F401 — side-effect: registers every ORM class
from cyrenza.db import Base
from cyrenza.security.rls import _TENANT_SCOPED_TABLES


def _tables_with_tenant_id() -> set[str]:
    """Return the names of every ORM table that has a tenant_id column."""
    names: set[str] = set()
    for table in Base.metadata.tables.values():
        if "tenant_id" in table.columns:
            names.add(table.name)
    return names


def test_every_tenant_id_table_has_rls_coverage() -> None:
    declared = set(_TENANT_SCOPED_TABLES)
    actual = _tables_with_tenant_id()

    missing = actual - declared
    assert not missing, (
        "Tables with a tenant_id column are missing from "
        "_TENANT_SCOPED_TABLES in cyrenza/security/rls.py. Add the "
        f"following so they receive RLS policies at startup: {sorted(missing)}"
    )


def test_no_phantom_entries_in_rls_list() -> None:
    """Entries in _TENANT_SCOPED_TABLES must correspond to real ORM tables
    with a tenant_id column. A phantom entry is a silent no-op at policy
    apply time and masks mistakes."""
    declared = set(_TENANT_SCOPED_TABLES)
    actual = _tables_with_tenant_id()

    phantom = declared - actual
    assert not phantom, (
        "Entries in _TENANT_SCOPED_TABLES do not correspond to any ORM "
        f"table with a tenant_id column: {sorted(phantom)}. Remove them, "
        "or add the missing model/column."
    )
