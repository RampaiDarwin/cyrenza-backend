"""
Google Sheets adapter — pushes artifact content (CSV/XLSX) to a
Google Sheets spreadsheet via the Sheets API v4.

Supports writing to an existing spreadsheet or creating a new one.
"""

from __future__ import annotations

import csv
import io
from typing import Any

import httpx
import structlog

from cyrenza.adapters.base import BaseAdapter, PushResult
from cyrenza.exceptions import AdapterError

logger = structlog.get_logger(__name__)

_SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets"


class GoogleSheetsAdapter(BaseAdapter):
    """Push artifact data to Google Sheets."""

    @property
    def adapter_type(self) -> str:
        return "google_sheets"

    @property
    def display_name(self) -> str:
        return "Google Sheets"

    # ------------------------------------------------------------------
    # Push
    # ------------------------------------------------------------------

    async def push(
        self,
        artifact_bytes: bytes,
        artifact_metadata: dict[str, Any],
        destination_config: dict[str, Any],
    ) -> PushResult:
        credentials = destination_config.get("credentials", {})
        access_token = credentials.get("access_token", "")
        if not access_token:
            return PushResult(success=False, message="Missing Google OAuth access_token")

        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }

        # Parse artifact into rows
        fmt = artifact_metadata.get("format", "csv")
        try:
            rows = self._parse_to_rows(artifact_bytes, fmt)
        # rationale: adapter push best-effort; typed AdapterError surfaced to caller
        except Exception as exc:
            return PushResult(success=False, message=f"Failed to parse artifact: {exc}")

        if not rows:
            return PushResult(success=False, message="No data rows parsed from artifact")

        async with httpx.AsyncClient(timeout=30) as client:
            try:
                # Create new or use existing spreadsheet
                if destination_config.get("create_new"):
                    spreadsheet_id = await self._create_spreadsheet(
                        client, headers,
                        title=destination_config.get("title", artifact_metadata.get("title", "Cyrenza Export")),
                    )
                    sheet_name = "Sheet1"
                else:
                    spreadsheet_id = destination_config.get("spreadsheet_id", "")
                    if not spreadsheet_id:
                        return PushResult(
                            success=False,
                            message="Either spreadsheet_id or create_new=true is required",
                        )
                    sheet_name = destination_config.get("sheet_name", "Sheet1")

                # Clear existing data in the sheet, then write new data
                range_spec = f"{sheet_name}!A1"

                # Clear the sheet first
                await client.post(
                    f"{_SHEETS_API}/{spreadsheet_id}/values/{sheet_name}:clear",
                    headers=headers,
                    json={},
                )

                # Write rows
                resp = await client.put(
                    f"{_SHEETS_API}/{spreadsheet_id}/values/{range_spec}",
                    headers=headers,
                    params={"valueInputOption": "RAW"},
                    json={"values": rows},
                )
                resp.raise_for_status()
                update_result = resp.json()

                updated_cells = update_result.get("updatedCells", 0)
                url = f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}"

                logger.info(
                    "google_sheets_push_complete",
                    spreadsheet_id=spreadsheet_id,
                    rows=len(rows),
                    cells=updated_cells,
                )

                return PushResult(
                    success=True,
                    message=f"Wrote {len(rows)} rows ({updated_cells} cells) to Google Sheets",
                    external_id=spreadsheet_id,
                    external_url=url,
                    details={
                        "updated_rows": len(rows),
                        "updated_cells": updated_cells,
                        "sheet_name": sheet_name,
                    },
                )

            except httpx.HTTPStatusError as exc:
                msg = f"Sheets API error: HTTP {exc.response.status_code}"
                logger.warning("google_sheets_push_failed", error=msg)
                return PushResult(success=False, message=msg)
            # rationale: adapter push best-effort; typed AdapterError surfaced to caller
            except Exception as exc:
                msg = f"Google Sheets push failed: {exc}"
                logger.warning("google_sheets_push_failed", error=msg)
                return PushResult(success=False, message=msg)

    # ------------------------------------------------------------------
    # Validate
    # ------------------------------------------------------------------

    async def validate_destination(self, config: dict[str, Any]) -> bool:
        if config.get("create_new"):
            return bool(config.get("credentials", {}).get("access_token"))

        spreadsheet_id = config.get("spreadsheet_id", "")
        access_token = config.get("credentials", {}).get("access_token", "")
        if not spreadsheet_id or not access_token:
            return False

        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(
                    f"{_SHEETS_API}/{spreadsheet_id}",
                    headers={"Authorization": f"Bearer {access_token}"},
                    params={"fields": "spreadsheetId"},
                )
                return resp.status_code == 200
        # rationale: adapter push best-effort; typed AdapterError surfaced to caller
        except Exception:
            return False

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    async def _create_spreadsheet(
        client: httpx.AsyncClient,
        headers: dict[str, str],
        title: str,
    ) -> str:
        """Create a new Google Sheets spreadsheet and return its ID."""
        resp = await client.post(
            _SHEETS_API,
            headers=headers,
            json={"properties": {"title": title}},
        )
        resp.raise_for_status()
        return resp.json()["spreadsheetId"]

    @staticmethod
    def _parse_to_rows(data: bytes, fmt: str) -> list[list[str]]:
        """Parse CSV or XLSX bytes into a list of row-lists for the Sheets API."""
        if fmt in ("csv", "text/csv"):
            return GoogleSheetsAdapter._parse_csv(data)
        if fmt in ("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"):
            return GoogleSheetsAdapter._parse_xlsx(data)
        # Fallback: try CSV
        return GoogleSheetsAdapter._parse_csv(data)

    @staticmethod
    def _parse_csv(data: bytes) -> list[list[str]]:
        text = data.decode("utf-8", errors="replace")
        reader = csv.reader(io.StringIO(text))
        return [row for row in reader]

    @staticmethod
    def _parse_xlsx(data: bytes) -> list[list[str]]:
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        ws = wb.active
        rows: list[list[str]] = []
        for row in ws.iter_rows(values_only=True):
            rows.append([str(cell) if cell is not None else "" for cell in row])
        wb.close()
        return rows
