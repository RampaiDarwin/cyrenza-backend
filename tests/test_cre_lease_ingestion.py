"""Lease-abstract ingestion and rent-roll reconciliation tests."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select


async def _seed_lease_sources(test_client) -> tuple[str, str]:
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
            id="property-lease-ingest",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Lund Pointe Plaza",
            asset_class="retail",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        deal = DealRow(
            id="deal-lease-ingest",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=property_row.id,
            name="Lund Pointe Acquisition",
            deal_type="acquisition",
            currency="ZAR",
            as_of_date=None,
            created_by_user_id="test-user-123",
        )
        rent_file = VaultFileRow(
            id="file-lease-rent-roll",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="rent-roll.xlsx",
            document_type="xlsx",
            size_bytes=100,
            storage_path="test/rent-roll.xlsx",
            status="ready",
            security_status="clean",
            owner_id="test-user-123",
        )
        lease_file = VaultFileRow(
            id="file-lease-abstract",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="lease-abstract.xlsx",
            document_type="xlsx",
            size_bytes=100,
            storage_path="test/lease-abstract.xlsx",
            status="ready",
            security_status="clean",
            owner_id="test-user-123",
        )
        rent_document = DealDocumentRow(
            id="document-lease-rent-roll",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            vault_file_id=rent_file.id,
            document_kind="rent_roll",
            extraction_status="extracted",
            is_primary=True,
            linked_by_user_id="test-user-123",
        )
        lease_document = DealDocumentRow(
            id="document-lease-abstract",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            vault_file_id=lease_file.id,
            document_kind="lease",
            linked_by_user_id="test-user-123",
        )
        session.add_all([
            property_row, deal, rent_file, lease_file,
            rent_document, lease_document,
        ])
        await session.flush()
        session.add_all([
            RentRollEntryRow(
                id="rent-row-100",
                tenant_id="test-tenant-456",
                deal_id=deal.id,
                deal_document_id=rent_document.id,
                record_key="suite-100",
                suite="100",
                tenant_name="MegaBank Corp",
                occupancy_status="occupied",
                rentable_area=4500,
                area_unit="sqm",
                lease_expiration_date=date(2031, 5, 31),
                base_rent_monthly=150000,
                base_rent_annual=1800000,
                recovery_structure="gross",
            ),
            RentRollEntryRow(
                id="rent-row-101",
                tenant_id="test-tenant-456",
                deal_id=deal.id,
                deal_document_id=rent_document.id,
                record_key="suite-101",
                suite="101",
                tenant_name="Local Dentist",
                occupancy_status="occupied",
                base_rent_monthly=75000,
                base_rent_annual=900000,
                recovery_structure="modified_gross",
            ),
        ])
        await session.commit()
    return deal.id, lease_document.id


@pytest.mark.asyncio
async def test_lease_ingestion_reconciles_current_terms(test_client, monkeypatch) -> None:
    from cyrenza.cre.lease_ingestion import ingest_lease_document
    from cyrenza.cre.reconciliation import reconcile_lease_to_rent_roll
    from cyrenza.models import DealDocumentRow, DealVarianceRow, LeaseRecordRow

    deal_id, document_id = await _seed_lease_sources(test_client)
    monkeypatch.setattr(
        "cyrenza.tools.vault.tabular.read_tabular",
        AsyncMock(return_value={
            "headers": [
                "Suite", "Tenant", "GLA sqm", "Current Monthly Rent",
                "Lease Expiry", "Recovery Type", "Renewal Options",
            ],
            "rows": [
                ["100", "MegaBank Corp", "4500", "R140000", "30/06/2031", "Gross", "2 x 5 years"],
                ["103", "New Tenant", "500", "R20000", "31/12/2028", "NNN", "None"],
            ],
            "sheet": "Lease Abstract",
        }),
    )
    factory = test_client._transport.app.state.session_factory_test
    result = await ingest_lease_document(document_id, session_factory=factory)
    assert result.status == "extracted"
    assert result.row_count == 2
    assert result.variance_count == 4

    async with factory() as session:
        leases = list((await session.scalars(
            select(LeaseRecordRow)
            .where(LeaseRecordRow.deal_id == deal_id)
            .order_by(LeaseRecordRow.suite)
        )).all())
        assert len(leases) == 2
        assert leases[0].base_rent_schedule[0]["monthly_amount"] == "140000.0"
        assert leases[0].options == [{"summary": "2 x 5 years"}]
        assert leases[0].source_locator == {
            "sheet": "Lease Abstract", "normalized_row": 1,
        }
        assert all(lease.validation_status == "passed" for lease in leases)
        assert all(lease.validation_findings == [] for lease in leases)

        variances = list((await session.scalars(
            select(DealVarianceRow).where(DealVarianceRow.deal_id == deal_id)
        )).all())
        keys = {row.canonical_key for row in variances}
        assert "100:expiration_date" in keys
        assert "100:base_rent_monthly" in keys
        assert "103:missing_rent_roll" in keys
        assert "101:missing_lease" in keys
        rent_variance = next(
            row for row in variances if row.canonical_key == "100:base_rent_monthly"
        )
        assert str(rent_variance.financial_impact) == "120000.000000"
        assert rent_variance.materiality == "material"

        document = await session.get(DealDocumentRow, document_id)
        assert document.extraction_status == "extracted"
        assert document.review_status == "system_validated"
        assert document.metadata_["cre_reconciliation_variance_count"] == 4

        original_ids = {row.canonical_key: row.id for row in variances}
        refreshed = await reconcile_lease_to_rent_roll(
            session, document=document, currency="ZAR",
        )
        await session.commit()
        assert {row.canonical_key: row.id for row in refreshed} == original_ids
        expiration = next(
            row for row in refreshed if row.canonical_key == "100:expiration_date"
        )
        assert expiration.financial_impact is not None
        assert expiration.currency == "ZAR"

        rent_variance.status = "resolved"
        rent_variance.resolution = "Lease value accepted"
        await session.commit()
        regenerated = await reconcile_lease_to_rent_roll(
            session, document=document, currency="ZAR",
        )
        await session.commit()
        assert len(regenerated) == 3
        all_variances = list((await session.scalars(
            select(DealVarianceRow).where(DealVarianceRow.deal_id == deal_id)
        )).all())
        assert len(all_variances) == 4
        assert sum(row.status == "resolved" for row in all_variances) == 1


@pytest.mark.asyncio
async def test_messy_cre_lease_aliases_normalize_from_real_csv(
    test_client, monkeypatch,
) -> None:
    from cyrenza.cre.lease_ingestion import ingest_lease_document
    from cyrenza.models import LeaseRecordRow
    from cyrenza.tools.vault.table_normalizer import normalize_table
    from cyrenza.tools.vault.tabular import _parse_csv

    deal_id, document_id = await _seed_lease_sources(test_client)
    source = Path(__file__).parent / "fixtures" / "cre" / "messy_cape_lease_abstract.csv"
    parsed = _parse_csv(source.read_bytes(), max_rows=500)
    parsed["normalized"] = normalize_table([parsed["headers"], *parsed["rows"]])
    monkeypatch.setattr(
        "cyrenza.tools.vault.tabular.read_tabular",
        AsyncMock(return_value=parsed),
    )

    factory = test_client._transport.app.state.session_factory_test
    result = await ingest_lease_document(document_id, session_factory=factory)
    assert result.status == "extracted"
    assert result.row_count == 2

    async with factory() as session:
        rows = list((await session.scalars(
            select(LeaseRecordRow)
            .where(LeaseRecordRow.deal_id == deal_id)
            .order_by(LeaseRecordRow.record_key)
        )).all())
        assert [row.suite for row in rows] == ["G01", "F02"]
        assert rows[0].base_rent_schedule[0]["monthly_amount"] == "225000.0"
        assert rows[0].commencement_date == date(2021, 6, 1)
        assert rows[0].expiration_date == date(2031, 5, 31)
        assert rows[0].recovery_structure == "nnn"
        assert rows[1].rentable_area == 625.5
        assert rows[1].recovery_structure == "modified_gross"


def test_reconciliation_normalizes_suite_and_legal_tenant_names() -> None:
    from cyrenza.cre.reconciliation import _compare_records, _match_rent_row

    rent = SimpleNamespace(
        id="rent-100",
        suite="Suite 00100",
        tenant_name="Harbour Foods Proprietary Limited",
        rentable_area=None,
        lease_expiration_date=None,
        base_rent_monthly=None,
        base_rent_annual=None,
        recovery_structure=None,
    )
    lease = SimpleNamespace(
        id="lease-100",
        suite="100",
        tenant_name="Harbour Foods (Pty) Ltd",
        rentable_area=None,
        expiration_date=None,
        base_rent_schedule=[],
        recovery_structure=None,
    )
    document = SimpleNamespace(
        tenant_id="tenant", deal_id="deal", id="document", as_of_date=None,
    )
    assert _match_rent_row(lease, [rent], set()) is rent
    assert _compare_records(document, lease, rent, "ZAR") == []


def test_reconciliation_rejects_ambiguous_fuzzy_tenant_match() -> None:
    from cyrenza.cre.reconciliation import _match_rent_row

    lease = SimpleNamespace(suite=None, tenant_name="Harbour Foods")
    rows = [
        SimpleNamespace(id="north", suite=None, tenant_name="Harbour Foods North"),
        SimpleNamespace(id="south", suite=None, tenant_name="Harbour Foods South"),
    ]
    assert _match_rent_row(lease, rows, set()) is None

@pytest.mark.asyncio
async def test_unrecognized_lease_abstract_requires_mapping(
    test_client, monkeypatch,
) -> None:
    from cyrenza.cre.lease_ingestion import ingest_lease_document
    from cyrenza.models import DealDocumentRow

    _, document_id = await _seed_lease_sources(test_client)
    monkeypatch.setattr(
        "cyrenza.tools.vault.tabular.read_tabular",
        AsyncMock(return_value={
            "headers": ["A", "B"], "rows": [["x", "y"]], "sheet": "Unknown",
        }),
    )
    factory = test_client._transport.app.state.session_factory_test
    result = await ingest_lease_document(document_id, session_factory=factory)
    assert result.status == "needs_mapping"
    async with factory() as session:
        document = await session.get(DealDocumentRow, document_id)
        assert document.extraction_status == "needs_mapping"
