"""One private Collection boundary for continuing Assistant work.

Collection membership does not grant a file, Deal or conversation permission.
Every read rechecks the existing source guards. Sharing is deliberately absent
until its file/conversation disclosure rules are proved separately.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import String, case, cast, func, or_, select

from cyrenza.app_utils import require_workspace_member
from cyrenza.models import CollectionFileRow, CollectionRow, ConversationRow, MessageRow, UserRow, VaultFileRow

_SELECTION_PREFERENCE = "selected_collection_by_account"


def _saved_selections(preferences: dict | None) -> dict:
    raw = (preferences or {}).get(_SELECTION_PREFERENCE)
    return dict(raw) if isinstance(raw, dict) else {}


async def _lock_collection_owner(*, auth, session) -> UserRow:
    """Take the preference writer lock before Collection locks or purge fencing.

    Upgrading simultaneous shared account fences to exclusive preference locks
    deadlocks. Acquire the stronger lock first; preserve the existing account
    deletion guard and fresh preference values.
    """
    from cyrenza.security.purge_lock import require_account_write_access

    user = await session.scalar(select(UserRow).where(
        UserRow.id == auth.user_id, UserRow.tenant_id == auth.tenant_id,
    ).with_for_update().execution_options(populate_existing=True))
    if user is None:
        raise HTTPException(404, "Account not found")
    await require_account_write_access(session, auth.user_id, tenant_id=auth.tenant_id)
    return user


async def visible_collections(*, auth, session, workspace_id: str, include_archived: bool = False):
    """Sidebar folders ordered by real conversation activity, not renames."""
    await require_workspace_member(workspace_id, auth, session, min_role="viewer")
    latest_work = (select(func.max(MessageRow.created_at))
    .join(ConversationRow, ConversationRow.id == MessageRow.conversation_id).where(
        MessageRow.tenant_id == auth.tenant_id,
        MessageRow.role.in_(("user", "assistant")),
        ConversationRow.tenant_id == auth.tenant_id,
        ConversationRow.workspace_id == workspace_id,
        ConversationRow.user_id == auth.user_id,
        ConversationRow.collection_id == CollectionRow.id,
        ConversationRow.status.in_(("active", "archived")),
    ).correlate(CollectionRow).scalar_subquery())
    query = select(CollectionRow).where(
        CollectionRow.tenant_id == auth.tenant_id,
        CollectionRow.workspace_id == workspace_id,
        CollectionRow.owner_id == auth.user_id,
    )
    if not include_archived:
        query = query.where(CollectionRow.archived_at.is_(None))
    # Actual work outranks unused folders. Creation time breaks ties only when
    # no instruction/result exists; rename, pin and archive timestamps do not.
    rows = (await session.scalars(query.order_by(
        latest_work.is_(None), latest_work.desc(), CollectionRow.created_at.desc(), CollectionRow.id,
    ))).all()
    visible = []
    for row in rows:
        try:
            await require_collection(row.id, auth=auth, session=session, workspace_id=workspace_id)
        except HTTPException as exc:
            if exc.status_code not in {403, 404}:
                raise
        else:
            visible.append(row)
    return visible


async def selected_collection(*, auth, session, workspace_id: str):
    """Explicit choice wins; absent preference falls back to recent work."""
    await require_workspace_member(workspace_id, auth, session, min_role="viewer")
    user = await session.get(UserRow, auth.user_id)
    if user is None or user.tenant_id != auth.tenant_id:
        raise HTTPException(404, "Account not found")
    choices = _saved_selections(user.preferences)
    if workspace_id in choices:
        wanted = choices[workspace_id]
        if wanted is None:
            return None, "explicit_none"
        if isinstance(wanted, str):
            try:
                row = await require_collection(wanted, auth=auth, session=session, workspace_id=workspace_id)
            except HTTPException as exc:
                if exc.status_code not in {403, 404}:
                    raise
            else:
                if row.archived_at is None:
                    return row, "last_selected"
    rows = await visible_collections(auth=auth, session=session, workspace_id=workspace_id)
    return (rows[0], "recent_activity") if rows else (None, "none")


async def set_selected_collection(*, auth, session, workspace_id: str, collection_id: str | None):
    user = await _lock_collection_owner(auth=auth, session=session)
    await require_workspace_member(workspace_id, auth, session, min_role="viewer")
    if collection_id is not None:
        row = await require_collection(collection_id, auth=auth, session=session, workspace_id=workspace_id)
        if row.archived_at is not None:
            raise HTTPException(409, "Restore this Collection before selecting it")
    preferences = dict(user.preferences or {})
    choices = _saved_selections(preferences)
    choices[workspace_id] = collection_id
    preferences[_SELECTION_PREFERENCE] = choices
    user.preferences = preferences
    await session.flush()


async def clear_selected_collection(*, auth, session, collection: CollectionRow):
    """Archive/delete falls back to another active folder, never stale scope."""
    user = await _lock_collection_owner(auth=auth, session=session)
    preferences = dict(user.preferences or {})
    choices = _saved_selections(preferences)
    if choices.get(collection.workspace_id) != collection.id:
        return
    choices.pop(collection.workspace_id, None)
    preferences[_SELECTION_PREFERENCE] = choices
    user.preferences = preferences
    await session.flush()


async def rename_collection(*, auth, session, collection: CollectionRow, name: str):
    from cyrenza.security.purge_lock import require_account_write_access

    await require_account_write_access(session, auth.user_id, tenant_id=auth.tenant_id)
    await session.refresh(collection, with_for_update=True)
    collection.name = name
    collection.updated_at = datetime.now(UTC)
    await session.flush()


async def set_collection_archived(*, auth, session, collection: CollectionRow, archived: bool):
    await _lock_collection_owner(auth=auth, session=session)
    await session.refresh(collection, with_for_update=True)
    if archived and collection.archived_at is None:
        collection.archived_at = datetime.now(UTC)
        await clear_selected_collection(auth=auth, session=session, collection=collection)
    elif not archived:
        collection.archived_at = None
    await session.flush()


async def delete_empty_collection(*, auth, session, collection: CollectionRow):
    """Remove only an empty folder; never cascade professional history."""
    await _lock_collection_owner(auth=auth, session=session)
    await session.refresh(collection, with_for_update=True)
    conversations = await session.scalar(select(ConversationRow.id).where(
        ConversationRow.collection_id == collection.id, ConversationRow.tenant_id == auth.tenant_id).limit(1))
    material = await session.scalar(select(CollectionFileRow.id).where(
        CollectionFileRow.collection_id == collection.id, CollectionFileRow.tenant_id == auth.tenant_id).limit(1))
    if conversations or material:
        raise HTTPException(409, "This Collection contains work or material. Archive it instead")
    await clear_selected_collection(auth=auth, session=session, collection=collection)
    await session.delete(collection)
    await session.flush()


async def require_collection(
    collection_id: str, *, auth, session, workspace_id: str | None = None,
    min_role: str = "viewer",
) -> CollectionRow:
    row = await session.get(CollectionRow, collection_id, populate_existing=True)
    if (
        row is None or row.tenant_id != auth.tenant_id or row.owner_id != auth.user_id
        or (workspace_id is not None and row.workspace_id != workspace_id)
    ):
        raise HTTPException(404, "Collection not found")
    await require_workspace_member(row.workspace_id, auth, session, min_role=min_role)
    if row.deal_id:
        from cyrenza.security.deal_access import require_deal_access

        await require_deal_access(deal_id=row.deal_id, auth=auth, session=session,
                                  expected_workspace_id=row.workspace_id)
    return row


async def add_collection_files(*, collection: CollectionRow, file_ids: list[str], auth, session) -> list[str]:
    """Admit exact files, including still-processing uploads, without widening ACL."""
    if not file_ids:
        return []
    from cyrenza.vault.acl import authorized_vault_files

    ids = list(dict.fromkeys(file_ids))
    if len(ids) > 100:
        raise HTTPException(422, "Add at most 100 files at a time")
    files = await authorized_vault_files(
        tenant_id=auth.tenant_id, workspace_id=collection.workspace_id,
        user_id=auth.user_id, db=session, requested_ids=ids,
        latest_only=False, include_pending=True, tenant_role=auth.role,
    )
    allowed = {row.id: row for row in files if row.status in {"ready", "pending", "quarantined"}}
    if set(ids) != set(allowed):
        raise HTTPException(404, "One or more files are unavailable")
    # Admissions from simultaneous conversations share one authority lock;
    # retries must not race the unique exact-version link.
    await session.refresh(collection, with_for_update=True)
    existing = set((await session.scalars(select(CollectionFileRow.vault_file_id).where(
        CollectionFileRow.collection_id == collection.id,
        CollectionFileRow.tenant_id == auth.tenant_id,
        CollectionFileRow.vault_file_id.in_(ids),
    ))).all())
    for file_id in ids:
        if file_id not in existing:
            session.add(CollectionFileRow(
                tenant_id=auth.tenant_id, workspace_id=collection.workspace_id,
                collection_id=collection.id, vault_file_id=file_id,
                added_by_user_id=auth.user_id,
            ))
    await session.flush()
    return ids


async def collection_files(*, collection: CollectionRow, auth, session):
    """Return visible exact versions and whether linked material is unavailable."""
    from cyrenza.vault.acl import authorized_vault_files

    ids = list((await session.scalars(select(CollectionFileRow.vault_file_id).where(
        CollectionFileRow.tenant_id == auth.tenant_id,
        CollectionFileRow.collection_id == collection.id,
    ).order_by(CollectionFileRow.created_at))).all())
    if not ids:
        return [], False
    rows = await authorized_vault_files(
        tenant_id=auth.tenant_id, workspace_id=collection.workspace_id,
        user_id=auth.user_id, db=session, requested_ids=ids,
        latest_only=False, include_pending=True, tenant_role=auth.role,
    )
    visible = {row.id: row for row in rows}
    return [visible[identifier] for identifier in ids if identifier in visible], len(visible) != len(ids)


async def unresolved_collection_versions(files, *, session) -> list[VaultFileRow]:
    """Retained ancestors do not invalidate an admitted current replacement.

    Only a proven lineage counts. Matching filenames or higher version numbers
    are not authority to substitute another source.
    """
    retained = {file.id: file for file in files if not file.is_latest and file.status == "ready"}
    covered: set[str] = set()
    for current in files:
        if not current.is_latest or current.status != "ready":
            continue
        parent_id = current.parent_file_id
        visited = {current.id}
        while parent_id and parent_id not in visited and len(visited) <= 1000:
            visited.add(parent_id)
            ancestor = await session.get(VaultFileRow, parent_id)
            if ancestor is None or (ancestor.tenant_id, ancestor.workspace_id) != (current.tenant_id, current.workspace_id):
                break
            covered.add(ancestor.id)
            parent_id = ancestor.parent_file_id
    return [row for identifier, row in retained.items() if identifier not in covered]


async def carry_collection_replacement(*, session, previous_file_id: str, replacement_file_id: str) -> None:
    """Carry a clean version handoff into existing Collections, never their outputs.

    A link is not an access grant: every subsequent read rechecks exact-source
    permissions. The old link and all historical result receipts remain intact.
    """
    previous = await session.get(VaultFileRow, previous_file_id)
    replacement = await session.get(VaultFileRow, replacement_file_id)
    if (not previous or not replacement or replacement.status != "ready"
        or replacement.security_status != "clean" or not replacement.is_latest
        or (previous.tenant_id, previous.workspace_id) != (replacement.tenant_id, replacement.workspace_id)):
        raise ValueError("A Collection replacement requires a current clean source in the same account")
    # The handoff may already have changed currentness in this transaction.
    # Check ancestry even when a direct caller still holds a current ancestor.
    parent_id, visited = replacement.parent_file_id, {replacement.id}
    while parent_id and parent_id not in visited and len(visited) <= 1000:
        visited.add(parent_id)
        ancestor = await session.get(VaultFileRow, parent_id)
        if ancestor is None or (ancestor.tenant_id, ancestor.workspace_id) != (replacement.tenant_id, replacement.workspace_id):
            break
        if ancestor.id == previous.id:
            break
        parent_id = ancestor.parent_file_id
    if parent_id != previous.id:
        raise ValueError("Collection replacement does not descend from its retained source")
    collections = list((await session.scalars(select(CollectionRow).join(
        CollectionFileRow, CollectionFileRow.collection_id == CollectionRow.id,
    ).where(CollectionRow.tenant_id == previous.tenant_id,
            CollectionRow.workspace_id == previous.workspace_id,
            CollectionFileRow.vault_file_id == previous.id,
            CollectionFileRow.tenant_id == previous.tenant_id,
    ).order_by(CollectionRow.id).with_for_update(of=CollectionRow))).all())
    for collection in collections:
        exists = await session.scalar(select(CollectionFileRow.id).where(
            CollectionFileRow.collection_id == collection.id,
            CollectionFileRow.vault_file_id == replacement.id,
            CollectionFileRow.tenant_id == previous.tenant_id,
        ))
        if not exists:
            session.add(CollectionFileRow(tenant_id=collection.tenant_id,
                workspace_id=collection.workspace_id, collection_id=collection.id,
                vault_file_id=replacement.id, added_by_user_id=replacement.owner_id))
    await session.flush()


def _collection_search_order(query: str, *fields):
    """Bounded finding terms over saved result metadata, never chat-body truth."""
    ignored = {"the", "and", "this", "that", "with", "from", "for", "you", "our", "please",
               "show", "find", "open", "previous", "earlier", "saved", "result", "results", "work",
               "table", "tables", "document", "documents", "file", "files", "already", "what", "which", "have", "done", "use", "same"}
    terms = list(dict.fromkeys(word.lower() for word in re.findall(r"[^\W_]+", query[:1000])
                              if len(word) > 2 and word.lower() not in ignored))[:32]
    matches = [or_(*(field.ilike(f"%{word}%") for field in fields)) for word in terms]
    return matches, sum((case((match, 1), else_=0) for match in matches), 0)


async def collection_result_messages(*, session, collection: CollectionRow, auth, limit: int, query: str = "",
                                     exclude_conversation_id: str | None = None,
                                     after: tuple[str, str] | None = None, include_boundary: bool = False):
    """Bounded result candidates; callers must apply derived-evidence guards."""
    statement = (select(MessageRow, ConversationRow)
        .join(ConversationRow, ConversationRow.id == MessageRow.conversation_id)
        .where(ConversationRow.collection_id == collection.id,
               ConversationRow.tenant_id == auth.tenant_id,
               ConversationRow.workspace_id == collection.workspace_id,
               ConversationRow.user_id == auth.user_id,
               ConversationRow.status.in_(("active", "archived")),
               MessageRow.tenant_id == auth.tenant_id,
               MessageRow.role == "assistant", MessageRow.tool_calls.is_not(None)))
    if exclude_conversation_id:
        statement = statement.where(ConversationRow.id != exclude_conversation_id)
    if after:
        raw_stamp, identifier = after
        # SQLite CURRENT_TIMESTAMP omits fractions while its datetime binder
        # adds them. Compare the exact stored order key there; PostgreSQL keeps
        # its native timestamp comparison. Both preserve the query's ordering.
        sqlite = session.get_bind().dialect.name == 'sqlite'
        stamp = raw_stamp if sqlite else datetime.fromisoformat(raw_stamp)
        ordered_time = cast(MessageRow.created_at, String) if sqlite else MessageRow.created_at
        statement = statement.where(or_(ordered_time < stamp,
            (ordered_time == stamp) &
            (MessageRow.id >= identifier if include_boundary else MessageRow.id > identifier)))
    matches, relevance = _collection_search_order(query, cast(MessageRow.tool_calls, String), ConversationRow.title)
    if matches:
        statement = statement.where(or_(*matches)).order_by(relevance.desc())
    return (await session.execute(statement.order_by(MessageRow.created_at.desc(), MessageRow.id)
                                  .limit(min(max(limit, 1), 100) * 4))).all()


async def collection_artifact_candidates(*, session, collection: CollectionRow, auth, query: str, limit: int = 10,
                                       exclude_conversation_id: str | None = None):
    """Find actual output rows across the same Collection, not only its recent chats."""
    from cyrenza.models import ArtifactRow

    statement = (select(ArtifactRow, ConversationRow)
        .join(ConversationRow, ConversationRow.id == ArtifactRow.conversation_id)
        .where(ArtifactRow.tenant_id == auth.tenant_id, ArtifactRow.deleted_at.is_(None),
               ConversationRow.tenant_id == auth.tenant_id,
               ConversationRow.workspace_id == collection.workspace_id,
               ConversationRow.user_id == auth.user_id,
               ConversationRow.collection_id == collection.id,
               ConversationRow.status.in_(("active", "archived"))))
    if exclude_conversation_id:
        statement = statement.where(ConversationRow.id != exclude_conversation_id)
    matches, relevance = _collection_search_order(query, ArtifactRow.title, ConversationRow.title)
    if matches:
        statement = statement.where(or_(*matches)).order_by(relevance.desc())
    return (await session.execute(statement.order_by(ArtifactRow.created_at.desc(), ArtifactRow.id)
                                  .limit(min(max(limit, 1), 20)))).all()
