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

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Select, and_, exists, or_, select

from cyrenza.models import (
    DealDocumentRow,
    VaultFileRow,
    VaultFolderRow,
    WorkspaceMemberRow,
    WorkspaceRow,
)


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
    role = (
        getattr(auth, "role", None)
        or getattr(auth, "workspace_role", None)
        or getattr(auth, "tenant_role", None)
        or "member"
    )
    return _AclCaller(
        user_id=getattr(auth, "user_id", "") or "",
        tenant_id=getattr(auth, "tenant_id", "") or "",
        workspace_id=getattr(auth, "workspace_id", None),
        role=str(role),
    )


def apply_vault_acl(
    stmt: Select,
    auth: Any,
    *,
    include_deleted: bool = False,
    include_pending: bool = False,
    entity_type: str | None = None,
    entity_id: str | None = None,
    wall_excluded_entity_ids: frozenset[str] | None = None,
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
    wall_excluded_entity_ids
        T-AE Phase 1 P1.2 — pre-computed set of entity_ids the
        caller is walled-off from for ``entity_type``. Resolve via
        :func:`cyrenza.security.walls.excluded_entity_ids_for_user`
        before invoking. Files whose entity_id is in this set are
        dropped from the result.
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

    # --- T-AE Phase 1 P1.2 — wall exclusion (synchronous path only).
    # apply_vault_acl is synchronous by contract (returns stmt +
    # py_filter) so it can't await on the DB-bound wall resolver. The
    # wall-aware wrapper apply_vault_acl_async() (below) handles the
    # async resolution and passes in the pre-computed exclusion set.
    if entity_type is not None and wall_excluded_entity_ids:
        stmt = stmt.where(
            or_(
                VaultFileRow.entity_type.is_(None),
                VaultFileRow.entity_type != entity_type,
                VaultFileRow.entity_id.notin_(wall_excluded_entity_ids),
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


async def apply_vault_acl_with_walls(
    stmt: Select,
    auth: Any,
    db: Any,
    *,
    include_deleted: bool = False,
    include_pending: bool = False,
    entity_type: str | None = None,
    entity_id: str | None = None,
) -> tuple[Select, Callable[[VaultFileRow], bool]]:
    """Async convenience wrapper that resolves the caller's wall
    exclusions before delegating to :func:`apply_vault_acl` (T-AE
    Phase 1 P1.2).

    Use this variant in call sites that are already async and have
    a DB session in hand. Pure-sync call sites continue to use
    :func:`apply_vault_acl` with a pre-computed
    ``wall_excluded_entity_ids`` when they need wall enforcement.

    Returns the same ``(stmt, py_filter)`` tuple as the sync helper.
    When ``entity_type`` is None or the user is not on any wall for
    the entity_type, no wall filter is added — behaviour is
    identical to the sync helper.
    """
    caller = _caller_from(auth)

    wall_excluded: frozenset[str] = frozenset()
    all_wall_excluded: frozenset[tuple[str, str]] = frozenset()
    if entity_type and caller.user_id and caller.tenant_id:
        from cyrenza.security.walls import excluded_entity_ids_for_user
        wall_excluded = await excluded_entity_ids_for_user(
            user_id=caller.user_id,
            tenant_id=caller.tenant_id,
            entity_type=entity_type,
            db=db,
        )
    elif caller.user_id and caller.tenant_id:
        from cyrenza.security.walls import excluded_entities_for_user
        all_wall_excluded = await excluded_entities_for_user(
            user_id=caller.user_id,
            tenant_id=caller.tenant_id,
            db=db,
        )

    acl_stmt, acl_filter = apply_vault_acl(
        stmt, auth,
        include_deleted=include_deleted,
        include_pending=include_pending,
        entity_type=entity_type,
        entity_id=entity_id,
        wall_excluded_entity_ids=wall_excluded,
    )
    if entity_type == "deal":
        excluded_deal_ids = wall_excluded
    elif entity_type is None:
        excluded_deal_ids = frozenset(
            excluded_id
            for excluded_type, excluded_id in all_wall_excluded
            if excluded_type == "deal"
        )
    else:
        # A caller may request a Property- or other entity-scoped result while
        # the same file is also linked to a restricted Deal. Resolve that
        # independent axis explicitly; selecting one scope never disables the
        # other wall.
        from cyrenza.security.walls import excluded_entity_ids_for_user
        excluded_deal_ids = await excluded_entity_ids_for_user(
            user_id=caller.user_id,
            tenant_id=caller.tenant_id,
            entity_type="deal",
            db=db,
        )
    if excluded_deal_ids:
        # One Vault version may support several Deals. Its scalar entity_id is
        # only a projection, so direct reads must deny the file when *any*
        # authoritative DealDocument relationship crosses an ethical wall.
        # Keep this in SQL so pagination never counts a denied row.
        acl_stmt = acl_stmt.where(~exists(
            select(DealDocumentRow.id).where(
                DealDocumentRow.tenant_id == caller.tenant_id,
                DealDocumentRow.vault_file_id == VaultFileRow.id,
                DealDocumentRow.deal_id.in_(excluded_deal_ids),
            )
        ))

    if not all_wall_excluded:
        return acl_stmt, acl_filter

    def wall_filter(row: VaultFileRow) -> bool:
        if not acl_filter(row):
            return False
        if not row.entity_type or not row.entity_id:
            return True
        return (str(row.entity_type), str(row.entity_id)) not in all_wall_excluded

    return acl_stmt, wall_filter


async def authorized_vault_files(
    *,
    tenant_id: str,
    workspace_id: str,
    user_id: str,
    db: Any,
    requested_ids: list[str] | None = None,
    indexed_only: bool = False,
    latest_only: bool = True,
    include_deleted: bool = False,
    include_pending: bool = False,
    tenant_role: str | None = None,
) -> list[VaultFileRow]:
    """Resolve the exact Vault files a workspace user may retrieve.

    Membership, tenant/workspace scope, file ACL, readiness, deletion state,
    and every active ethical wall are evaluated before results leave SQL.
    Infrastructure errors propagate so retrieval callers can fail closed.
    """
    workspace = (await db.execute(
        select(WorkspaceRow).where(
            WorkspaceRow.id == workspace_id,
            WorkspaceRow.tenant_id == tenant_id,
            WorkspaceRow.is_active.is_(True),
        )
    )).scalar_one_or_none()
    if workspace is None:
        return []

    membership = (await db.execute(
        select(WorkspaceMemberRow).where(
            WorkspaceMemberRow.tenant_id == tenant_id,
            WorkspaceMemberRow.workspace_id == workspace_id,
            WorkspaceMemberRow.user_id == user_id,
        )
    )).scalar_one_or_none()
    is_tenant_admin = tenant_role in {"admin", "super_admin"}
    shared_basis: list[dict] | None = None
    if workspace.owner_id != user_id and (workspace.is_personal or membership is None):
        # Personal workspaces are private even from firm administrators. A
        # tenant administrator may use ordinary product APIs in a shared
        # workspace, matching ``require_workspace_member``; ethical walls
        # below remain non-bypassable.
        if workspace.is_personal or not is_tenant_admin:
            # Exact-source reads may use an explicit Deal grant. This never
            # enables browsing the other person's Vault or folder structure.
            if not requested_ids or include_deleted:
                return []
            from cyrenza.models import DealRow
            from cyrenza.security.deal_sharing import active_deal_shares

            shares = (await db.scalars(active_deal_shares(tenant_id=tenant_id, user_id=user_id)
                                      .where(DealRow.workspace_id == workspace_id))).all()
            links = set((await db.execute(select(DealDocumentRow.deal_id, DealDocumentRow.vault_file_id)
                .where(DealDocumentRow.tenant_id == tenant_id, DealDocumentRow.deal_id.in_([share.deal_id for share in shares]),
                       DealDocumentRow.vault_file_id.in_(requested_ids)))).all())
            shared_basis = [item for share in shares for item in share.evidence if (share.deal_id, item["file_id"]) in links]
            if not shared_basis:
                return []

    role = "owner" if workspace.owner_id == user_id else (
        "admin"
        if is_tenant_admin or (membership and membership.role in ("admin", "owner"))
        else "member"
    )
    caller = _AclCaller(
        user_id=user_id,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        role=role,
    )
    stmt, py_filter = await apply_vault_acl_with_walls(
        select(VaultFileRow), caller, db,
        include_deleted=include_deleted,
        include_pending=include_pending,
    )
    if shared_basis is not None:
        # File ACL is part of the exact grant receipt, not a new workspace
        # role. The subsequent canonical wall checks still apply to all links.
        from cyrenza.security.deal_sharing import file_share_basis

        stmt = select(VaultFileRow).where(VaultFileRow.tenant_id == tenant_id,
                VaultFileRow.workspace_id == workspace_id, VaultFileRow.deleted_at.is_(None))
        if not include_pending:
            from cyrenza.vault.queries import READY_STATUSES
            stmt = stmt.where(VaultFileRow.status.in_(READY_STATUSES))
        def shared_file_filter(row):
            return row.access_level != "confidential" and file_share_basis(row) in shared_basis
        py_filter = shared_file_filter
    if latest_only:
        stmt = stmt.where(VaultFileRow.is_latest.is_(True))
    if requested_ids is not None:
        if not requested_ids:
            return []
        stmt = stmt.where(VaultFileRow.id.in_(requested_ids))
    if indexed_only:
        stmt = stmt.where(VaultFileRow.is_indexed.is_(True))

    rows = [row for row in (await db.execute(stmt)).scalars().all() if py_filter(row)]
    if not rows:
        return []

    # ``VaultFileRow.entity_id`` can describe only one entity while one exact
    # Vault version may be admitted to several Deals. DealDocumentRow is the
    # authoritative many-to-many relationship, so wall enforcement must use
    # every Deal link rather than whichever scalar scope happened to be
    # written last. A file linked to any Deal hidden from the caller is hidden
    # in its entirety: derived Work must never reveal that the restricted Deal
    # exists or contributed evidence.
    from cyrenza.security.walls import excluded_entity_ids_for_user

    if shared_basis is not None:
        # Entity walls apply in addition to every linked Deal's walls below.
        denied_entities = {}
        for entity_type in {row.entity_type for row in rows if row.entity_type and row.entity_id}:
            denied_entities[entity_type] = await excluded_entity_ids_for_user(
                user_id=user_id, tenant_id=tenant_id, entity_type=entity_type, db=db)
        rows = [row for row in rows if row.entity_id not in denied_entities.get(row.entity_type, ())]

    excluded_deal_ids = await excluded_entity_ids_for_user(
        user_id=user_id,
        tenant_id=tenant_id,
        entity_type="deal",
        db=db,
    )
    if not excluded_deal_ids:
        return rows

    linked_rows = (await db.execute(
        select(DealDocumentRow.vault_file_id, DealDocumentRow.deal_id).where(
            DealDocumentRow.tenant_id == tenant_id,
            DealDocumentRow.workspace_id == workspace_id,
            DealDocumentRow.vault_file_id.in_([str(row.id) for row in rows]),
        )
    )).all()
    denied_file_ids = {
        str(file_id)
        for file_id, deal_id in linked_rows
        if str(deal_id) in excluded_deal_ids
    }
    return [row for row in rows if str(row.id) not in denied_file_ids]


async def authorized_vault_file(
    *,
    tenant_id: str,
    user_id: str,
    file_id: str,
    db: Any,
    latest_only: bool = False,
    include_deleted: bool = False,
    include_pending: bool = False,
    tenant_role: str | None = None,
) -> VaultFileRow | None:
    """Resolve one exact Vault row through the canonical read boundary.

    Direct file endpoints need the row's workspace before they can apply
    membership, file ACL and ethical-wall policy. The initial lookup is used
    only to discover that scope; no row data leaves this helper unless the
    complete :func:`authorized_vault_files` policy admits it. This keeps file
    detail, evidence inspection, citation preview and downloads aligned with
    Assistant retrieval, including evidence linked to several Deals.
    """
    candidate = (
        await db.execute(
            select(VaultFileRow).where(
                VaultFileRow.id == file_id,
                VaultFileRow.tenant_id == tenant_id,
            )
        )
    ).scalar_one_or_none()
    if candidate is None:
        return None
    rows = await authorized_vault_files(
        tenant_id=tenant_id,
        workspace_id=str(candidate.workspace_id),
        user_id=user_id,
        db=db,
        requested_ids=[file_id],
        latest_only=latest_only,
        include_deleted=include_deleted,
        include_pending=include_pending,
        tenant_role=tenant_role,
    )
    return rows[0] if rows else None


async def authorized_vault_source_ids(**kwargs: Any) -> list[str]:
    """Return authorized source IDs for permission-first vector search."""
    rows = await authorized_vault_files(indexed_only=True, **kwargs)
    return [str(row.id) for row in rows]


async def authorized_vault_folders(
    *,
    tenant_id: str,
    workspace_id: str,
    user_id: str,
    db: Any,
    requested_ids: list[str] | None = None,
    parent_id: str | None | object = ...,
    include_deleted: bool = False,
    tenant_role: str | None = None,
) -> list[VaultFolderRow]:
    """Resolve Vault folders through membership, ACL, walls and ancestry.

    Folder names and paths are metadata too.  A restricted ancestor therefore
    hides its descendants, while mixed-content folders remain visible with
    file counts filtered independently through :func:`authorized_vault_files`.
    """
    workspace = (await db.execute(
        select(WorkspaceRow).where(
            WorkspaceRow.id == workspace_id,
            WorkspaceRow.tenant_id == tenant_id,
            WorkspaceRow.is_active.is_(True),
        )
    )).scalar_one_or_none()
    if workspace is None:
        return []
    membership = (await db.execute(
        select(WorkspaceMemberRow).where(
            WorkspaceMemberRow.tenant_id == tenant_id,
            WorkspaceMemberRow.workspace_id == workspace_id,
            WorkspaceMemberRow.user_id == user_id,
        )
    )).scalar_one_or_none()
    is_tenant_admin = tenant_role in {"admin", "super_admin"}
    if workspace.owner_id != user_id and membership is None:
        if workspace.is_personal or not is_tenant_admin:
            return []
    is_privileged = (
        workspace.owner_id == user_id
        or is_tenant_admin
        or (membership is not None and membership.role in {"admin", "owner"})
    )

    stmt = select(VaultFolderRow).where(
        VaultFolderRow.tenant_id == tenant_id,
        VaultFolderRow.workspace_id == workspace_id,
    )
    if not include_deleted:
        stmt = stmt.where(VaultFolderRow.deleted_at.is_(None))
    all_rows = list((await db.execute(stmt)).scalars().all())

    from cyrenza.security.walls import excluded_entities_for_user

    excluded = await excluded_entities_for_user(
        user_id=user_id,
        tenant_id=tenant_id,
        db=db,
    )

    def directly_visible(row: VaultFolderRow) -> bool:
        if row.entity_type and row.entity_id:
            if (str(row.entity_type), str(row.entity_id)) in excluded:
                return False
        if is_privileged or row.access_level in (None, "workspace"):
            return True
        if row.owner_id == user_id:
            return True
        return (
            row.access_level == "restricted"
            and user_id in (row.allowed_users or [])
        )

    by_id = {str(row.id): row for row in all_rows}
    direct_ids = {str(row.id) for row in all_rows if directly_visible(row)}

    def ancestry_visible(row: VaultFolderRow) -> bool:
        seen: set[str] = set()
        current = row
        while current.parent_id is not None:
            parent_key = str(current.parent_id)
            if parent_key in seen or parent_key not in direct_ids:
                return False
            seen.add(parent_key)
            parent = by_id.get(parent_key)
            if parent is None:
                return False
            current = parent
        return True

    rows = [
        row for row in all_rows
        if str(row.id) in direct_ids and ancestry_visible(row)
    ]
    if requested_ids is not None:
        requested = {str(item) for item in requested_ids}
        rows = [row for row in rows if str(row.id) in requested]
    if parent_id is not ...:
        rows = [row for row in rows if row.parent_id == parent_id]
    rows.sort(key=lambda row: (row.name.casefold(), str(row.id)))
    return rows


async def authorized_vault_folder(
    *,
    tenant_id: str,
    user_id: str,
    folder_id: str,
    db: Any,
    include_deleted: bool = False,
    tenant_role: str | None = None,
) -> VaultFolderRow | None:
    """Resolve one folder without exposing its workspace before authorization."""
    candidate = (await db.execute(
        select(VaultFolderRow).where(
            VaultFolderRow.id == folder_id,
            VaultFolderRow.tenant_id == tenant_id,
        )
    )).scalar_one_or_none()
    if candidate is None:
        return None
    rows = await authorized_vault_folders(
        tenant_id=tenant_id,
        workspace_id=str(candidate.workspace_id),
        user_id=user_id,
        db=db,
        requested_ids=[folder_id],
        include_deleted=include_deleted,
        tenant_role=tenant_role,
    )
    return rows[0] if rows else None
