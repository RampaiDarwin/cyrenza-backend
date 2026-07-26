"""CRE source-table discovery across real workbook layouts."""
from __future__ import annotations

import io
from unittest.mock import AsyncMock

import openpyxl
import pytest


@pytest.mark.asyncio
async def test_xlsx_candidates_include_tables_beyond_cover_sheet(monkeypatch) -> None:
    from cyrenza.cre.source_tables import read_cre_table_candidates
    from cyrenza.models import VaultFileRow

    workbook = openpyxl.Workbook()
    cover = workbook.active
    cover.title = "Cover"
    cover.append(["Cape Point Centre Acquisition"])
    cover.append(["Prepared for investment committee"])
    rent_roll = workbook.create_sheet("Rent Roll")
    rent_roll.append(["Premises", "Lessee", "GLA m2", "Passing Rental p.m."])
    rent_roll.append(["G01", "Harbour Foods", 1250, 225000])
    operating = workbook.create_sheet("T12")
    operating.append(["Line Item", "TTM Actual"])
    operating.append(["Base Rental Income", 4050000])
    payload = io.BytesIO()
    workbook.save(payload)

    monkeypatch.setattr(
        "cyrenza.vault.storage.read_file_bytes",
        AsyncMock(return_value=payload.getvalue()),
    )
    file_row = VaultFileRow(
        id="multi-sheet-source",
        tenant_id="test-tenant-456",
        workspace_id="test-ws-001",
        filename="cape-point-diligence.xlsx",
        document_type="xlsx",
        size_bytes=len(payload.getvalue()),
        storage_path="test/cape-point-diligence.xlsx",
        status="ready",
        owner_id="test-user-123",
    )

    candidates = await read_cre_table_candidates(file_row, max_rows=100)
    assert [candidate["sheet"] for candidate in candidates] == [
        "Cover", "Rent Roll", "T12",
    ]
    assert candidates[1]["headers"][:2] == ["Premises", "Lessee"]
    assert candidates[2]["rows"][0] == ["Base Rental Income", "4050000"]
