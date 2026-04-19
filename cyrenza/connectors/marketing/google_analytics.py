"""
Google Analytics 4 connector — syncs traffic, conversion, and top-page
reports from the GA4 Data API and stores them as CSV files in Vault.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone, timedelta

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

_GA4_DATA_API = "https://analyticsdata.googleapis.com/v1beta"
_GA4_ADMIN_API = "https://analyticsadmin.googleapis.com/v1beta"

# Pre-defined report configurations
_REPORT_CONFIGS = {
    "traffic_overview": {
        "name": "Traffic Overview",
        "dimensions": ["date", "sessionDefaultChannelGroup"],
        "metrics": ["sessions", "totalUsers", "newUsers", "bounceRate", "averageSessionDuration"],
    },
    "conversions": {
        "name": "Conversions",
        "dimensions": ["date", "eventName"],
        "metrics": ["eventCount", "totalUsers", "eventValue"],
    },
    "top_pages": {
        "name": "Top Pages",
        "dimensions": ["pagePath", "pageTitle"],
        "metrics": ["screenPageViews", "sessions", "totalUsers", "averageSessionDuration"],
    },
}


class GoogleAnalyticsConnector(BaseConnector):
    """Pull analytics reports from Google Analytics 4."""

    @property
    def connector_type(self) -> str:
        return "google_analytics"

    @property
    def display_name(self) -> str:
        return "Google Analytics 4"

    @property
    def auth_method(self) -> str:
        return "oauth2"

    @property
    def industries(self) -> list[str]:
        return ["marketing"]

    def get_oauth_config(self) -> dict:
        return {
            "authorize_url": "https://accounts.google.com/o/oauth2/v2/auth",
            "token_url": "https://oauth2.googleapis.com/token",
            "client_id_setting": "google_analytics_client_id",
            "client_secret_setting": "google_analytics_client_secret",
            "scopes": [
                "https://www.googleapis.com/auth/analytics.readonly",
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
                    f"{_GA4_ADMIN_API}/accountSummaries",
                    headers=self._auth_headers(creds),
                    params={"pageSize": 1},
                )
                if resp.status_code == 200:
                    summaries = resp.json().get("accountSummaries", [])
                    name = summaries[0].get("displayName", "") if summaries else ""
                    return ConnectionStatus(
                        connected=True,
                        message=f"Connected — account: {name}" if name else "Connected",
                        details={"account_count": len(summaries)},
                    )
                return ConnectionStatus(
                    connected=False,
                    message=f"GA4 Admin API returned {resp.status_code}",
                )
        except ConnectorError:
            raise
        # rationale: connector sync best-effort; typed ConnectorError surfaced + retried on next tick
        except Exception as exc:
            logger.warning("ga4_connection_test_failed", error=str(exc))
            return ConnectionStatus(connected=False, message=str(exc))

    # ------------------------------------------------------------------
    # Resources — list GA4 properties
    # ------------------------------------------------------------------

    async def list_resources(
        self, ctx: ConnectorContext
    ) -> list[ConnectorResource]:
        creds = self._get_creds(ctx)
        resources: list[ConnectorResource] = []

        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(
                f"{_GA4_ADMIN_API}/accountSummaries",
                headers=self._auth_headers(creds),
                params={"pageSize": 200},
            )
            resp.raise_for_status()

            for account in resp.json().get("accountSummaries", []):
                for prop in account.get("propertySummaries", []):
                    property_id = prop["property"].split("/")[-1]
                    resources.append(
                        ConnectorResource(
                            resource_id=property_id,
                            name=prop.get("displayName", property_id),
                            resource_type="property",
                            description=f"GA4 property in account {account.get('displayName', '')}",
                            metadata={
                                "property_resource": prop["property"],
                                "account": account.get("displayName", ""),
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
        property_id = creds.get("property_id", "")
        if not property_id:
            raise ConnectorError(
                "No GA4 property_id configured. Set it during connection setup.",
                connector_type=self.connector_type,
            )

        result = SyncResult()
        today = datetime.now(timezone.utc)
        start_date = (
            options.since.strftime("%Y-%m-%d")
            if options.since
            else (today - timedelta(days=30)).strftime("%Y-%m-%d")
        )
        end_date = today.strftime("%Y-%m-%d")

        report_keys = options.resource_ids or list(_REPORT_CONFIGS.keys())

        async with httpx.AsyncClient(timeout=30) as client:
            for key in report_keys:
                config = _REPORT_CONFIGS.get(key)
                if not config:
                    result.errors.append(f"Unknown report: {key}")
                    result.files_failed += 1
                    continue

                try:
                    body = {
                        "dateRanges": [{"startDate": start_date, "endDate": end_date}],
                        "dimensions": [{"name": d} for d in config["dimensions"]],
                        "metrics": [{"name": m} for m in config["metrics"]],
                        "limit": 10000,
                    }

                    resp = await client.post(
                        f"{_GA4_DATA_API}/properties/{property_id}:runReport",
                        headers=self._auth_headers(creds),
                        json=body,
                    )
                    resp.raise_for_status()
                    report_data = resp.json()

                    csv_bytes = self._report_to_csv(report_data, config)
                    filename = f"ga4_{key}_{end_date}.csv"

                    file_id = await self._store_synced_file(
                        filename=filename,
                        content_bytes=csv_bytes,
                        document_type="analytics_report",
                        ctx=ctx,
                    )
                    result.files_synced += 1
                    result.total_bytes += len(csv_bytes)
                    result.file_ids.append(file_id)

                except httpx.HTTPStatusError as exc:
                    msg = f"{config['name']}: HTTP {exc.response.status_code}"
                    logger.warning("ga4_report_failed", report=key, error=msg)
                    result.errors.append(msg)
                    result.files_failed += 1
                # rationale: connector sync best-effort; typed ConnectorError surfaced + retried on next tick
                except Exception as exc:
                    msg = f"{config['name']}: {exc}"
                    logger.warning("ga4_report_failed", report=key, error=msg)
                    result.errors.append(msg)
                    result.files_failed += 1

        result.source_metadata = {
            "property_id": property_id,
            "date_range": f"{start_date} to {end_date}",
        }
        return result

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

    @staticmethod
    def _report_to_csv(report_json: dict, config: dict) -> bytes:
        """Convert GA4 runReport response to CSV bytes."""
        buf = io.StringIO()
        writer = csv.writer(buf)

        headers = config["dimensions"] + config["metrics"]
        writer.writerow(headers)

        for row in report_json.get("rows", []):
            dim_values = [d.get("value", "") for d in row.get("dimensionValues", [])]
            metric_values = [m.get("value", "") for m in row.get("metricValues", [])]
            writer.writerow(dim_values + metric_values)

        return buf.getvalue().encode("utf-8")
