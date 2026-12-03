"""Phase H.5 batch 2 (2026-05-16) — Google Drive connector.

Pulls files from the authenticated user's Drive via the Drive API
v3. Each file stages as one vault file with Phase H
firm_knowledge_class derived from owner direction relative to the
firm's domain set.

Scopes used: ``drive.readonly`` (read-only access). Same Google
OAuth infrastructure the Gmail connector uses.

Pagination strategy: ``files.list`` with ``q="trashed=false"`` +
``orderBy="modifiedTime desc"``; per-file metadata pull for the
fields the classifier reads; ``files.get?alt=media`` for the bytes.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Mapping
from datetime import datetime
from typing import Any

import httpx

from cyrenza.config import get_settings
from cyrenza.connectors.base import (
    ConnectionStatus,
    ConnectorContext,
    ConnectorResource,
)
from cyrenza.connectors.drive._file_base import (
    FileConnectorBase,
    NormalisedFile,
)
from cyrenza.connectors.http import download_source_bytes

logger = logging.getLogger(__name__)


_DRIVE_API = "https://www.googleapis.com/drive/v3"
_GOOGLE_USERINFO = "https://www.googleapis.com/oauth2/v1/userinfo"
_DRIVE_PAGE_SIZE = 100
_DRIVE_MAX_PAGES = 30
_DRIVE_MAX_FOLDER_DEPTH = 12
# Per-file body size cap. Files larger than this are reported as skipped;
# Cyrenza never pretends that unreceived content was ingested.
_DRIVE_MAX_BYTES = 50 * 1024 * 1024  # 50 MB

# Google Workspace native types (Docs / Sheets / Slides) need
# export rather than download. Map to the most useful export MIME.
_GOOGLE_EXPORT_MAP: dict[str, tuple[str, str]] = {
    "application/vnd.google-apps.document":
        ("text/plain", "txt"),
    "application/vnd.google-apps.spreadsheet":
        ("text/csv", "csv"),
    "application/vnd.google-apps.presentation":
        ("text/plain", "txt"),
}


class GoogleDriveConnector(FileConnectorBase):
    """Google Drive / Google Workspace files connector."""

    @property
    def connector_type(self) -> str:
        return "google_drive"

    @property
    def display_name(self) -> str:
        return "Google Drive / Google Workspace Files"

    @property
    def auth_method(self) -> str:
        return "oauth2"

    @property
    def required_scopes(self) -> list[str]:
        return [
            "https://www.googleapis.com/auth/drive.readonly",
            "https://www.googleapis.com/auth/userinfo.email",
        ]

    def get_oauth_config(self) -> dict | None:
        return {
            "authorize_url": "https://accounts.google.com/o/oauth2/v2/auth",
            "token_url": "https://oauth2.googleapis.com/token",
            "client_id_setting": "google_oauth_client_id",
            "client_secret_setting": "google_oauth_client_secret",
            "scopes": self.required_scopes,
        }

    # ------------------------------------------------------------------
    # Auth + health.
    # ------------------------------------------------------------------

    async def authenticate(
        self, credentials: dict, ctx: ConnectorContext,
    ) -> bool:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    f"{_DRIVE_API}/about",
                    headers=self._auth_headers(credentials),
                    params={"fields": "user"},
                )
                return resp.status_code == 200
        # rationale: connector best-effort; per-call failure logged + the sync engine retries on the next tick
        except Exception:
            return False

    async def test_connection(
        self, ctx: ConnectorContext,
    ) -> ConnectionStatus:
        from cyrenza.connectors.runtime_credentials import (
            get_decrypted_credentials,
        )
        try:
            creds = await get_decrypted_credentials(
                ctx, self.connector_type,
            )
        # rationale: connector best-effort; per-call failure logged + the sync engine retries on the next tick
        except Exception as e:
            return ConnectionStatus(
                connected=False, message=f"No credentials: {e}",
            )
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    f"{_DRIVE_API}/about",
                    headers=self._auth_headers(creds),
                    params={"fields": "user,storageQuota"},
                )
                if resp.status_code == 200:
                    payload = resp.json() or {}
                    return ConnectionStatus(
                        connected=True,
                        message="Google Drive reachable",
                        details={
                            "email": (payload.get("user") or {}).get(
                                "emailAddress", "",
                            ),
                            "display_name": (
                                payload.get("user") or {}
                            ).get("displayName", ""),
                        },
                    )
                return ConnectionStatus(
                    connected=False, message=f"HTTP {resp.status_code}",
                )
        # rationale: connector best-effort; per-call failure logged + the sync engine retries on the next tick
        except Exception as e:
            return ConnectionStatus(connected=False, message=str(e))

    async def list_resources(
        self, ctx: ConnectorContext,
    ) -> list[ConnectorResource]:
        return [
            ConnectorResource(
                resource_id="files",
                name="All Drive Files",
                resource_type="drive_files",
                description=(
                    "Every accessible file in the user's Drive "
                    "(My Drive + shared drives the user has access to)"
                ),
            ),
        ]

    # ------------------------------------------------------------------
    # FileConnectorBase overrides.
    # ------------------------------------------------------------------

    async def _authenticated_user_email(
        self, ctx: ConnectorContext,
    ) -> str | None:
        from cyrenza.connectors.runtime_credentials import (
            get_decrypted_credentials,
        )
        try:
            creds = await get_decrypted_credentials(
                ctx, self.connector_type,
            )
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    _GOOGLE_USERINFO,
                    headers=self._auth_headers(creds),
                )
                if resp.status_code == 200:
                    return (resp.json() or {}).get("email")
        # rationale: connector best-effort; per-call failure logged + the sync engine retries on the next tick
        except Exception as e:
            logger.warning(
                "google_drive_userinfo_failed",
                extra={"error": str(e)[:200]},
            )
        return None

    async def _fetch_files(
        self, ctx: ConnectorContext,
        *,
        since: datetime | None = None,
        resource_ids: list[str] | None = None,
    ) -> AsyncIterator[NormalisedFile]:
        from cyrenza.connectors.runtime_credentials import (
            connector_request_authorization,
            get_decrypted_credentials,
        )
        creds = await get_decrypted_credentials(ctx, self.connector_type)
        headers = self._auth_headers(creds)

        # Drive query syntax: build a filter expression.
        q_parts = ["trashed=false"]
        if since:
            iso_since = since.strftime("%Y-%m-%dT%H:%M:%S")
            q_parts.append(f"modifiedTime > '{iso_since}'")
        q_string = " and ".join(q_parts)

        fields = (
            "nextPageToken,files(id,name,mimeType,size,"
            "modifiedTime,owners(emailAddress),sharingUser(emailAddress),"
            "parents)"
        )

        async with httpx.AsyncClient(timeout=30, proxy=get_settings().outbound_http_proxy,
                event_hooks={"request": [connector_request_authorization(ctx, self.connector_type)]}) as client:
            if resource_ids:
                for resource_id in resource_ids:
                    file_id = resource_id.removeprefix("file:").removeprefix("folder:")
                    detail = await client.get(
                        f"{_DRIVE_API}/files/{file_id}",
                        headers=headers,
                        params={
                            "fields": (
                                "id,name,mimeType,size,modifiedTime,"
                                "owners(emailAddress),sharingUser(emailAddress),parents"
                            ),
                            "supportsAllDrives": "true",
                        },
                    )
                    if detail.status_code != 200:
                        raise ValueError(f"Google Drive selected item could not be read ({detail.status_code})")
                    raw = detail.json() or {}
                    if raw.get("mimeType") == "application/vnd.google-apps.folder":
                        async for selected in self._walk_selected_folder(
                            client=client,
                            headers=headers,
                            folder_id=file_id,
                            folder_path=str(raw.get("name") or "Selected folder"),
                            depth=0,
                        ):
                            yield selected
                    else:
                        selected_file = await self._fetch_one_file(
                            client=client, headers=headers, raw=raw,
                        )
                        if selected_file is not None:
                            yield selected_file
                return

            page_token: str | None = None
            for _ in range(_DRIVE_MAX_PAGES):
                params: dict = {
                    "q": q_string,
                    "pageSize": _DRIVE_PAGE_SIZE,
                    "orderBy": "modifiedTime desc",
                    "fields": fields,
                }
                if page_token:
                    params["pageToken"] = page_token

                resp = await client.get(
                    f"{_DRIVE_API}/files",
                    headers=headers, params=params,
                )
                resp.raise_for_status()
                payload = resp.json() or {}
                for raw in payload.get("files") or []:
                    normalised = await self._fetch_one_file(
                        client=client, headers=headers, raw=raw,
                    )
                    if normalised is not None:
                        yield normalised
                page_token = payload.get("nextPageToken")
                if not page_token:
                    break
            else:
                raise ValueError("Google Drive import is incomplete: page limit reached")

    async def _walk_selected_folder(
        self,
        *,
        client: httpx.AsyncClient,
        headers: dict,
        folder_id: str,
        folder_path: str,
        depth: int,
    ) -> AsyncIterator[NormalisedFile]:
        if depth > _DRIVE_MAX_FOLDER_DEPTH:
            raise ValueError("Google Drive import is incomplete: folder depth limit reached")
        escaped_id = folder_id.replace("'", "\\'")
        page_token: str | None = None
        for _ in range(_DRIVE_MAX_PAGES):
            params: dict[str, Any] = {
                "q": f"'{escaped_id}' in parents and trashed=false",
                "pageSize": _DRIVE_PAGE_SIZE,
                "orderBy": "folder,name_natural",
                "fields": (
                    "nextPageToken,files(id,name,mimeType,size,modifiedTime,"
                    "owners(emailAddress),sharingUser(emailAddress),parents)"
                ),
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
            }
            if page_token:
                params["pageToken"] = page_token
            response = await client.get(
                f"{_DRIVE_API}/files", headers=headers, params=params,
            )
            if response.status_code != 200:
                raise ValueError(f"Google Drive folder could not be read ({response.status_code})")
            payload = response.json() or {}
            for raw in payload.get("files") or []:
                name = str(raw.get("name") or "Untitled")
                if raw.get("mimeType") == "application/vnd.google-apps.folder":
                    async for nested in self._walk_selected_folder(
                        client=client,
                        headers=headers,
                        folder_id=str(raw.get("id") or ""),
                        folder_path=f"{folder_path}/{name}".strip("/"),
                        depth=depth + 1,
                    ):
                        yield nested
                else:
                    selected = await self._fetch_one_file(
                        client=client,
                        headers=headers,
                        raw=raw,
                        folder_path=folder_path,
                    )
                    if selected is not None:
                        yield selected
            page_token = payload.get("nextPageToken")
            if not page_token:
                break
        else:
            raise ValueError("Google Drive folder import is incomplete: page limit reached")

    async def _fetch_one_file(
        self,
        *,
        client: httpx.AsyncClient,
        headers: dict,
        raw: dict[str, Any],
        folder_path: str | None = None,
    ) -> NormalisedFile | None:
        """Download one file. Folder metadata itself is not document content."""
        file_id = str(raw.get("id") or "")
        name = str(raw.get("name") or f"drive-file-{file_id[:8]}")
        mime = str(raw.get("mimeType") or "")
        if mime == "application/vnd.google-apps.folder":
            return None
        size_str = raw.get("size") or ""
        try:
            size = int(size_str)
        except (ValueError, TypeError):
            size = 0
        if size and size > _DRIVE_MAX_BYTES:
            raise ValueError("Google Drive file exceeds the import size limit")

        # Native Google Workspace types need export.
        if mime in _GOOGLE_EXPORT_MAP:
            export_mime, export_ext = _GOOGLE_EXPORT_MAP[mime]
            content = await download_source_bytes(
                client, f"{_DRIVE_API}/files/{file_id}/export",
                headers=headers,
                params={"mimeType": export_mime},
                max_bytes=_DRIVE_MAX_BYTES,
            )
            # Suffix the export extension so doc_type() picks the right
            # vault type (.txt for docs, .csv for sheets, etc.).
            if not name.lower().endswith("." + export_ext):
                name = f"{name}.{export_ext}"
            effective_mime = export_mime
        else:
            content = await download_source_bytes(
                client, f"{_DRIVE_API}/files/{file_id}",
                headers=headers,
                params={"alt": "media"},
                max_bytes=_DRIVE_MAX_BYTES,
            )
            effective_mime = mime

        owners = raw.get("owners") or []
        owner_email = (
            owners[0].get("emailAddress") if owners else None
        )
        sharing = raw.get("sharingUser") or {}
        shared_by = sharing.get("emailAddress")

        return NormalisedFile(
            file_id=file_id,
            name=name,
            mime_type=effective_mime,
            content_bytes=content,
            owner_email=owner_email,
            shared_by_email=shared_by,
            folder_path=folder_path,
            modified_at_iso=str(raw.get("modifiedTime") or ""),
            metadata={
                "drive_id": file_id,
                "parents": raw.get("parents") or [],
            },
        )

    # ------------------------------------------------------------------
    # Helpers.
    # ------------------------------------------------------------------

    def _auth_headers(self, credentials: Mapping[str, Any]) -> dict[str, str]:
        access_token = (
            credentials.get("access_token")
            or credentials.get("token")
            or ""
        )
        return {"Authorization": f"Bearer {access_token}"}


__all__ = ["GoogleDriveConnector"]
