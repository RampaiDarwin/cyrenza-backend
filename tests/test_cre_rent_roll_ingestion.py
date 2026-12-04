"""Deterministic deal-document to rent-roll table ingestion tests."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select


@pytest.mark.parametrize("rate_header", [
    "Rent_R_per_sqm_month", "Annual rent / sqft", "Market rent per square foot",
])
def test_rent_per_area_never_becomes_total_rent(rate_header):
    from cyrenza.cre.rent_roll_ingestion import _map_headers

    for headers in (
        ["Suite", "Tenant", "GLA_sqm", rate_header, "Monthly_Rent_R"],
        ["Suite", "Tenant", "GLA_sqm", "Monthly_Rent_R", rate_header],
    ):
        mapping = _map_headers(headers)
        assert mapping["base_rent_monthly"] == headers.index("Monthly_Rent_R")
        assert mapping["rentable_area"] == 2
        assert "base_rent_annual" not in mapping
        assert "market_rent_monthly" not in mapping


def test_rate_only_column_does_not_manufacture_total_rent():
    from cyrenza.cre.rent_roll_ingestion import _map_headers

    mapping = _map_headers(["Suite", "Tenant", "Rent per sqm per month"])
    assert set(mapping) == {"suite", "tenant_name"}


async def _seed_rent_roll_document(
    test_client,
    *,
    document_type: str = "xlsx",
    security_status: str = "clean",
) -> tuple[str, str]:
    from cyrenza.models import DealDocumentRow, DealRow, PropertyRow, VaultFileRow

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        property_row = PropertyRow(
            id="property-auto-rent-roll",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Lund Pointe Plaza",
            asset_class="retail",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        deal = DealRow(
            id="deal-auto-rent-roll",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=property_row.id,
            name="Lund Pointe Acquisition",
            deal_type="acquisition",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        vault_file = VaultFileRow(
            id="file-auto-rent-roll",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename=f"lund-pointe-rent-roll.{document_type}",
            document_type=document_type,
            size_bytes=2048,
            storage_path="test/lund-pointe-rent-roll.xlsx",
            status="ready",
            security_status=security_status,
            owner_id="test-user-123",
        )
        document = DealDocumentRow(
            id="document-auto-rent-roll",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            vault_file_id=vault_file.id,
            document_kind="rent_roll",
            linked_by_user_id="test-user-123",
        )
        session.add_all([property_row, deal, vault_file, document])
        await session.commit()
    return deal.id, document.id


@pytest.mark.asyncio
async def test_rent_roll_extraction_rejects_uncleared_vault_source(
    test_client,
) -> None:
    from cyrenza.cre.rent_roll_ingestion import ingest_rent_roll_document
    from cyrenza.models import DealDocumentRow

    _, document_id = await _seed_rent_roll_document(
        test_client,
        security_status="pending",
    )
    factory = test_client._transport.app.state.session_factory_test

    result = await ingest_rent_roll_document(
        document_id,
        session_factory=factory,
    )

    assert result.status == "quarantined"
    async with factory() as session:
        document = await session.get(DealDocumentRow, document_id)
        assert document.extraction_status == "quarantined"


@pytest.mark.asyncio
async def test_rent_roll_ingestion_populates_rows_and_total_variance(
    test_client, monkeypatch,
) -> None:
    from cyrenza.cre.rent_roll_ingestion import ingest_rent_roll_document
    from cyrenza.models import DealDocumentRow, DealVarianceRow, RentRollEntryRow

    deal_id, document_id = await _seed_rent_roll_document(test_client)
    parsed = {
        "headers": [],
        "rows": [],
        "sheet": "Rent Roll",
        "normalized": {
            "headers": [
                "Suite", "Tenant Name", "GLA sqm", "Monthly Rent",
                "Annual Rent", "Lease Expiry", "Recovery Type", "Status",
            ],
            "rows": [
                ["100", "MegaBank Corp", "4500", "R150000", "R1800000", "31/05/2031", "Gross", "Occupied"],
                ["101", "Local Dentist", "2500", "R75000", "R900000", "30/06/2029", "Modified Gross", "Occupied"],
                ["102", "VACANT", "1500", "R0", "R0", "", "", "Vacant"],
                ["TOTALS", "", "8500", "R225000", "R2700000", "", "", ""],
                ["Notes:", "Rents exclude separately billed recoveries.", "", "", "", "", "", ""],
            ],
            "totals_check": [
                {
                    "column": "Monthly Rent",
                    "stated": 240000.0,
                    "computed": 225000.0,
                    "delta": -15000.0,
                    "ties": False,
                }
            ],
            "notes": ["TOTALS DO NOT TIE"],
        },
    }
    monkeypatch.setattr(
        "cyrenza.tools.vault.tabular.read_tabular",
        AsyncMock(return_value=parsed),
    )

    factory = test_client._transport.app.state.session_factory_test
    result = await ingest_rent_roll_document(
        document_id, session_factory=factory,
    )
    assert result.status == "extracted"
    assert result.row_count == 3
    assert result.variance_count == 1

    async with factory() as session:
        rows = list((await session.scalars(
            select(RentRollEntryRow)
            .where(RentRollEntryRow.deal_id == deal_id)
            .order_by(RentRollEntryRow.record_key)
        )).all())
        assert len(rows) == 3
        assert rows[0].suite == "100"
        assert str(rows[0].base_rent_monthly) == "150000.000000"
        assert rows[1].recovery_structure == "modified_gross"
        assert rows[2].occupancy_status == "vacant"
        assert rows[0].source_locator == {
            "sheet": "Rent Roll", "normalized_row": 1,
        }
        assert all(row.validation_status == "passed" for row in rows)
        assert all(row.validation_findings == [] for row in rows)

        variance = await session.scalar(
            select(DealVarianceRow).where(DealVarianceRow.deal_id == deal_id)
        )
        variance_id = variance.id
        assert variance.category == "rent_roll_total_mismatch"
        assert variance.materiality == "material"
        assert str(variance.financial_impact) == "15000.000000"

        document = await session.get(DealDocumentRow, document_id)
        assert document.extraction_status == "extracted"
        assert document.review_status == "system_validated"
        assert document.metadata_["cre_header_mapping"]["suite"] == 0
        assert document.metadata_["cre_row_count"] == 3

    refreshed = await ingest_rent_roll_document(
        document_id, session_factory=factory,
    )
    assert refreshed.status == "extracted"
    async with factory() as session:
        variances = list((await session.scalars(
            select(DealVarianceRow).where(DealVarianceRow.deal_id == deal_id)
        )).all())
        assert len(variances) == 1
        assert variances[0].id == variance_id

        variances[0].status = "resolved"
        variances[0].resolution = "Reviewed and accepted."
        await session.commit()

    rerun = await ingest_rent_roll_document(
        document_id, session_factory=factory,
    )
    assert rerun.status == "extracted"
    async with factory() as session:
        variances = list((await session.scalars(
            select(DealVarianceRow).where(DealVarianceRow.deal_id == deal_id)
        )).all())
        assert len(variances) == 1
        assert variances[0].id == variance_id
        assert variances[0].status == "resolved"


@pytest.mark.asyncio
async def test_unrecognized_rent_roll_requires_mapping(test_client, monkeypatch) -> None:
    from cyrenza.cre.rent_roll_ingestion import ingest_rent_roll_document
    from cyrenza.models import DealDocumentRow

    _, document_id = await _seed_rent_roll_document(test_client)
    monkeypatch.setattr(
        "cyrenza.tools.vault.tabular.read_tabular",
        AsyncMock(return_value={
            "headers": ["A", "B", "C"],
            "rows": [["x", "y", "z"]],
            "sheet": "Unknown",
        }),
    )
    factory = test_client._transport.app.state.session_factory_test
    result = await ingest_rent_roll_document(
        document_id, session_factory=factory,
    )
    assert result.status == "needs_mapping"

    async with factory() as session:
        document = await session.get(DealDocumentRow, document_id)
        assert document.extraction_status == "needs_mapping"
        assert "Required rent-roll columns" in document.metadata_["cre_extraction_error"]


@pytest.mark.asyncio
async def test_truncated_rent_roll_is_blocked_before_rows_are_replaced(
    test_client, monkeypatch,
) -> None:
    from cyrenza.cre.rent_roll_ingestion import ingest_rent_roll_document
    from cyrenza.models import (
        DealDocumentRow,
        DealProductionExceptionRow,
        RentRollEntryRow,
    )

    deal_id, document_id = await _seed_rent_roll_document(test_client)
    monkeypatch.setattr(
        "cyrenza.tools.vault.tabular.read_tabular",
        AsyncMock(return_value={
            "headers": ["Suite", "Tenant", "Monthly Rent"],
            "rows": [["G01", "North Quay", "R125000"]],
            "row_count": 6000,
            "truncated_rows": 5999,
            "sheet": "Rent Roll",
        }),
    )
    factory = test_client._transport.app.state.session_factory_test

    result = await ingest_rent_roll_document(
        document_id, session_factory=factory,
    )

    assert result.status == "requires_advanced"
    async with factory() as session:
        rows = list((await session.scalars(select(RentRollEntryRow).where(
            RentRollEntryRow.deal_id == deal_id,
        ))).all())
        assert rows == []
        document = await session.get(DealDocumentRow, document_id)
        assert document.extraction_status == "requires_advanced"
        exception = await session.scalar(select(DealProductionExceptionRow).where(
            DealProductionExceptionRow.deal_document_id == document_id,
            DealProductionExceptionRow.category == "incomplete_source_coverage",
        ))
        assert exception is not None
        assert exception.route == "system_production"


@pytest.mark.asyncio
async def test_pdf_rent_roll_table_flows_into_review_rows(
    test_client, monkeypatch,
) -> None:
    from cyrenza.cre.rent_roll_ingestion import ingest_rent_roll_document
    from cyrenza.models import DealDocumentRow, RentRollEntryRow

    deal_id, document_id = await _seed_rent_roll_document(
        test_client, document_type="pdf",
    )
    monkeypatch.setattr(
        "cyrenza.vault.reader.read_file_with_quality",
        AsyncMock(return_value={
            "text": "Lund Pointe rent roll",
            "quality": {
                "method": "digital",
                "confidence": 0.95,
                "ocr_used": False,
                "page_count": 4,
                "has_tables": True,
            },
            "tables": [
                {
                    "page": 1,
                    "headers": ["Summary", "Value"],
                    "rows": [["Units", "2"]],
                },
                {
                    "page": 3,
                    "headers": [
                        "Suite", "Tenant Name", "GLA sqm",
                        "Monthly Rent", "Lease Expiry", "Status",
                    ],
                    "rows": [
                        ["100", "MegaBank Corp", "4500", "R150000", "31/05/2031", "Occupied"],
                        ["101", "Local Dentist", "2500", "R75000", "30/06/2029", "Occupied"],
                    ],
                },
            ],
        }),
    )

    factory = test_client._transport.app.state.session_factory_test
    result = await ingest_rent_roll_document(
        document_id, session_factory=factory,
    )
    assert result.status == "extracted"
    assert result.row_count == 2

    async with factory() as session:
        rows = list((await session.scalars(
            select(RentRollEntryRow)
            .where(RentRollEntryRow.deal_id == deal_id)
            .order_by(RentRollEntryRow.record_key)
        )).all())
        assert rows[0].source_locator == {
            "page": 3, "table": 2, "normalized_row": 1,
        }
        assert rows[1].tenant_name == "Local Dentist"

        document = await session.get(DealDocumentRow, document_id)
        assert document.extraction_status == "extracted"
        assert document.metadata_["cre_extraction_quality"]["method"] == "digital"


@pytest.mark.asyncio
async def test_messy_cre_rent_roll_aliases_normalize_from_real_csv(
    test_client, monkeypatch,
) -> None:
    from cyrenza.cre.rent_roll_ingestion import ingest_rent_roll_document
    from cyrenza.models import RentRollEntryRow
    from cyrenza.tools.vault.table_normalizer import normalize_table
    from cyrenza.tools.vault.tabular import _parse_csv

    deal_id, document_id = await _seed_rent_roll_document(
        test_client, document_type="csv",
    )
    source = Path(__file__).parent / "fixtures" / "cre" / "messy_cape_rent_roll.csv"
    parsed = _parse_csv(source.read_bytes(), max_rows=500)
    parsed["normalized"] = normalize_table([parsed["headers"], *parsed["rows"]])
    monkeypatch.setattr(
        "cyrenza.tools.vault.tabular.read_tabular",
        AsyncMock(return_value=parsed),
    )

    factory = test_client._transport.app.state.session_factory_test
    result = await ingest_rent_roll_document(document_id, session_factory=factory)
    assert result.status == "extracted"
    assert result.row_count == 3

    async with factory() as session:
        rows = list((await session.scalars(
            select(RentRollEntryRow)
            .where(RentRollEntryRow.deal_id == deal_id)
            .order_by(RentRollEntryRow.record_key)
        )).all())
        assert [row.suite for row in rows] == ["G01", "F02", "F03"]
        assert rows[0].tenant_name == "Harbour Foods (Pty) Ltd"
        assert rows[0].base_rent_monthly == 225000
        assert rows[0].lease_commencement_date == date(2021, 6, 1)
        assert rows[0].lease_expiration_date == date(2031, 5, 31)
        assert rows[0].recovery_structure == "nnn"
        assert rows[1].rentable_area == 625.5
        assert rows[1].base_rent_monthly == 112500
        assert rows[2].occupancy_status == "vacant"
        assert rows[2].market_rent_monthly == 69700
