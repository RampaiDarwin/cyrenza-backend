"""Deterministic T-12 ingestion and initial rent-roll tie-out tests."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select


async def _seed_statement_package(test_client) -> tuple[str, str]:
    from cyrenza.models import (
        DealDocumentRow,
        DealRow,
        PropertyRow,
        RentRollEntryRow,
        VaultFileRow,
    )

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        property_row = PropertyRow(
            id="property-auto-t12",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Harbour Exchange",
            asset_class="office",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        deal = DealRow(
            id="deal-auto-t12",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=property_row.id,
            name="Harbour Exchange Acquisition",
            deal_type="acquisition",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        rent_file = VaultFileRow(
            id="file-auto-t12-rent",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="rent-roll.xlsx",
            document_type="xlsx",
            size_bytes=1024,
            storage_path="test/rent-roll.xlsx",
            status="ready",
            security_status="clean",
            owner_id="test-user-123",
        )
        rent_document = DealDocumentRow(
            id="document-auto-t12-rent",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            vault_file_id=rent_file.id,
            document_kind="rent_roll",
            linked_by_user_id="test-user-123",
        )
        statement_file = VaultFileRow(
            id="file-auto-t12",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="t12.xlsx",
            document_type="xlsx",
            size_bytes=2048,
            storage_path="test/t12.xlsx",
            status="ready",
            security_status="clean",
            owner_id="test-user-123",
        )
        statement_document = DealDocumentRow(
            id="document-auto-t12",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            vault_file_id=statement_file.id,
            document_kind="operating_statement",
            as_of_date=date(2026, 6, 30),
            linked_by_user_id="test-user-123",
        )
        rent_entry = RentRollEntryRow(
            tenant_id="test-tenant-456",
            deal_id=deal.id,
            deal_document_id=rent_document.id,
            record_key="suite-100",
            suite="100",
            tenant_name="Anchor Tenant",
            occupancy_status="occupied",
            base_rent_annual=Decimal("1500000"),
        )
        session.add_all([
            property_row, deal, rent_file, rent_document,
            statement_file, statement_document, rent_entry,
        ])
        await session.commit()
    return deal.id, statement_document.id


@pytest.mark.asyncio
async def test_t12_ingestion_classifies_lines_and_ties_to_rent_roll(
    test_client, monkeypatch,
) -> None:
    from cyrenza.cre.operating_statement_ingestion import (
        ingest_operating_statement_document,
    )
    from cyrenza.models import DealDocumentRow, DealVarianceRow, OperatingStatementLineRow

    deal_id, document_id = await _seed_statement_package(test_client)
    monkeypatch.setattr(
        "cyrenza.tools.vault.tabular.read_tabular",
        AsyncMock(return_value={
            "headers": ["Harbour Exchange T-12", "", "", ""],
            "rows": [
                ["Account Name", "Jan 2026", "Feb 2026", "Total"],
                ["Income", "", "", ""],
                ["Base Rental Income", "630000", "630000", "1260000"],
                ["Operating Expenses", "", "", ""],
                ["Municipal Rates", "-250000", "-250000", "-500000"],
                ["Insurance", "-45000", "-45000", "-100000"],
                ["Net Operating Income", "335000", "335000", "670000"],
            ],
            "sheet": "T12",
        }),
    )
    factory = test_client._transport.app.state.session_factory_test
    result = await ingest_operating_statement_document(
        document_id, session_factory=factory,
    )
    assert result.status == "extracted"
    assert result.row_count == 4
    assert result.variance_count == 2

    async with factory() as session:
        lines = list((await session.scalars(
            select(OperatingStatementLineRow)
            .where(OperatingStatementLineRow.deal_id == deal_id)
            .order_by(OperatingStatementLineRow.record_key)
        )).all())
        categories = {line.normalized_category: line for line in lines}
        assert str(categories["rental_income"].normalized_amount) == "1260000.000000"
        assert str(categories["property_tax"].amount) == "-500000.000000"
        assert str(categories["property_tax"].normalized_amount) == "500000.000000"
        assert categories["property_tax"].normalization_reason.startswith("Expense sign")
        assert categories["net_operating_income"].period_end == date(2026, 6, 30)
        assert all(line.validation_status == "passed" for line in lines)
        assert all(line.validation_findings == [] for line in lines)

        variances = list((await session.scalars(
            select(DealVarianceRow).where(DealVarianceRow.deal_id == deal_id)
        )).all())
        by_category = {variance.category: variance for variance in variances}
        assert set(by_category) == {
            "operating_statement_total_mismatch",
            "rent_roll_vs_operating_statement",
        }
        assert str(
            by_category["rent_roll_vs_operating_statement"].financial_impact
        ) == "240000.000000"
        assert by_category["rent_roll_vs_operating_statement"].materiality == "material"

        document = await session.get(DealDocumentRow, document_id)
        assert document.extraction_status == "extracted"
        assert document.review_status == "system_validated"
        assert document.metadata_["cre_statement_header_row"] == 1
        assert document.metadata_["cre_row_count"] == 4


@pytest.mark.asyncio
async def test_t12_ingestion_reads_real_cre_csv_with_title_rows(
    test_client, monkeypatch,
) -> None:
    from cyrenza.cre.operating_statement_ingestion import (
        ingest_operating_statement_document,
    )
    from cyrenza.models import DealDocumentRow, OperatingStatementLineRow
    from cyrenza.tools.vault.tabular import _parse_csv

    deal_id, document_id = await _seed_statement_package(test_client)
    source = (
        Path(__file__).parents[1]
        / "scripts"
        / "slice2_docs"
        / "atlantic_quarter_t12_operating_statement.csv"
    )
    parsed = _parse_csv(source.read_bytes(), max_rows=500)
    monkeypatch.setattr(
        "cyrenza.tools.vault.tabular.read_tabular",
        AsyncMock(return_value=parsed),
    )

    factory = test_client._transport.app.state.session_factory_test
    result = await ingest_operating_statement_document(
        document_id, session_factory=factory,
    )
    assert result.status == "extracted"
    assert result.row_count == 14

    async with factory() as session:
        lines = list((await session.scalars(
            select(OperatingStatementLineRow).where(
                OperatingStatementLineRow.deal_id == deal_id,
            )
        )).all())
        categories = {line.normalized_category for line in lines}
        assert {
            "rental_income",
            "recoveries",
            "property_tax",
            "insurance",
            "net_operating_income",
        }.issubset(categories)

        document = await session.get(DealDocumentRow, document_id)
        assert document.metadata_["cre_statement_header_row"] == 2
        assert document.metadata_["cre_statement_layout"] == {
            "line_item": 1,
            "months": [],
            "total": 2,
        }


@pytest.mark.asyncio
async def test_messy_vertical_ttm_statement_accepts_accounting_formats(
    test_client, monkeypatch,
) -> None:
    from cyrenza.cre.operating_statement_ingestion import (
        ingest_operating_statement_document,
    )
    from cyrenza.models import OperatingStatementLineRow
    from cyrenza.tools.vault.tabular import _parse_csv

    deal_id, document_id = await _seed_statement_package(test_client)
    source = Path(__file__).parent / "fixtures" / "cre" / "messy_cape_t12.csv"
    parsed = _parse_csv(source.read_bytes(), max_rows=500)
    monkeypatch.setattr(
        "cyrenza.tools.vault.tabular.read_tabular",
        AsyncMock(return_value=parsed),
    )

    factory = test_client._transport.app.state.session_factory_test
    result = await ingest_operating_statement_document(
        document_id, session_factory=factory,
    )
    assert result.status == "extracted"
    assert result.row_count == 9

    async with factory() as session:
        lines = list((await session.scalars(
            select(OperatingStatementLineRow).where(
                OperatingStatementLineRow.deal_id == deal_id,
            )
        )).all())
        by_category = {line.normalized_category: line for line in lines}
        assert by_category["rental_income"].normalized_amount == 4050000
        assert by_category["recoveries"].normalized_amount == 720000
        assert by_category["property_tax"].amount == -840000
        assert by_category["property_tax"].normalized_amount == 840000
        assert by_category["net_operating_income"].normalized_amount == 3405000
