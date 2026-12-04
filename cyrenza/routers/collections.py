"""Optional private Collections, without Deal or file-management modes."""

from __future__ import annotations

import base64
import binascii
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from cyrenza.app_deps import AuthContext, get_current_user, get_session
from cyrenza.app_utils import require_workspace_member
from cyrenza.collections import (
    add_collection_files,
    collection_files,
    collection_result_messages,
    delete_empty_collection,
    rename_collection,
    require_collection,
    selected_collection,
    set_collection_archived,
    set_selected_collection,
    visible_collections,
)
from cyrenza.models import AssistantResultOut, CollectionRow, MessageRow, WorkspaceRow

router = APIRouter(tags=["collections"])


class CollectionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workspace_id: str = Field(min_length=1, max_length=36)
    name: str = Field(min_length=1, max_length=255)
    deal_id: str | None = Field(default=None, max_length=36)
    file_ids: list[str] = Field(default_factory=list, max_length=100)


class CollectionOut(BaseModel):
    id: str
    name: str
    workspace_id: str
    deal_id: str | None = None
    archived_at: datetime | None = None


class CollectionRename(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=255)


class CollectionSelectionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workspace_id: str = Field(min_length=1, max_length=36)
    collection_id: str | None = Field(..., max_length=36)


class CollectionSelectionOut(BaseModel):
    collection_id: str | None
    source: Literal["last_selected", "recent_activity", "explicit_none", "none"]


class CollectionFileAdd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_ids: list[str] = Field(min_length=1, max_length=100)


class CollectionFileOut(BaseModel):
    file_id: str
    filename: str
    version: int
    status: str
    is_latest: bool


class CollectionFilesOut(BaseModel):
    files: list[CollectionFileOut]
    unavailable_material: bool


class CollectionResultOut(BaseModel):
    conversation_id: str
    conversation_title: str | None
    message_id: str
    result: AssistantResultOut


class CollectionResultsPage(BaseModel):
    items: list[CollectionResultOut]
    next_cursor: str | None = None


class _ResultCursor(BaseModel):
    """A scoped position, never an authorization grant or a hidden-row receipt."""
    model_config = ConfigDict(extra='forbid')
    version: Literal[1] = 1
    collection_id: str = Field(min_length=1, max_length=36)
    tenant_id: str = Field(min_length=1, max_length=36)
    user_id: str = Field(min_length=1, max_length=36)
    created_at: str = Field(min_length=10, max_length=64)
    message_id: str = Field(min_length=1, max_length=36)
    result_id: str = Field(min_length=1, max_length=128)


def _read_result_cursor(cursor: str, collection_id: str, auth: AuthContext, *, allow_naive: bool) -> _ResultCursor:
    try:
        position = _ResultCursor.model_validate_json(base64.b64decode(
            cursor + '=' * (-len(cursor) % 4), altchars=b'-_', validate=True))
        stamp = datetime.fromisoformat(position.created_at)
        if stamp.tzinfo is None and not allow_naive:
            raise ValueError('Cursor timestamp requires a timezone')
        if (position.collection_id, position.tenant_id, position.user_id) != (
                collection_id, auth.tenant_id, auth.user_id):
            raise ValueError('Cursor scope mismatch')
        return position
    except (ValueError, binascii.Error, ValidationError) as exc:
        raise HTTPException(422, 'Invalid Collection result cursor') from exc


async def _result_order_stamp(session, identifier: str, auth: AuthContext) -> str:
    from sqlalchemy import String, cast, select

    stamp = await session.scalar(select(cast(MessageRow.created_at, String)).where(
        MessageRow.id == identifier, MessageRow.tenant_id == auth.tenant_id))
    if stamp is None:
        raise HTTPException(409, 'Saved work changed. Refresh the Collection results.')
    return stamp


@router.post("/collections", response_model=CollectionOut, status_code=201)
async def create_collection(
    body: CollectionCreate, auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
):
    from cyrenza.security.purge_lock import require_account_write_access

    name = body.name.strip()
    if not name:
        raise HTTPException(422, "Collection name is required")
    await require_account_write_access(session, auth.user_id, tenant_id=auth.tenant_id)
    await require_workspace_member(body.workspace_id, auth, session, min_role="editor")
    private_account = await session.get(WorkspaceRow, body.workspace_id)
    if not private_account or not private_account.is_personal or private_account.owner_id != auth.user_id:
        raise HTTPException(403, "Collections belong to the professional's private account")
    if body.deal_id:
        from cyrenza.security.deal_access import require_deal_access

        await require_deal_access(deal_id=body.deal_id, auth=auth, session=session,
                                  expected_workspace_id=body.workspace_id)
    row = CollectionRow(tenant_id=auth.tenant_id, workspace_id=body.workspace_id,
                        owner_id=auth.user_id, name=name, deal_id=body.deal_id)
    session.add(row)
    await session.flush()
    if body.file_ids:
        await add_collection_files(collection=row, file_ids=body.file_ids, auth=auth, session=session)
    await session.commit()
    return CollectionOut(id=row.id, name=row.name, workspace_id=row.workspace_id, deal_id=row.deal_id)


@router.get("/collections", response_model=list[CollectionOut])
async def list_collections(
    workspace_id: str = Query(...), include_archived: bool = Query(False),
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
):
    rows = await visible_collections(auth=auth, session=session, workspace_id=workspace_id,
                                     include_archived=include_archived)
    return [CollectionOut(id=row.id, name=row.name, workspace_id=row.workspace_id,
                          deal_id=row.deal_id, archived_at=row.archived_at) for row in rows]


@router.get("/collections/selection", response_model=CollectionSelectionOut)
async def get_collection_selection(
    workspace_id: str = Query(...), auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
):
    row, source = await selected_collection(auth=auth, session=session, workspace_id=workspace_id)
    return CollectionSelectionOut(collection_id=row.id if row else None, source=source)


@router.put("/collections/selection", response_model=CollectionSelectionOut)
async def update_collection_selection(
    body: CollectionSelectionUpdate, auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
):
    await set_selected_collection(auth=auth, session=session, workspace_id=body.workspace_id,
                                  collection_id=body.collection_id)
    await session.commit()
    return CollectionSelectionOut(collection_id=body.collection_id,
                                  source="last_selected" if body.collection_id else "explicit_none")


@router.get("/collections/{collection_id}", response_model=CollectionOut)
async def get_collection(collection_id: str, auth: AuthContext = Depends(get_current_user), session=Depends(get_session)):
    row = await require_collection(collection_id, auth=auth, session=session)
    return CollectionOut(id=row.id, name=row.name, workspace_id=row.workspace_id,
                         deal_id=row.deal_id, archived_at=row.archived_at)


@router.patch("/collections/{collection_id}", response_model=CollectionOut)
async def update_collection(
    collection_id: str, body: CollectionRename,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
):
    row = await require_collection(collection_id, auth=auth, session=session, min_role="editor")
    name = body.name.strip()
    if not name:
        raise HTTPException(422, "Collection name is required")
    await rename_collection(auth=auth, session=session, collection=row, name=name)
    await session.commit()
    return CollectionOut(id=row.id, name=row.name, workspace_id=row.workspace_id,
                         deal_id=row.deal_id, archived_at=row.archived_at)


@router.post("/collections/{collection_id}/archive", response_model=CollectionOut)
async def archive_collection(
    collection_id: str, auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
):
    row = await require_collection(collection_id, auth=auth, session=session, min_role="editor")
    await set_collection_archived(auth=auth, session=session, collection=row, archived=True)
    await session.commit()
    return CollectionOut(id=row.id, name=row.name, workspace_id=row.workspace_id,
                         deal_id=row.deal_id, archived_at=row.archived_at)


@router.post("/collections/{collection_id}/restore", response_model=CollectionOut)
async def restore_collection(
    collection_id: str, auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
):
    row = await require_collection(collection_id, auth=auth, session=session, min_role="editor")
    await set_collection_archived(auth=auth, session=session, collection=row, archived=False)
    await session.commit()
    return CollectionOut(id=row.id, name=row.name, workspace_id=row.workspace_id,
                         deal_id=row.deal_id, archived_at=row.archived_at)


@router.delete("/collections/{collection_id}", status_code=204)
async def remove_empty_collection(
    collection_id: str, auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
):
    row = await require_collection(collection_id, auth=auth, session=session, min_role="editor")
    await delete_empty_collection(auth=auth, session=session, collection=row)
    await session.commit()


@router.post("/collections/{collection_id}/files", response_model=CollectionFilesOut)
async def add_files(
    collection_id: str, body: CollectionFileAdd,
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
):
    from cyrenza.security.purge_lock import require_account_write_access

    row = await require_collection(collection_id, auth=auth, session=session, min_role="editor")
    await require_account_write_access(session, auth.user_id, tenant_id=auth.tenant_id)
    await add_collection_files(collection=row, file_ids=body.file_ids, auth=auth, session=session)
    await session.commit()
    files, unavailable = await collection_files(collection=row, auth=auth, session=session)
    return CollectionFilesOut(files=[CollectionFileOut(file_id=file.id, filename=file.filename,
        version=file.version, status=file.status, is_latest=file.is_latest) for file in files],
        unavailable_material=unavailable)


@router.get("/collections/{collection_id}/files", response_model=CollectionFilesOut)
async def list_files(collection_id: str, auth: AuthContext = Depends(get_current_user), session=Depends(get_session)):
    row = await require_collection(collection_id, auth=auth, session=session)
    files, unavailable = await collection_files(collection=row, auth=auth, session=session)
    return CollectionFilesOut(files=[CollectionFileOut(file_id=file.id, filename=file.filename,
        version=file.version, status=file.status, is_latest=file.is_latest) for file in files],
        unavailable_material=unavailable)


@router.get("/collections/{collection_id}/results", response_model=CollectionResultsPage)
async def list_results(
    collection_id: str, limit: int = Query(50, ge=1, le=100),
    cursor: str | None = Query(None, min_length=1, max_length=2048),
    auth: AuthContext = Depends(get_current_user), session=Depends(get_session),
):
    """Find saved work across private conversations without exposing execution."""
    from cyrenza.pipeline.presentation import project_assistant_results
    from cyrenza.security.derived_access import (
        evidence_references,
        require_conversation_evidence_access,
        require_material_access,
    )

    collection = await require_collection(collection_id, auth=auth, session=session)
    position = _read_result_cursor(cursor, collection_id, auth,
        allow_naive=session.get_bind().dialect.name == 'sqlite') if cursor else None
    after = (position.created_at, position.message_id) if position else None
    include_boundary = position is not None
    results: list[CollectionResultOut] = []
    positions: list[tuple[str, str]] = []
    checked: set[tuple[str, str]] = set()
    # As in Vault browsing, fill a visible page instead of limiting before
    # authorization. Batches bound memory, not access to the older catalogue.
    while len(results) <= limit:
        rows = await collection_result_messages(session=session, collection=collection, auth=auth,
            limit=100, after=after, include_boundary=include_boundary)
        if not rows:
            break
        for message, conversation in rows:
            items = project_assistant_results(message.tool_calls)
            if not items:
                continue
            try:
                await require_conversation_evidence_access(
                    conversation=conversation, auth=auth, session=session, checked=checked)
                await require_material_access(references=evidence_references(message.tool_calls),
                                              auth=auth, session=session, checked=checked)
            except HTTPException as exc:
                if exc.status_code not in {403, 404, 409}:
                    raise
                continue
            if position and message.id == position.message_id:
                boundary = next((index for index, item in enumerate(items)
                                 if item['result_id'] == position.result_id), None)
                if boundary is None:
                    raise HTTPException(409, 'Saved work changed. Refresh the Collection results.')
                items = items[boundary + 1:]
            for item in items:
                results.append(CollectionResultOut(conversation_id=conversation.id,
                    conversation_title=conversation.title, message_id=message.id,
                    result=AssistantResultOut.model_validate(item)))
                positions.append((message.id, item['result_id']))
                if len(results) > limit:
                    break
            if len(results) > limit:
                break
        if len(results) > limit:
            break
        last_id = rows[-1][0].id
        after = (await _result_order_stamp(session, last_id, auth), last_id)
        include_boundary = False
    next_cursor = None
    if len(results) > limit:
        identifier, result_id = positions[limit - 1]
        stamp = await _result_order_stamp(session, identifier, auth)
        payload = _ResultCursor(collection_id=collection_id, tenant_id=auth.tenant_id,
            user_id=auth.user_id, created_at=stamp, message_id=identifier, result_id=result_id)
        next_cursor = base64.urlsafe_b64encode(payload.model_dump_json().encode()).decode().rstrip('=')
    return CollectionResultsPage(items=results[:limit], next_cursor=next_cursor)
