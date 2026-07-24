"""CRE deal variance-register API tests."""
from __future__ import annotations

import pytest

from tests.conftest import auth_headers


@pytest.mark.asyncio
async def test_variance_register_filters_and_resolves(test_client) -> None:
    from cyrenza.models import DealRow, DealVarianceRow, PropertyRow

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        property_row = PropertyRow(
            id="property-variance-api",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Variance Property",
            asset_class="office",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        deal = DealRow(
            id="deal-variance-api",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=property_row.id,
            name="Variance Deal",
            deal_type="acquisition",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        variance = DealVarianceRow(
            id="variance-api-1",
            tenant_id="test-tenant-456",
            deal_id=deal.id,
            category="lease_vs_rent_roll",
            canonical_key="100:base_rent_monthly",
            left_label="Lease abstract: base rent",
            right_label="Rent roll: base rent",
            left_value={"value": "140000"},
            right_value={"value": "150000"},
            difference_amount=10000,
            financial_impact=120000,
            currency="ZAR",
            materiality="material",
            status="open",
        )
        session.add_all([property_row, deal, variance])
        await session.commit()

    response = await test_client.get(
        "/v1/deals/deal-variance-api/variances?materiality=material",
        headers=auth_headers(),
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["count"] == 1
    assert payload["variances"][0]["canonical_key"] == "100:base_rent_monthly"

    response = await test_client.patch(
        "/v1/deals/deal-variance-api/variances/variance-api-1",
        headers=auth_headers(),
        json={
            "status": "resolved",
            "resolution": "Lease governs; corrected the rent roll source.",
        },
    )
    assert response.status_code == 200
    resolved = response.json()["variance"]
    assert resolved["status"] == "resolved"
    assert resolved["resolved_by_user_id"] == "test-user-123"
    assert resolved["resolved_at"] is not None

    response = await test_client.get(
        "/v1/deals/deal-variance-api/variances",
        headers=auth_headers(),
    )
    assert response.status_code == 200
    assert response.json()["count"] == 0
