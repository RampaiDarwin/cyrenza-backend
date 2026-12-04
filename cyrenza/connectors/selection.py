"""Browse configured CRE source systems before importing Deal evidence."""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import quote

import httpx

from cyrenza.connectors.base import ConnectorContext
from cyrenza.connectors.http import graph_continuation_url
from cyrenza.connectors.runtime_credentials import get_decrypted_credentials
from cyrenza.exceptions import ConnectorError

SUPPORTED_SELECTION_CONNECTORS = frozenset({
    "google_drive", "onedrive", "gmail", "outlook",
})

_GOOGLE_DRIVE_API = "https://www.googleapis.com/drive/v3"
_GMAIL_API = "https://gmail.googleapis.com/gmail/v1/users/me"
_GRAPH_API = "https://graph.microsoft.com/v1.0"


@dataclass(frozen=True)
class ConnectedSourceItem:
    resource_id: str
    name: str
    item_type: Literal["folder", "file", "thread"]
    is_container: bool
    mime_type: str | None = None
    size_bytes: int | None = None
    modified_at: str | None = None
    parent_id: str | None = None
    source_path: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ConnectedSourcePage:
    items: list[ConnectedSourceItem]
    next_cursor: str | None = None
    parent_id: str | None = None
    query: str | None = None


async def browse_connected_source(
    connector_type: str,
    ctx: ConnectorContext,
    *,
    parent_id: str | None = None,
    query: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> ConnectedSourcePage:
    """Return provider items without copying anything into Cyrenza."""
    if connector_type not in SUPPORTED_SELECTION_CONNECTORS:
        raise ConnectorError("This connected source does not support Deal selection")
    credentials = await get_decrypted_credentials(ctx, connector_type)
    token = str(credentials.get("access_token") or credentials.get("token") or "")
    if not token:
        raise ConnectorError("The connected source needs to be re-authorized")
    headers = {"Authorization": f"Bearer {token}"}
    if connector_type == "google_drive":
        return await _browse_google_drive(
            headers, parent_id=parent_id, query=query, cursor=cursor, limit=limit,
        )
    if connector_type == "onedrive":
        return await _browse_onedrive(
            headers, parent_id=parent_id, query=query, cursor=cursor, limit=limit,
        )
    if connector_type == "gmail":
        return await _browse_gmail(headers, query=query, cursor=cursor, limit=limit)
    return await _browse_outlook(headers, query=query, cursor=cursor, limit=limit)


async def _browse_google_drive(
    headers: dict[str, str],
    *,
    parent_id: str | None,
    query: str | None,
    cursor: str | None,
    limit: int,
) -> ConnectedSourcePage:
    q_parts = ["trashed=false"]
    if query:
        escaped = query.strip().replace("\\", "\\\\").replace("'", "\\'")
        q_parts.append(f"name contains '{escaped}'")
    else:
        escaped_parent = (parent_id or "root").replace("'", "\\'")
        q_parts.append(f"'{escaped_parent}' in parents")
    params: dict[str, Any] = {
        "q": " and ".join(q_parts),
        "pageSize": limit,
        "orderBy": "folder,name_natural",
        "fields": (
            "nextPageToken,files(id,name,mimeType,size,modifiedTime,parents,"
            "owners(emailAddress),shortcutDetails)"
        ),
        "supportsAllDrives": "true",
        "includeItemsFromAllDrives": "true",
    }
    if cursor:
        params["pageToken"] = cursor
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(
            f"{_GOOGLE_DRIVE_API}/files", headers=headers, params=params,
        )
        _raise_provider_error(response, "Google Drive")
    payload = response.json() or {}
    items: list[ConnectedSourceItem] = []
    for raw in payload.get("files") or []:
        mime = str(raw.get("mimeType") or "")
        is_folder = mime == "application/vnd.google-apps.folder"
        items.append(ConnectedSourceItem(
            resource_id=str(raw.get("id") or ""),
            name=str(raw.get("name") or "Untitled"),
            item_type="folder" if is_folder else "file",
            is_container=is_folder,
            mime_type=mime or None,
            size_bytes=_optional_int(raw.get("size")),
            modified_at=str(raw.get("modifiedTime") or "") or None,
            parent_id=(raw.get("parents") or [None])[0],
            metadata={
                "owner": ((raw.get("owners") or [{}])[0]).get("emailAddress"),
                "shortcut_target_id": (raw.get("shortcutDetails") or {}).get("targetId"),
            },
        ))
    return ConnectedSourcePage(
        items=items,
        next_cursor=payload.get("nextPageToken"),
        parent_id=parent_id,
        query=query,
    )


async def _browse_onedrive(
    headers: dict[str, str],
    *,
    parent_id: str | None,
    query: str | None,
    cursor: str | None,
    limit: int,
) -> ConnectedSourcePage:
    if cursor:
        url = _decode_graph_cursor(cursor)
        params: dict[str, Any] = {}
    elif query:
        escaped = quote(query.strip().replace("'", "''"), safe="")
        url = f"{_GRAPH_API}/me/drive/root/search(q='{escaped}')"
        params = {"$top": limit}
    elif parent_id:
        url = f"{_GRAPH_API}/me/drive/items/{quote(parent_id, safe='')}/children"
        params = {"$top": limit}
    else:
        url = f"{_GRAPH_API}/me/drive/root/children"
        params = {"$top": limit}
    params.setdefault(
        "$select",
        "id,name,size,file,folder,lastModifiedDateTime,parentReference,webUrl",
    )
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(url, headers=headers, params=params)
        _raise_provider_error(response, "OneDrive")
    payload = response.json() or {}
    items: list[ConnectedSourceItem] = []
    for raw in payload.get("value") or []:
        is_folder = bool(raw.get("folder"))
        parent = raw.get("parentReference") or {}
        items.append(ConnectedSourceItem(
            resource_id=str(raw.get("id") or ""),
            name=str(raw.get("name") or "Untitled"),
            item_type="folder" if is_folder else "file",
            is_container=is_folder,
            mime_type=((raw.get("file") or {}).get("mimeType") or None),
            size_bytes=_optional_int(raw.get("size")),
            modified_at=str(raw.get("lastModifiedDateTime") or "") or None,
            parent_id=parent.get("id"),
            source_path=parent.get("path"),
            metadata={"web_url": raw.get("webUrl")},
        ))
    next_link = payload.get("@odata.nextLink")
    return ConnectedSourcePage(
        items=items,
        next_cursor=_encode_graph_cursor(next_link) if next_link else None,
        parent_id=parent_id,
        query=query,
    )


async def _browse_gmail(
    headers: dict[str, str],
    *,
    query: str | None,
    cursor: str | None,
    limit: int,
) -> ConnectedSourcePage:
    params: dict[str, Any] = {"maxResults": limit}
    if query:
        params["q"] = query.strip()
    if cursor:
        params["pageToken"] = cursor
    async with httpx.AsyncClient(timeout=25) as client:
        response = await client.get(
            f"{_GMAIL_API}/threads", headers=headers, params=params,
        )
        _raise_provider_error(response, "Gmail")
        payload = response.json() or {}
        items: list[ConnectedSourceItem] = []
        for ref in payload.get("threads") or []:
            thread_id = str(ref.get("id") or "")
            if not thread_id:
                continue
            detail = await client.get(
                f"{_GMAIL_API}/threads/{thread_id}",
                headers=headers,
                params={
                    "format": "metadata",
                    "metadataHeaders": ["Subject", "From", "Date"],
                },
            )
            if detail.status_code != 200:
                continue
            thread = detail.json() or {}
            messages = thread.get("messages") or []
            last = messages[-1] if messages else {}
            header_map = _gmail_header_map(last)
            items.append(ConnectedSourceItem(
                resource_id=f"thread:{thread_id}",
                name=header_map.get("subject") or "No subject",
                item_type="thread",
                is_container=False,
                modified_at=header_map.get("date") or None,
                metadata={
                    "from": header_map.get("from"),
                    "snippet": thread.get("snippet") or ref.get("snippet"),
                    "message_count": len(messages),
                },
            ))
    return ConnectedSourcePage(
        items=items,
        next_cursor=payload.get("nextPageToken"),
        query=query,
    )


async def _browse_outlook(
    headers: dict[str, str],
    *,
    query: str | None,
    cursor: str | None,
    limit: int,
) -> ConnectedSourcePage:
    request_headers = {**headers, "ConsistencyLevel": "eventual"}
    if cursor:
        url = _decode_graph_cursor(cursor)
        params: dict[str, Any] = {}
    else:
        url = f"{_GRAPH_API}/me/messages"
        params = {
            "$top": min(limit * 2, 100),
            "$select": (
                "id,conversationId,subject,from,receivedDateTime,bodyPreview"
            ),
        }
        if query:
            escaped = query.strip().replace('"', '\\"')
            params["$search"] = f'"{escaped}"'
        else:
            params["$orderby"] = "receivedDateTime desc"
    async with httpx.AsyncClient(timeout=25) as client:
        response = await client.get(url, headers=request_headers, params=params)
        _raise_provider_error(response, "Outlook")
    payload = response.json() or {}
    seen: set[str] = set()
    items: list[ConnectedSourceItem] = []
    for raw in payload.get("value") or []:
        conversation_id = str(raw.get("conversationId") or raw.get("id") or "")
        if not conversation_id or conversation_id in seen:
            continue
        seen.add(conversation_id)
        sender = ((raw.get("from") or {}).get("emailAddress") or {})
        items.append(ConnectedSourceItem(
            resource_id=f"conversation:{conversation_id}",
            name=str(raw.get("subject") or "No subject"),
            item_type="thread",
            is_container=False,
            modified_at=str(raw.get("receivedDateTime") or "") or None,
            metadata={
                "from": sender.get("address"),
                "from_name": sender.get("name"),
                "snippet": raw.get("bodyPreview"),
            },
        ))
        if len(items) >= limit:
            break
    next_link = payload.get("@odata.nextLink")
    return ConnectedSourcePage(
        items=items,
        next_cursor=_encode_graph_cursor(next_link) if next_link else None,
        query=query,
    )


def _gmail_header_map(message: dict[str, Any]) -> dict[str, str]:
    headers = ((message.get("payload") or {}).get("headers") or [])
    return {
        str(entry.get("name") or "").lower(): str(entry.get("value") or "")
        for entry in headers
        if entry.get("name")
    }


def _optional_int(value: Any) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _encode_graph_cursor(url: str) -> str:
    return base64.urlsafe_b64encode(url.encode()).decode().rstrip("=")


def _decode_graph_cursor(cursor: str) -> str:
    try:
        url = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
    except (ValueError, UnicodeDecodeError) as exc:
        raise ConnectorError("Invalid connected-source cursor") from exc
    try:
        return graph_continuation_url(url)
    except ValueError as exc:
        raise ConnectorError("Invalid connected-source cursor") from exc


def _raise_provider_error(response: httpx.Response, provider: str) -> None:
    if response.status_code in {401, 403}:
        raise ConnectorError(f"{provider} needs to be re-authorized")
    if response.status_code >= 400:
        raise ConnectorError(
            f"{provider} could not list the selected source (HTTP {response.status_code})"
        )


__all__ = [
    "ConnectedSourceItem",
    "ConnectedSourcePage",
    "SUPPORTED_SELECTION_CONNECTORS",
    "browse_connected_source",
]
