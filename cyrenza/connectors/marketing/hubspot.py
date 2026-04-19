"""
HubSpot CRM connector — syncs contacts, deals, and companies from the
HubSpot CRM API v3 and stores them as CSV files in Vault.
"""

from __future__ import annotations

import csv
import io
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

_HUBSPOT_API = "https://api.hubapi.com"

_CRM_OBJECTS = {
    "contacts": {
        "name": "Contacts",
        "properties": [
            "firstname", "lastname", "email", "phone", "company",
            "jobtitle", "lifecyclestage", "createdate", "lastmodifieddate",
        ],
    },
    "deals": {
        "name": "Deals",
        "properties": [
            "dealname", "dealstage", "amount", "closedate", "pipeline",
            "hubspot_owner_id", "createdate", "hs_lastmodifieddate",
        ],
    },
    "companies": {
        "name": "Companies",
        "properties": [
            "name", "domain", "industry", "city", "state", "country",
            "numberofemployees", "annualrevenue", "createdate",
        ],
    },
}


class HubSpotConnector(BaseConnector):
    """Pull CRM data from HubSpot."""

    @property
    def connector_type(self) -> str:
        return "hubspot"

    @property
    def display_name(self) -> str:
        return "HubSpot CRM"

    @property
    def auth_method(self) -> str:
        return "oauth2"

    @property
    def industries(self) -> list[str]:
        return ["marketing"]

    def get_oauth_config(self) -> dict:
        return {
            "authorize_url": "https://app.hubspot.com/oauth/authorize",
            "token_url": "https://api.hubapi.com/oauth/v1/token",
            "client_id_setting": "hubspot_client_id",
            "client_secret_setting": "hubspot_client_secret",
            "scopes": [
                "crm.objects.contacts.read",
                "crm.objects.deals.read",
                "crm.objects.companies.read",
            ],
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
                    f"{_HUBSPOT_API}/crm/v3/objects/contacts",
                    headers=self._auth_headers(creds),
                    params={"limit": 1},
                )
                if resp.status_code == 200:
                    total = resp.json().get("total", 0)
                    return ConnectionStatus(
                        connected=True,
                        message=f"Connected — {total} contacts in CRM",
                        details={"total_contacts": total},
                    )
                return ConnectionStatus(
                    connected=False,
                    message=f"HubSpot API returned {resp.status_code}",
                )
        except ConnectorError:
            raise
        # rationale: connector sync best-effort; typed ConnectorError surfaced + retried on next tick
        except Exception as exc:
            logger.warning("hubspot_connection_test_failed", error=str(exc))
            return ConnectionStatus(connected=False, message=str(exc))

    # ------------------------------------------------------------------
    # Resources
    # ------------------------------------------------------------------

    async def list_resources(
        self, ctx: ConnectorContext
    ) -> list[ConnectorResource]:
        return [
            ConnectorResource(
                resource_id=key,
                name=config["name"],
                resource_type="crm_object",
                description=f"HubSpot {config['name']} — syncs all records to CSV",
            )
            for key, config in _CRM_OBJECTS.items()
        ]

    # ------------------------------------------------------------------
    # Sync
    # ------------------------------------------------------------------

    async def sync(
        self, ctx: ConnectorContext, options: SyncOptions
    ) -> SyncResult:
        creds = self._get_creds(ctx)
        result = SyncResult()
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

        object_types = options.resource_ids or list(_CRM_OBJECTS.keys())

        async with httpx.AsyncClient(timeout=30) as client:
            for obj_type in object_types:
                config = _CRM_OBJECTS.get(obj_type)
                if not config:
                    result.errors.append(f"Unknown CRM object: {obj_type}")
                    result.files_failed += 1
                    continue

                try:
                    records = await self._fetch_all_records(
                        client, creds, obj_type, config["properties"], options.since
                    )

                    csv_bytes = self._records_to_csv(
                        records, config["properties"]
                    )
                    filename = f"hubspot_{obj_type}_{today}.csv"

                    file_id = await self._store_synced_file(
                        filename=filename,
                        content_bytes=csv_bytes,
                        document_type="crm_export",
                        ctx=ctx,
                    )
                    result.files_synced += 1
                    result.total_bytes += len(csv_bytes)
                    result.file_ids.append(file_id)

                    logger.info(
                        "hubspot_object_synced",
                        object_type=obj_type,
                        record_count=len(records),
                    )

                except httpx.HTTPStatusError as exc:
                    msg = f"{config['name']}: HTTP {exc.response.status_code}"
                    logger.warning("hubspot_sync_failed", object_type=obj_type, error=msg)
                    result.errors.append(msg)
                    result.files_failed += 1
                # rationale: connector sync best-effort; typed ConnectorError surfaced + retried on next tick
                except Exception as exc:
                    msg = f"{config['name']}: {exc}"
                    logger.warning("hubspot_sync_failed", object_type=obj_type, error=msg)
                    result.errors.append(msg)
                    result.files_failed += 1

        result.source_metadata = {"date": today, "objects": object_types}
        return result

    # ------------------------------------------------------------------
    # Pagination helper
    # ------------------------------------------------------------------

    async def _fetch_all_records(
        self,
        client: httpx.AsyncClient,
        creds: dict,
        object_type: str,
        properties: list[str],
        since: datetime | None,
    ) -> list[dict]:
        """Paginate through HubSpot CRM objects, returning all records."""
        all_records: list[dict] = []
        after: str | None = None
        max_pages = 50  # safety limit: 50 * 100 = 5000 records

        for _ in range(max_pages):
            params: dict = {
                "limit": 100,
                "properties": ",".join(properties),
            }
            if after:
                params["after"] = after

            # Use search endpoint for date filtering, list endpoint otherwise
            if since:
                body = {
                    "filterGroups": [{
                        "filters": [{
                            "propertyName": "lastmodifieddate",
                            "operator": "GTE",
                            "value": str(int(since.timestamp() * 1000)),
                        }]
                    }],
                    "properties": properties,
                    "limit": 100,
                }
                if after:
                    body["after"] = after

                resp = await client.post(
                    f"{_HUBSPOT_API}/crm/v3/objects/{object_type}/search",
                    headers=self._auth_headers(creds),
                    json=body,
                )
            else:
                resp = await client.get(
                    f"{_HUBSPOT_API}/crm/v3/objects/{object_type}",
                    headers=self._auth_headers(creds),
                    params=params,
                )

            resp.raise_for_status()
            data = resp.json()

            for record in data.get("results", []):
                all_records.append(record.get("properties", {}))

            paging = data.get("paging", {}).get("next", {})
            after = paging.get("after")
            if not after:
                break

        return all_records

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
            "Content-Type": "application/json",
        }

    @staticmethod
    def _records_to_csv(records: list[dict], properties: list[str]) -> bytes:
        """Convert a list of HubSpot property dicts to CSV bytes."""
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(properties)

        for record in records:
            writer.writerow([record.get(p, "") for p in properties])

        return buf.getvalue().encode("utf-8")
