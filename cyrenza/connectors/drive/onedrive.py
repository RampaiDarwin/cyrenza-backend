"""Phase H.5 batch 2 (2026-05-16) — OneDrive / SharePoint connector.

Pulls files from the authenticated user's OneDrive (personal +
M365 business) via the Microsoft Graph API. Also reaches the
user's accessible SharePoint document libraries via the same
``/me/drive/`` surface (M365 OneDrive for Business stores SharePoint
sites as drives the user can list).

Scopes used: ``Files.Read.All`` (read access to user's OneDrive +
shared items), ``User.Read``, ``offline_access``. Same Microsoft
OAuth infrastructure the Outlook connector uses.

Pagination strategy: Graph's ``/me/drive/root/children`` walked
recursively for folder traversal, with per-file content stream via
``/items/{id}/content``.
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
from cyrenza.connectors.http import download_source_bytes, graph_continuation_url

logger = logging.getLogger(__name__)


_GRAPH_BASE = "https://graph.microsoft.com/v1.0"
_GRAPH_ME = f"{_GRAPH_BASE}/me"
_GRAPH_DRIVE = f"{_GRAPH_ME}/drive"
_GRAPH_PAGE_SIZE = 100
_GRAPH_MAX_PAGES = 60
_ONEDRIVE_MAX_BYTES = 50 * 1024 * 1024  # 50 MB per file cap
# Folder traversal depth cap — protects against pathological deeply
# nested directory trees that could otherwise stall a sync.
_MAX_FOLDER_DEPTH = 8


class OneDriveConnector(FileConnectorBase):
    """OneDrive / SharePoint OneDrive document files connector."""

    @property
    def connector_type(self) -> str:
        return "onedrive"

    @property
    def display_name(self) -> str:
        return "OneDrive / SharePoint Files"

    @property
    def auth_method(self) -> str:
        return "oauth2"

    @property
    def required_scopes(self) -> list[str]:
        return [
            "Files.Read.All",
            "User.Read",
            "offline_access",
        ]

    def get_oauth_config(self) -> dict | None:
        return {
            "authorize_url": (
                "https://login.microsoftonline.com/common/oauth2/v2.0/authorize"
            ),
            "token_url": (
                "https://login.microsoftonline.com/common/oauth2/v2.0/token"
            ),
            "client_id_setting": "microsoft_oauth_client_id",
            "client_secret_setting": "microsoft_oauth_client_secret",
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
                    _GRAPH_DRIVE,
                    headers=self._auth_headers(credentials),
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
                    _GRAPH_DRIVE, headers=self._auth_headers(creds),
                )
                if resp.status_code == 200:
                    payload = resp.json() or {}
                    return ConnectionStatus(
                        connected=True,
                        message="OneDrive reachable",
                        details={
                            "drive_id": payload.get("id", ""),
                            "drive_type": payload.get("driveType", ""),
                            "owner": (
                                (payload.get("owner") or {}).get(
                                    "user", {}
                                ).get("displayName", "")
                            ),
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
                name="All OneDrive Files",
                resource_type="onedrive_files",
                description=(
                    "Every accessible file in the user's OneDrive + "
                    "SharePoint document libraries they have access to"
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
                    _GRAPH_ME, headers=self._auth_headers(creds),
                )
                if resp.status_code == 200:
                    payload = resp.json() or {}
                    return (
                        payload.get("mail")
                        or payload.get("userPrincipalName")
                    )
        # rationale: connector best-effort; per-call failure logged + the sync engine retries on the next tick
        except Exception as e:
            logger.warning(
                "onedrive_userinfo_failed",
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

        async with httpx.AsyncClient(timeout=30, proxy=get_settings().outbound_http_proxy,
                event_hooks={"request": [connector_request_authorization(ctx, self.connector_type)]}) as client:
            if resource_ids:
                for resource_id in resource_ids:
                    item_id = resource_id.removeprefix("file:").removeprefix("folder:")
                    response = await client.get(
                        f"{_GRAPH_DRIVE}/items/{item_id}",
                        headers=headers,
                        params={
                            "$select": (
                                "id,name,size,file,folder,createdBy,lastModifiedBy,"
                                "lastModifiedDateTime,parentReference,"
                                "@microsoft.graph.downloadUrl"
                            ),
                        },
                    )
                    if response.status_code != 200:
                        raise ValueError(f"OneDrive selected item could not be read ({response.status_code})")
                    raw = response.json() or {}
                    if raw.get("folder"):
                        async for selected in self._walk(
                            client=client,
                            headers=headers,
                            item_url=f"{_GRAPH_DRIVE}/items/{item_id}",
                            folder_path=str(raw.get("name") or "Selected folder"),
                            depth=0,
                            since=since,
                        ):
                            yield selected
                    elif raw.get("file"):
                        parent_path = str(
                            (raw.get("parentReference") or {}).get("path") or ""
                        )
                        selected_file = await self._fetch_one_file(
                            client=client,
                            headers=headers,
                            raw=raw,
                            folder_path=parent_path.split("root:", 1)[-1].strip("/"),
                            since=since,
                        )
                        if selected_file is not None:
                            yield selected_file
                return

            # Recursively walk the drive root.
            async for nf in self._walk(
                client=client, headers=headers,
                item_url=f"{_GRAPH_DRIVE}/root",
                folder_path="",
                depth=0, since=since,
            ):
                yield nf

    async def _walk(
        self,
        *,
        client: httpx.AsyncClient,
        headers: dict,
        item_url: str,
        folder_path: str,
        depth: int,
        since: datetime | None,
    ) -> AsyncIterator[NormalisedFile]:
        """Recursively walk a folder, yielding NormalisedFile per file."""
        if depth > _MAX_FOLDER_DEPTH:
            raise ValueError("OneDrive import is incomplete: folder depth limit reached")

        # List the children of this folder.
        url = f"{item_url}/children"
        params: dict = {
            "$top": _GRAPH_PAGE_SIZE,
            "$select": (
                "id,name,size,file,folder,createdBy,lastModifiedBy,"
                "lastModifiedDateTime,@microsoft.graph.downloadUrl"
            ),
        }
        for _ in range(_GRAPH_MAX_PAGES):
            resp = await client.get(url, headers=headers, params=params)
            if resp.status_code != 200:
                raise ValueError(f"OneDrive folder could not be read ({resp.status_code})")
            payload = resp.json() or {}
            for raw in payload.get("value") or []:
                if raw.get("folder"):
                    # Recurse into subfolder.
                    sub_id = raw.get("id")
                    sub_name = raw.get("name") or ""
                    if not sub_id:
                        raise ValueError("OneDrive returned a folder without its identity")
                    sub_url = f"{_GRAPH_DRIVE}/items/{sub_id}"
                    async for nf in self._walk(
                        client=client, headers=headers,
                        item_url=sub_url,
                        folder_path=(folder_path + "/" + sub_name).strip("/"),
                        depth=depth + 1, since=since,
                    ):
                        yield nf
                elif raw.get("file"):
                    fetched_file = await self._fetch_one_file(
                        client=client, headers=headers,
                        raw=raw, folder_path=folder_path,
                        since=since,
                    )
                    if fetched_file is not None:
                        yield fetched_file
            next_link = payload.get("@odata.nextLink")
            if not next_link:
                break
            url = graph_continuation_url(next_link)
            params = {}
        else:
            raise ValueError("OneDrive import is incomplete: page limit reached")

    async def _fetch_one_file(
        self,
        *,
        client: httpx.AsyncClient,
        headers: dict,
        raw: dict[str, Any],
        folder_path: str,
        since: datetime | None,
    ) -> NormalisedFile | None:
        """Download bytes for one file; only the incremental cutoff is skipped."""
        file_id = str(raw.get("id") or "")
        name = str(raw.get("name") or f"onedrive-file-{file_id[:8]}")
        size = int(raw.get("size") or 0)
        if size > _ONEDRIVE_MAX_BYTES:
            raise ValueError("OneDrive file exceeds the import size limit")
        modified_iso = str(raw.get("lastModifiedDateTime") or "")
        if since and modified_iso:
            try:
                m_dt = datetime.fromisoformat(
                    modified_iso.replace("Z", "+00:00"),
                )
                if m_dt.replace(tzinfo=None) < since.replace(tzinfo=None):
                    return None
            # rationale: malformed timestamp shouldn't break the walk —
            # treat as eligible to ingest.
            except Exception:
                pass

        # Graph provides a pre-signed download URL via the OData
        # property; fall back to /content for items without it.
        download_url = raw.get("@microsoft.graph.downloadUrl")
        if download_url:
            content = await download_source_bytes(client, download_url, max_bytes=_ONEDRIVE_MAX_BYTES)
        else:
            content = await download_source_bytes(
                client, f"{_GRAPH_DRIVE}/items/{file_id}/content",
                headers=headers,
                max_bytes=_ONEDRIVE_MAX_BYTES,
            )

        mime = (raw.get("file") or {}).get("mimeType") or ""
        created_by = (
            (raw.get("createdBy") or {}).get("user", {})
        )
        modified_by = (
            (raw.get("lastModifiedBy") or {}).get("user", {})
        )
        owner_email = created_by.get("email") or created_by.get("id")
        shared_by_email = modified_by.get("email") or modified_by.get("id")

        return NormalisedFile(
            file_id=file_id,
            name=name,
            mime_type=mime,
            content_bytes=content,
            owner_email=owner_email,
            shared_by_email=shared_by_email,
            folder_path=folder_path or None,
            modified_at_iso=modified_iso,
            metadata={
                "onedrive_id": file_id,
                "size": size,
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


__all__ = ["OneDriveConnector"]
