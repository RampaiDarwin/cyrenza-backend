"""
QuickBooks Online connector — syncs financial reports (trial balance,
P&L, balance sheet) from Intuit's QBO API and stores them as XLSX
files in the Vault.
"""

from __future__ import annotations

import io
from datetime import datetime, timezone

import httpx
import openpyxl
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

_QBO_BASE = "https://quickbooks.api.intuit.com"

_REPORT_TYPES = {
    "TrialBalance": "Trial Balance",
    "ProfitAndLoss": "Profit and Loss",
    "BalanceSheet": "Balance Sheet",
}


class QuickBooksConnector(BaseConnector):
    """Pull financial reports from QuickBooks Online."""

    @property
    def connector_type(self) -> str:
        return "quickbooks"

    @property
    def display_name(self) -> str:
        return "QuickBooks Online"

    @property
    def auth_method(self) -> str:
        return "oauth2"

    @property
    def industries(self) -> list[str]:
        return ["finance"]

    def get_oauth_config(self) -> dict:
        return {
            "authorize_url": "https://appcenter.intuit.com/connect/oauth2",
            "token_url": "https://oauth.platform.intuit.com/oauth2/v1/tokens/bearer",
            "client_id_setting": "quickbooks_client_id",
            "client_secret_setting": "quickbooks_client_secret",
            "scopes": ["com.intuit.quickbooks.accounting"],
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
            company_id = creds["company_id"]
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.get(
                    f"{_QBO_BASE}/v3/company/{company_id}/companyinfo/{company_id}",
                    headers=self._auth_headers(creds),
                )
                if resp.status_code == 200:
                    data = resp.json()
                    name = data.get("CompanyInfo", {}).get("CompanyName", "")
                    return ConnectionStatus(
                        connected=True,
                        message=f"Connected to {name}",
                        details={"company_id": company_id, "company_name": name},
                    )
                return ConnectionStatus(
                    connected=False,
                    message=f"QBO API returned {resp.status_code}",
                )
        except ConnectorError:
            raise
        # rationale: connector sync best-effort; typed ConnectorError surfaced + retried on next tick
        except Exception as exc:
            logger.warning("quickbooks_connection_test_failed", error=str(exc))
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
                description=f"QBO {label} report",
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
        company_id = creds["company_id"]
        result = SyncResult()

        report_ids = options.resource_ids or list(_REPORT_TYPES.keys())
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

        async with httpx.AsyncClient(timeout=30) as client:
            for report_key in report_ids:
                label = _REPORT_TYPES.get(report_key)
                if not label:
                    result.errors.append(f"Unknown report type: {report_key}")
                    result.files_failed += 1
                    continue

                try:
                    params: dict = {"minorversion": "73"}
                    if options.since:
                        params["start_date"] = options.since.strftime("%Y-%m-%d")
                        params["end_date"] = today

                    resp = await client.get(
                        f"{_QBO_BASE}/v3/company/{company_id}/reports/{report_key}",
                        headers=self._auth_headers(creds),
                        params=params,
                    )
                    resp.raise_for_status()
                    report_data = resp.json()

                    xlsx_bytes = self._report_to_xlsx(report_data, label)
                    filename = f"qbo_{report_key.lower()}_{today}.xlsx"

                    file_id = await self._store_synced_file(
                        filename=filename,
                        content_bytes=xlsx_bytes,
                        document_type="financial_report",
                        ctx=ctx,
                    )
                    result.files_synced += 1
                    result.total_bytes += len(xlsx_bytes)
                    result.file_ids.append(file_id)

                except httpx.HTTPStatusError as exc:
                    msg = f"{label}: HTTP {exc.response.status_code}"
                    logger.warning("quickbooks_report_failed", report=report_key, error=msg)
                    result.errors.append(msg)
                    result.files_failed += 1
                # rationale: connector sync best-effort; typed ConnectorError surfaced + retried on next tick
                except Exception as exc:
                    msg = f"{label}: {exc}"
                    logger.warning("quickbooks_report_failed", report=report_key, error=msg)
                    result.errors.append(msg)
                    result.files_failed += 1

        result.source_metadata = {"company_id": company_id, "date": today}
        return result

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _get_creds(self, ctx: ConnectorContext) -> dict:
        """Decrypt stored OAuth credentials."""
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
    def _report_to_xlsx(report_json: dict, title: str) -> bytes:
        """Convert QBO report JSON into an XLSX workbook."""
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = title[:31]  # Excel limit

        # Header from report metadata
        header = report_json.get("Header", {})
        ws.append([header.get("ReportName", title)])
        ws.append([f"Period: {header.get('StartPeriod', '')} to {header.get('EndPeriod', '')}"])
        ws.append([])  # blank row

        # Column headers
        columns = report_json.get("Columns", {}).get("Column", [])
        col_names = [c.get("ColTitle", "") for c in columns]
        ws.append(col_names)

        # Data rows
        rows = report_json.get("Rows", {}).get("Row", [])
        QuickBooksConnector._write_rows(ws, rows)

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    @staticmethod
    def _write_rows(ws, rows: list, depth: int = 0) -> None:
        """Recursively write QBO report rows (handles sections + sub-rows)."""
        for row in rows:
            if "ColData" in row:
                cells = [c.get("value", "") for c in row["ColData"]]
                if depth:
                    cells[0] = ("  " * depth) + cells[0]
                ws.append(cells)

            # Sections contain nested Header / Rows / Summary
            if "Header" in row and "ColData" in row["Header"]:
                cells = [c.get("value", "") for c in row["Header"]["ColData"]]
                if depth:
                    cells[0] = ("  " * depth) + cells[0]
                ws.append(cells)

            if "Rows" in row:
                nested = row["Rows"].get("Row", [])
                QuickBooksConnector._write_rows(ws, nested, depth + 1)

            if "Summary" in row and "ColData" in row["Summary"]:
                cells = [c.get("value", "") for c in row["Summary"]["ColData"]]
                if depth:
                    cells[0] = ("  " * depth) + cells[0]
                ws.append(cells)
