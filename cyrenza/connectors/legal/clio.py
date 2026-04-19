"""
Clio connector — syncs matters and their documents from Clio Manage
via the Clio API v4. Documents are stored in original format in Vault.
"""

from __future__ import annotations

from datetime import datetime, timezone

import httpx
import structlog

from cyrenza.connectors.base import (
    BaseConnector,
    ConnectionStatus,
    ConnectorContext,
    ConnectorResource,
    SyncOptions,
    SyncResult,
)
from cyrenza.connectors.crypto import decrypt_credentials
from cyrenza.exceptions import ConnectorError

logger = structlog.get_logger(__name__)

_CLIO_API = "https://app.clio.com/api/v4"
_PAGE_LIMIT = 200


class ClioConnector(BaseConnector):
    """Pull matters and documents from Clio Manage."""

    @property
    def connector_type(self) -> str:
        return "clio"

    @property
    def display_name(self) -> str:
        return "Clio Manage"

    @property
    def auth_method(self) -> str:
        return "oauth2"

    @property
    def industries(self) -> list[str]:
        return ["legal"]

    def get_oauth_config(self) -> dict:
        return {
            "authorize_url": "https://app.clio.com/oauth/authorize",
            "token_url": "https://app.clio.com/oauth/token",
            "client_id_setting": "clio_client_id",
            "client_secret_setting": "clio_client_secret",
            "scopes": ["read"],
        }

    # ------------------------------------------------------------------
    # Auth & health
    # ------------------------------------------------------------------

    async def authenticate(
        self, credentials: dict, ctx: ConnectorContext
    ) -> bool:
        status = await self.test_connection(ctx)
        return status.connected

    async def test_connection(self, ctx: ConnectorContext) -> ConnectionStatus:
        try:
            creds = self._get_creds(ctx)
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.get(
                    f"{_CLIO_API}/users/who_am_i.json",
                    headers=self._auth_headers(creds),
                    params={"fields": "id,name,email"},
                )
                if resp.status_code == 200:
                    user = resp.json().get("data", {})
                    return ConnectionStatus(
                        connected=True,
                        message=f"Connected as {user.get('name', 'unknown')}",
                        details={"user_id": user.get("id"), "email": user.get("email")},
                    )
                return ConnectionStatus(
                    connected=False,
                    message=f"Clio API returned {resp.status_code}",
                )
        except ConnectorError:
            raise
        # rationale: connector sync best-effort; typed ConnectorError surfaced + retried on next tick
        except Exception as exc:
            logger.warning("clio_connection_test_failed", error=str(exc))
            return ConnectionStatus(connected=False, message=str(exc))

    # ------------------------------------------------------------------
    # Resources
    # ------------------------------------------------------------------

    async def list_resources(
        self, ctx: ConnectorContext
    ) -> list[ConnectorResource]:
        creds = self._get_creds(ctx)
        resources: list[ConnectorResource] = []

        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(
                f"{_CLIO_API}/matters.json",
                headers=self._auth_headers(creds),
                params={
                    "fields": "id,display_number,description,status",
                    "limit": _PAGE_LIMIT,
                    "order": "id(desc)",
                },
            )
            resp.raise_for_status()
            matters = resp.json().get("data", [])

            for matter in matters:
                matter_id = str(matter["id"])
                # Fetch document count for this matter
                doc_resp = await client.get(
                    f"{_CLIO_API}/documents.json",
                    headers=self._auth_headers(creds),
                    params={"matter_id": matter_id, "limit": 1, "fields": "id"},
                )
                doc_count = doc_resp.json().get("meta", {}).get("records", 0)

                resources.append(
                    ConnectorResource(
                        resource_id=matter_id,
                        name=matter.get("display_number", matter_id),
                        resource_type="matter",
                        description=matter.get("description", ""),
                        metadata={
                            "status": matter.get("status"),
                            "document_count": doc_count,
                        },
                    )
                )

        return resources

    # ------------------------------------------------------------------
    # Sync
    # ------------------------------------------------------------------

    async def sync(
        self, ctx: ConnectorContext, options: SyncOptions
    ) -> SyncResult:
        creds = self._get_creds(ctx)
        result = SyncResult()

        async with httpx.AsyncClient(timeout=30) as client:
            # Determine which matters to sync
            matter_ids = options.resource_ids
            if not matter_ids:
                matter_ids = await self._list_matter_ids(client, creds, options.since)

            for matter_id in matter_ids:
                try:
                    await self._sync_matter_documents(
                        client, creds, matter_id, ctx, result, options.since
                    )
                # rationale: connector sync best-effort; typed ConnectorError surfaced + retried on next tick
                except Exception as exc:
                    msg = f"Matter {matter_id}: {exc}"
                    logger.warning("clio_matter_sync_failed", matter_id=matter_id, error=msg)
                    result.errors.append(msg)

        return result

    async def _list_matter_ids(
        self,
        client: httpx.AsyncClient,
        creds: dict,
        since: datetime | None,
    ) -> list[str]:
        """Fetch matter IDs, optionally filtered by updated_since."""
        params: dict = {
            "fields": "id",
            "limit": _PAGE_LIMIT,
            "status": "open",
            "order": "id(desc)",
        }
        if since:
            params["updated_since"] = since.isoformat()

        resp = await client.get(
            f"{_CLIO_API}/matters.json",
            headers=self._auth_headers(creds),
            params=params,
        )
        resp.raise_for_status()
        return [str(m["id"]) for m in resp.json().get("data", [])]

    async def _sync_matter_documents(
        self,
        client: httpx.AsyncClient,
        creds: dict,
        matter_id: str,
        ctx: ConnectorContext,
        result: SyncResult,
        since: datetime | None,
    ) -> None:
        """Download all documents for a single matter."""
        params: dict = {
            "matter_id": matter_id,
            "fields": "id,name,latest_document_version{id}",
            "limit": _PAGE_LIMIT,
            "order": "id(desc)",
        }
        if since:
            params["updated_since"] = since.isoformat()

        resp = await client.get(
            f"{_CLIO_API}/documents.json",
            headers=self._auth_headers(creds),
            params=params,
        )
        resp.raise_for_status()
        documents = resp.json().get("data", [])

        for doc in documents:
            doc_id = doc["id"]
            doc_name = doc.get("name", f"document_{doc_id}")
            version = doc.get("latest_document_version", {})
            version_id = version.get("id") if version else None

            if not version_id:
                logger.debug("clio_doc_no_version", doc_id=doc_id)
                continue

            try:
                dl_resp = await client.get(
                    f"{_CLIO_API}/documents/{doc_id}/download.json",
                    headers=self._auth_headers(creds),
                    follow_redirects=True,
                )
                dl_resp.raise_for_status()
                content = dl_resp.content

                file_id = await self._store_synced_file(
                    filename=doc_name,
                    content_bytes=content,
                    document_type="legal_document",
                    ctx=ctx,
                    folder=f"_connectors/clio/matter_{matter_id}",
                )
                result.files_synced += 1
                result.total_bytes += len(content)
                result.file_ids.append(file_id)

            except httpx.HTTPStatusError as exc:
                msg = f"Doc {doc_id} ({doc_name}): HTTP {exc.response.status_code}"
                logger.warning("clio_doc_download_failed", doc_id=doc_id, error=msg)
                result.errors.append(msg)
                result.files_failed += 1
            # rationale: connector sync best-effort; typed ConnectorError surfaced + retried on next tick
            except Exception as exc:
                msg = f"Doc {doc_id} ({doc_name}): {exc}"
                logger.warning("clio_doc_download_failed", doc_id=doc_id, error=msg)
                result.errors.append(msg)
                result.files_failed += 1

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _get_creds(self, ctx: ConnectorContext) -> dict:
        from cyrenza.connectors.sync_engine import get_stored_credentials

        encrypted = get_stored_credentials(ctx, self.connector_type)
        return decrypt_credentials(encrypted, ctx.encryption_key)

    @staticmethod
    def _auth_headers(creds: dict) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {creds['access_token']}",
            "Accept": "application/json",
        }
