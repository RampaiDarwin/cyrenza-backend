"""Reviewable CRE table API tests."""
from __future__ import annotations

import pytest

from tests.conftest import auth_headers


async def _setup_deal_documents(test_client) -> tuple[str, dict[str, str]]:
    from cyrenza.models import VaultFileRow

    property_response = await test_client.post(
        "/v1/properties",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Canal Walk Offices",
            "asset_class": "office",
        },
    )
    property_id = property_response.json()["property"]["property_id"]
    deal_response = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "property_id": property_id,
            "name": "Canal Walk Acquisition",
            "deal_type": "acquisition",
            "currency": "ZAR",
        },
    )
    deal_id = deal_response.json()["deal"]["deal_id"]

    file_specs = {
        "rent_roll": ("file-rent-roll", "rent-roll.xlsx", "xlsx"),
        "operating_statement": ("file-t12", "t12.xlsx", "xlsx"),
        "lease": ("file-lease", "anchor-lease.pdf", "pdf"),
    }
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        for file_id, filename, file_format in file_specs.values():
            session.add(VaultFileRow(
                id=file_id,
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                filename=filename,
                document_type=file_format,
                size_bytes=1024,
                storage_path=f"test/{filename}",
                status="ready",
                owner_id="test-user-123",
            ))
        await session.commit()

    document_ids: dict[str, str] = {}
    for kind, (file_id, _, _) in file_specs.items():
        linked = await test_client.post(
            f"/v1/deals/{deal_id}/documents",
            headers=auth_headers(),
            json={"vault_file_id": file_id, "document_kind": kind},
        )
        assert linked.status_code == 201, linked.text
        document_ids[kind] = linked.json()["document"]["document_id"]
    return deal_id, document_ids


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("asset_class", "expected_views", "absent_views", "primary_measure"),
    [
        (
            "retail",
            {"documents", "rent-roll", "operating-statement", "leases", "reconciliation", "diligence"},
            set(),
            "area",
        ),
        (
            "multifamily",
            {"documents", "rent-roll", "operating-statement", "leases", "multifamily-unit-mix", "reconciliation", "diligence"},
            set(),
            "units",
        ),
        (
            "hospitality",
            {"documents", "operating-statement", "hospitality-performance", "reconciliation", "diligence"},
            {"rent-roll", "leases"},
            "keys",
        ),
        (
            "land",
            {"documents", "reconciliation", "diligence"},
            {"rent-roll", "operating-statement", "leases"},
            "land_area",
        ),
    ],
)
async def test_review_schema_is_asset_class_specific_and_buildable(
    test_client, asset_class, expected_views, absent_views, primary_measure,
) -> None:
    property_response = await test_client.post(
        "/v1/properties",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": f"{asset_class.title()} Review Property",
            "asset_class": asset_class,
        },
    )
    assert property_response.status_code == 201, property_response.text
    deal_response = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "property_id": property_response.json()["property"]["property_id"],
            "name": f"{asset_class.title()} Acquisition",
            "deal_type": "acquisition",
        },
    )
    deal_id = deal_response.json()["deal"]["deal_id"]
    response = await test_client.get(
        f"/v1/deals/{deal_id}/review-schema",
        headers=auth_headers(),
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    views = {view["id"] for view in payload["views"]}
    assert views == expected_views
    assert not views.intersection(absent_views)
    assert payload["primary_measure"] == primary_measure
    assert payload["review_focus"]
    for view in payload["views"]:
        if view["kind"] != "table":
            continue
        assert view["columns"]
        assert all(column["key"] for column in view["columns"])
        assert any(column["key"] == "review_status" for column in view["columns"])


@pytest.mark.asyncio
async def test_multifamily_review_contract_uses_cre_unit_fields(test_client) -> None:
    property_response = await test_client.post(
        "/v1/properties",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Harbour Residential",
            "asset_class": "multifamily",
        },
    )
    deal_response = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "property_id": property_response.json()["property"]["property_id"],
            "name": "Harbour Residential Acquisition",
            "deal_type": "acquisition",
        },
    )
    response = await test_client.get(
        f"/v1/deals/{deal_response.json()['deal']['deal_id']}/review-schema",
        headers=auth_headers(),
    )
    rent_roll = next(view for view in response.json()["views"] if view["id"] == "rent-roll")
    assert rent_roll["label"] == "Unit rent roll"
    assert {column["key"] for column in rent_roll["columns"]} >= {
        "suite", "occupancy_status", "base_rent_monthly",
        "market_rent_monthly", "concessions", "arrears",
    }


@pytest.mark.asyncio
async def test_rent_roll_table_replace_list_and_review(test_client) -> None:
    deal_id, documents = await _setup_deal_documents(test_client)
    replaced = await test_client.put(
        f"/v1/deals/{deal_id}/tables/rent-roll",
        headers=auth_headers(),
        json={
            "deal_document_id": documents["rent_roll"],
            "rows": [
                {
                    "record_key": "suite-100-current",
                    "suite": "100",
                    "tenant_name": "Anchor Retail (Pty) Ltd",
                    "occupancy_status": "occupied",
                    "rentable_area": "4500",
                    "area_unit": "sqm",
                    "lease_expiration_date": "2031-05-31",
                    "base_rent_monthly": "450000",
                    "recovery_structure": "gross",
                    "source_locator": {"sheet": "Rent Roll", "row": 12},
                    "confidence": 0.96,
                },
                {
                    "record_key": "suite-200-vacant",
                    "suite": "200",
                    "occupancy_status": "vacant",
                    "rentable_area": "900",
                    "area_unit": "sqm",
                    "base_rent_monthly": "0",
                    "source_locator": {"sheet": "Rent Roll", "row": 13},
                    "confidence": 0.99,
                },
            ],
        },
    )
    assert replaced.status_code == 200, replaced.text
    assert replaced.json()["row_count"] == 2

    table = await test_client.get(
        f"/v1/deals/{deal_id}/tables/rent-roll", headers=auth_headers(),
    )
    assert table.status_code == 200
    assert table.json()["row_count"] == 2
    assert table.json()["total"] == 2
    assert table.json()["has_more"] is False
    anchor = next(row for row in table.json()["rows"] if row["suite"] == "100")
    assert anchor["source_locator"] == {"sheet": "Rent Roll", "row": 12}

    first_page = await test_client.get(
        f"/v1/deals/{deal_id}/tables/rent-roll",
        headers=auth_headers(),
        params={"limit": 1, "sort": "suite", "order": "asc"},
    )
    assert first_page.status_code == 200, first_page.text
    assert first_page.json()["row_count"] == 1
    assert first_page.json()["total"] == 2
    assert first_page.json()["has_more"] is True
    assert first_page.json()["rows"][0]["suite"] == "100"

    searched = await test_client.get(
        f"/v1/deals/{deal_id}/tables/rent-roll",
        headers=auth_headers(),
        params={
            "occupancy_status": "occupied",
            "q": "Anchor Retail",
            "sort": "base_rent_annual",
            "order": "desc",
        },
    )
    assert searched.status_code == 200, searched.text
    assert searched.json()["total"] == 1
    assert searched.json()["rows"][0]["tenant_name"] == "Anchor Retail (Pty) Ltd"

    reviewed = await test_client.patch(
        f"/v1/deals/{deal_id}/tables/rent-roll/{anchor['id']}",
        headers=auth_headers(),
        json={
            "review_status": "corrected",
            "base_rent_monthly": "455000",
            "recovery_structure": "modified_gross",
        },
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["row"]["review_status"] == "corrected"
    assert reviewed.json()["row"]["base_rent_monthly"] == "455000.000000"
    assert reviewed.json()["row"]["reviewed_by_user_id"] == "test-user-123"

    invalid_approval = await test_client.patch(
        f"/v1/deals/{deal_id}/tables/rent-roll/{anchor['id']}",
        headers=auth_headers(),
        json={"review_status": "approved", "base_rent_monthly": "460000"},
    )
    assert invalid_approval.status_code == 400

    remaining_ids = [
        row["id"]
        for row in table.json()["rows"]
        if row["id"] != anchor["id"]
    ]
    bulk_reviewed = await test_client.post(
        f"/v1/deals/{deal_id}/tables/rent-roll/review",
        headers=auth_headers(),
        json={"row_ids": remaining_ids, "review_status": "approved"},
    )
    assert bulk_reviewed.status_code == 200, bulk_reviewed.text
    assert bulk_reviewed.json()["row_count"] == 1
    assert bulk_reviewed.json()["rows"][0]["review_status"] == "approved"
    assert bulk_reviewed.json()["rows"][0]["reviewed_by_user_id"] == "test-user-123"

    documents_response = await test_client.get(
        f"/v1/deals/{deal_id}/documents", headers=auth_headers(),
    )
    rent_document = next(
        row for row in documents_response.json()["documents"]
        if row["document_id"] == documents["rent_roll"]
    )
    assert rent_document["review_status"] == "corrected"

    duplicate_ids = await test_client.post(
        f"/v1/deals/{deal_id}/tables/rent-roll/review",
        headers=auth_headers(),
        json={
            "row_ids": [remaining_ids[0], remaining_ids[0]],
            "review_status": "approved",
        },
    )
    assert duplicate_ids.status_code == 400

    invalid_bulk_correction = await test_client.post(
        f"/v1/deals/{deal_id}/tables/rent-roll/review",
        headers=auth_headers(),
        json={"row_ids": remaining_ids, "review_status": "corrected"},
    )
    assert invalid_bulk_correction.status_code == 422

    rejected = await test_client.post(
        f"/v1/deals/{deal_id}/tables/rent-roll/review",
        headers=auth_headers(),
        json={"row_ids": remaining_ids, "review_status": "rejected"},
    )
    assert rejected.status_code == 200
    documents_response = await test_client.get(
        f"/v1/deals/{deal_id}/documents", headers=auth_headers(),
    )
    rent_document = next(
        row for row in documents_response.json()["documents"]
        if row["document_id"] == documents["rent_roll"]
    )
    assert rent_document["review_status"] == "rejected"


@pytest.mark.asyncio
async def test_operating_statement_and_lease_tables(test_client) -> None:
    deal_id, documents = await _setup_deal_documents(test_client)
    statement = await test_client.put(
        f"/v1/deals/{deal_id}/tables/operating-statement",
        headers=auth_headers(),
        json={
            "deal_document_id": documents["operating_statement"],
            "rows": [
                {
                    "record_key": "rental-income",
                    "period_start": "2025-07-01",
                    "period_end": "2026-06-30",
                    "line_item": "Base rental income",
                    "normalized_category": "rental_income",
                    "amount": "12500000",
                    "source_locator": {"sheet": "T12", "cell": "N8"},
                },
                {
                    "record_key": "municipal-rates",
                    "period_start": "2025-07-01",
                    "period_end": "2026-06-30",
                    "line_item": "Municipal rates",
                    "normalized_category": "property_tax",
                    "amount": "-1800000",
                    "normalization_adjustment": "-250000",
                    "normalized_amount": "-2050000",
                    "normalization_reason": "Post-acquisition rates normalization",
                },
            ],
        },
    )
    assert statement.status_code == 200, statement.text
    assert statement.json()["row_count"] == 2

    lease = await test_client.put(
        f"/v1/deals/{deal_id}/tables/leases",
        headers=auth_headers(),
        json={
            "deal_document_id": documents["lease"],
            "rows": [
                {
                    "record_key": "anchor-base-lease",
                    "record_type": "base_lease",
                    "tenant_name": "Anchor Retail (Pty) Ltd",
                    "suite": "100",
                    "commencement_date": "2021-06-01",
                    "expiration_date": "2031-05-31",
                    "base_rent_schedule": [
                        {"from": "2026-06-01", "monthly": "455000", "currency": "ZAR"}
                    ],
                    "recovery_structure": "modified_gross",
                    "critical_rights": {"renewal_options": 2, "go_dark": False},
                    "source_locator": {"page": 4, "section": "Lease schedule"},
                }
            ],
        },
    )
    assert lease.status_code == 200, lease.text

    lease_table = await test_client.get(
        f"/v1/deals/{deal_id}/tables/leases", headers=auth_headers(),
    )
    assert lease_table.status_code == 200
    assert lease_table.json()["row_count"] == 1
    assert lease_table.json()["rows"][0]["critical_rights"]["go_dark"] is False

    wrong_source = await test_client.put(
        f"/v1/deals/{deal_id}/tables/operating-statement",
        headers=auth_headers(),
        json={
            "deal_document_id": documents["rent_roll"],
            "rows": [{
                "record_key": "bad",
                "line_item": "Bad source",
                "normalized_category": "other",
                "amount": "1",
            }],
        },
    )
    assert wrong_source.status_code == 404
