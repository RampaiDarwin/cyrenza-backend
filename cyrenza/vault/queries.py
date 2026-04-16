"""Shared vault-query helpers — Phase 7 remediation B2 / M5.

Every user-facing read path must hide rows that are in transient or
failed states. Those rows are visible to the reconciler (and the admin
"failed ingestion" view) but not to end-users browsing the vault.

Using a single helper means drift between endpoints is impossible: if a
future engineer adds a new read path, they add ``.where(ready(...))``
and get the correct behaviour by default.
"""

from __future__ import annotations

from sqlalchemy import Select

from cyrenza.models import VaultFileRow


# The set of `status` values that are safe to expose to end users.
# Admin / reconciler paths see everything; they should not use this
# helper.
READY_STATUSES: tuple[str, ...] = ("ready",)


def ready_only(stmt: Select) -> Select:
    """Add a ``status='ready'`` filter to a VaultFileRow select.

    Null-safe: rows inserted before migration 022 don't have a status
    column and, after migration, will be backfilled to ``'ready'``.
    Adding this filter preserves their visibility.
    """
    return stmt.where(VaultFileRow.status.in_(READY_STATUSES))


def is_row_user_visible(row: VaultFileRow) -> bool:
    """Return True when ``row`` should appear to end users.

    Centralises the two checks a read path needs beyond the tenant /
    workspace filter: the soft-delete check and the two-phase status
    check. Use for paths that can't express the filter in SQL (e.g.
    ``session.get(VaultFileRow, file_id)``).
    """
    if row is None:
        return False
    if row.deleted_at is not None:
        return False
    if row.status not in READY_STATUSES:
        return False
    return True
