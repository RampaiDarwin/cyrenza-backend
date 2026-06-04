"""
BambooHR connector — syncs employee directory and time-off reports
via the BambooHR API and stores them as CSV files in Vault.

Uses API key authentication (not OAuth).
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone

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

_BAMBOO_BASE = "https://api.bamboohr.com/api/gateway.php"

_DIRECTORY_FIELDS = [
    "id", "displayName", "firstName", "lastName", "preferredName",
    "jobTitle", "department", "division", "location", "workEmail",
    "workPhone", "hireDate", "status", "employeeNumber",
]

_REPORT_TYPES = {
    "employee_directory": "Employee Directory",
    "time_off": "Time Off Report",
}


class BambooHRConnector(BaseConnector):
    """Pull HR data from BambooHR."""

    @property
    def connector_type(self) -> str:
        return "bamboohr"

    @property
    def display_name(self) -> str:
        return "BambooHR"

    @property
    def auth_method(self) -> str:
        return "api_key"

    @property
    def industries(self) -> list[str]:
        return ["business"]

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
            subdomain = creds["subdomain"]
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.get(
                    f"{_BAMBOO_BASE}/{subdomain}/v1/meta/users",
                    headers={"Accept": "application/json"},
                    auth=(creds["api_key"], "x"),  # BambooHR uses api_key as username
                )
                if resp.status_code == 200:
                    return ConnectionStatus(
                        connected=True,
                        message=f"Connected to BambooHR ({subdomain})",
                        details={"subdomain": subdomain},
                    )
                return ConnectionStatus(
                    connected=False,
                    message=f"BambooHR API returned {resp.status_code}",
                )
        except ConnectorError:
            raise
        # rationale: connector sync best-effort; typed ConnectorError surfaced + retried on next tick
        except Exception as exc:
            logger.warning("bamboohr_connection_test_failed", error=str(exc))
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
                name=label,
                resource_type="report",
                description=f"BambooHR {label}",
            )
            for key, label in _REPORT_TYPES.items()
        ]

    # ------------------------------------------------------------------
    # Sync
    # ------------------------------------------------------------------

    async def sync(
        self, ctx: ConnectorContext, options: SyncOptions
    ) -> SyncResult:
        creds = self._get_creds(ctx)
        subdomain = creds["subdomain"]
        api_key = creds["api_key"]
        result = SyncResult()
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

        report_ids = options.resource_ids or list(_REPORT_TYPES.keys())

        async with httpx.AsyncClient(timeout=30) as client:
            for report_key in report_ids:
                try:
                    if report_key == "employee_directory":
                        csv_bytes = await self._sync_employee_directory(
                            client, subdomain, api_key
                        )
                        filename = f"bamboohr_employees_{today}.csv"
                    elif report_key == "time_off":
                        csv_bytes = await self._sync_time_off(
                            client, subdomain, api_key, options.since
                        )
                        filename = f"bamboohr_timeoff_{today}.csv"
                    else:
                        result.errors.append(f"Unknown report: {report_key}")
                        result.files_failed += 1
                        continue

                    file_id = await self._store_synced_file(
                        filename=filename,
                        content_bytes=csv_bytes,
                        document_type="hr_report",
                        ctx=ctx,
                    )
                    result.files_synced += 1
                    result.total_bytes += len(csv_bytes)
                    result.file_ids.append(file_id)

                except httpx.HTTPStatusError as exc:
                    msg = f"{report_key}: HTTP {exc.response.status_code}"
                    logger.warning("bamboohr_sync_failed", report=report_key, error=msg)
                    result.errors.append(msg)
                    result.files_failed += 1
                # rationale: connector sync best-effort; typed ConnectorError surfaced + retried on next tick
                except Exception as exc:
                    msg = f"{report_key}: {exc}"
                    logger.warning("bamboohr_sync_failed", report=report_key, error=msg)
                    result.errors.append(msg)
                    result.files_failed += 1

        result.source_metadata = {"subdomain": subdomain, "date": today}
        return result

    # ------------------------------------------------------------------
    # Report fetchers
    # ------------------------------------------------------------------

    async def _sync_employee_directory(
        self,
        client: httpx.AsyncClient,
        subdomain: str,
        api_key: str,
    ) -> bytes:
        """Fetch employee directory via custom report API."""
        body = {
            "title": "Cyrenza Employee Sync",
            "fields": _DIRECTORY_FIELDS,
        }
        resp = await client.post(
            f"{_BAMBOO_BASE}/{subdomain}/v1/reports/custom",
            auth=(api_key, "x"),
            headers={"Accept": "application/json", "Content-Type": "application/json"},
            json=body,
            params={"format": "JSON"},
        )
        resp.raise_for_status()
        data = resp.json()

        employees = data.get("employees", [])
        return self._dicts_to_csv(employees, _DIRECTORY_FIELDS)

    async def _sync_time_off(
        self,
        client: httpx.AsyncClient,
        subdomain: str,
        api_key: str,
        since: datetime | None,
    ) -> bytes:
        """Fetch time-off requests."""
        start = (
            since.strftime("%Y-%m-%d")
            if since
            else (datetime.now(timezone.utc) - timedelta(days=90)).strftime("%Y-%m-%d")
        )
        end = datetime.now(timezone.utc).strftime("%Y-%m-%d")

        resp = await client.get(
            f"{_BAMBOO_BASE}/{subdomain}/v1/time_off/requests/",
            auth=(api_key, "x"),
            headers={"Accept": "application/json"},
            params={"start": start, "end": end, "status": "approved,pending"},
        )
        resp.raise_for_status()
        requests_data = resp.json()

        time_off_fields = [
            "id", "employeeId", "name", "start", "end",
            "type", "amount", "status", "created",
        ]
        rows: list[dict] = []
        for req in requests_data:
            rows.append({
                "id": req.get("id", ""),
                "employeeId": req.get("employeeId", ""),
                "name": req.get("name", ""),
                "start": req.get("start", ""),
                "end": req.get("end", ""),
                "type": req.get("type", {}).get("name", ""),
                "amount": req.get("amount", {}).get("amount", ""),
                "status": req.get("status", {}).get("status", ""),
                "created": req.get("created", ""),
            })

        return self._dicts_to_csv(rows, time_off_fields)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _get_creds(self, ctx: ConnectorContext) -> dict:
        from cyrenza.connectors.sync_engine import get_stored_credentials

        encrypted = get_stored_credentials(ctx, self.connector_type)
        return decrypt_credentials(encrypted, ctx.encryption_key)

    @staticmethod
    def _dicts_to_csv(records: list[dict], fields: list[str]) -> bytes:
        """Convert a list of dicts to CSV bytes using the given field order."""
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(fields)
        for record in records:
            writer.writerow([record.get(f, "") for f in fields])
        return buf.getvalue().encode("utf-8")
