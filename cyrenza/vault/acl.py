"""Shared vault access-control helpers — Phase 7 remediation B3.

Pre-remediation, ACL logic was duplicated across ``list_vault_files``
(correctly enforcing confidential/restricted checks) and
``vault_search`` (missing them entirely). :func:`apply_vault_acl` is
the single source of truth every read path consults; drift is now
impossible because there's nowhere else to look.

The ACL model (unchanged):

* ``access_level='workspace'`` (default / NULL) — everyone in the
  workspace can see it.
* ``access_level='confidential'`` — only the owner can see it.
* ``access_level='restricted'`` — the owner plus anyone listed in
  ``allowed_users`` can see it. JSON-list membership isn't portable
  across SQLite/Postgres in raw SQL, so this check runs in Python
  after the SQL over-fetches.
* ``auth.role in ('admin', 'owner')`` bypasses ACL entirely.

Returns a tuple ``(stmt, py_filter)``: the caller applies ``stmt`` to
the DB and then runs ``py_filter(row)`` over the results to drop any
restricted rows the SQL couldn't exclude cheaply.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from sqlalchemy import Select, and_, or_

from cyrenza.models import VaultFileRow


@dataclass
class _AclCaller:
    """Minimal duck-typed slice of :class:`AuthContext` for ACL queries.

    Accepting this instead of the full ``AuthContext`` makes the helper
    easier to test and keeps ``tools/`` free of router-layer imports.
    """
    user_id: str
    tenant_id: str
    workspace_id: str | None
    role: str


def _caller_from(auth: Any) -> _AclCaller:
    """Coerce any object carrying the right attributes to ``_AclCaller``."""
    return _AclCaller(
        user_id=getattr(auth, "user_id", "") or "",
        tenant_id=getattr(auth, "tenant_id", "") or "",
        workspace_id=getattr(auth, "workspace_id", None),
        role=getattr(auth, "role", "member") or "member",
    )


def apply_vault_acl(
    stmt: Select,
    auth: Any,
    *,
    include_deleted: bool = False,
    include_pending: bool = False,
    entity_type: str | None = None,
    entity_id: str | None = None,
) -> tuple[Select, Callable[[VaultFileRow], bool]]:
    """Apply tenant, workspace, ACL, status, and soft-delete filters.

    Returns ``(stmt, py_filter)``:

    * ``stmt`` — the input statement with SQL-cheap filters added.
    * ``py_filter`` — a callable returning True for each row the
      caller should keep. Handles the ``restricted`` + JSON
      ``allowed_users`` case that can't be expressed portably in SQL.

    Callers usually::

        stmt = select(VaultFileRow)
        stmt, py_filter = apply_vault_acl(stmt, auth)
        rows = (await db.execute(stmt)).scalars().all()
        rows = [r for r in rows if py_filter(r)]

    Parameters
    ----------
    stmt
        Any SQLAlchemy ``Select`` over :class:`VaultFileRow`.
    auth
        Object with ``user_id``, ``tenant_id``, ``workspace_id``,
        ``role`` attributes (typically ``AuthContext`` or
        ``ToolContext``).
    include_deleted
        When True, don't filter out soft-deleted rows. Admin / trash
        paths set this. Default False.
    include_pending
        When True, don't filter out rows still in B2 two-phase
        commit. Reconciler / admin paths set this. Default False.
    entity_type, entity_id
        T-AE Phase 1 P1.1 — vertical-specific entity scoping. When
        both are provided, the SQL filter additionally admits only
        rows that either:

          * match the caller's (entity_type, entity_id) pair, OR
          * have ``entity_type IS NULL`` (unscoped — always visible).

        Cross-entity files (matching entity_type but a different
        entity_id, or a different entity_type) are filtered out.
        When either arg is None, entity filtering is skipped
        (legacy cross-entity behaviour preserved).
    """
    caller = _caller_from(auth)

    # --- Tenant + workspace ---
    stmt = stmt.where(VaultFileRow.tenant_id == caller.tenant_id)
    if caller.workspace_id:
        stmt = stmt.where(VaultFileRow.workspace_id == caller.workspace_id)

    # --- T-AE Phase 1 P1.1 — entity-scope filter ---
    if entity_type is not None and entity_id is not None:
        stmt = stmt.where(
            or_(
                VaultFileRow.entity_type.is_(None),
                and_(
                    VaultFileRow.entity_type == entity_type,
                    VaultFileRow.entity_id == entity_id,
                ),
            )
        )

    # --- Soft-delete + two-phase commit status ---
    if not include_deleted:
        stmt = stmt.where(VaultFileRow.deleted_at.is_(None))
    if not include_pending:
        # Use the same helper the list endpoint uses — keeps the policy
        # in one place.
        from cyrenza.vault.queries import READY_STATUSES
        stmt = stmt.where(VaultFileRow.status.in_(READY_STATUSES))

    # --- Access control ---
    is_privileged = caller.role in ("admin", "owner")
    if is_privileged:
        # Admins / workspace owners bypass confidential / restricted
        # checks but still observe tenant + workspace + delete filters.
        return stmt, lambda _row: True

    stmt = stmt.where(
        or_(
            # Workspace-level access (default and legacy NULL rows).
            VaultFileRow.access_level == "workspace",
            VaultFileRow.access_level.is_(None),
            # Confidential: only the owner.
            and_(
                VaultFileRow.access_level == "confidential",
                VaultFileRow.owner_id == caller.user_id,
            ),
            # Restricted: owner always sees; allowed_users membership
            # handled in the Python filter below.
            and_(
                VaultFileRow.access_level == "restricted",
                VaultFileRow.owner_id == caller.user_id,
            ),
            # Restricted candidate for Python-side allowed_users check.
            VaultFileRow.access_level == "restricted",
        )
    )

    def py_filter(row: VaultFileRow) -> bool:
        if row.access_level != "restricted":
            return True
        if row.owner_id == caller.user_id:
            return True
        allowed = row.allowed_users or []
        return caller.user_id in allowed

    return stmt, py_filter
