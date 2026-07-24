"""CRE diligence issue register acceptance tests."""
from __future__ import annotations

from decimal import Decimal

import pytest

from cyrenza.models import DealVarianceRow
from tests.conftest import auth_headers


async def _create_deal(test_client) -> str:
    response = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Diligence Test Acquisition",
            "deal_type": "acquisition",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["deal"]["deal_id"]


@pytest.mark.asyncio
async def test_manual_diligence_issue_lifecycle(test_client) -> None:
    deal_id = await _create_deal(test_client)
    created = await test_client.post(
        f"/v1/deals/{deal_id}/diligence/issues",
        headers=auth_headers(),
        json={
            "title": "Environmental report identifies recognized condition",
            "category": "environmental",
            "severity": "high",
            "description": "The Phase I report identifies a former fuel tank.",
            "impact": "Potential remediation cost and closing delay.",
            "recommendation": "Complete Phase II testing before committee.",
            "evidence": [
                {"type": "vault_file", "file_id": "phase-i", "page": 34},
            ],
            "owner_user_id": "test-user-123",
        },
    )
    assert created.status_code == 201, created.text
    issue = created.json()["issue"]
    assert issue["status"] == "open"
    assert issue["severity"] == "high"

    listed = await test_client.get(
        f"/v1/deals/{deal_id}/diligence/issues",
        headers=auth_headers(),
    )
    assert listed.status_code == 200
    assert listed.json()["count"] == 1

    unresolved = await test_client.patch(
        f"/v1/deals/{deal_id}/diligence/issues/{issue['issue_id']}",
        headers=auth_headers(),
        json={"status": "resolved"},
    )
    assert unresolved.status_code == 400

    resolved = await test_client.patch(
        f"/v1/deals/{deal_id}/diligence/issues/{issue['issue_id']}",
        headers=auth_headers(),
        json={
            "status": "resolved",
            "resolution": "Phase II found no actionable contamination.",
        },
    )
    assert resolved.status_code == 200
    assert resolved.json()["issue"]["resolved_by_user_id"] == "test-user-123"


@pytest.mark.asyncio
async def test_material_variance_promotes_to_diligence_issue(test_client) -> None:
    deal_id = await _create_deal(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        session.add(DealVarianceRow(
            id="material-variance",
            tenant_id="test-tenant-456",
            deal_id=deal_id,
            category="lease_vs_rent_roll",
            canonical_key="suite-210:base_rent_monthly",
            left_label="Executed lease",
            right_label="Rent roll",
            left_value="125000",
            right_value="100000",
            financial_impact=Decimal("300000"),
            currency="ZAR",
            materiality="material",
            status="open",
        ))
        await session.commit()

    synced = await test_client.post(
        f"/v1/deals/{deal_id}/diligence/issues/sync",
        headers=auth_headers(),
    )
    assert synced.status_code == 200
    assert synced.json()["changed"] == 1

    listed = await test_client.get(
        f"/v1/deals/{deal_id}/diligence/issues",
        headers=auth_headers(),
    )
    issue = listed.json()["issues"][0]
    assert issue["source_variance_id"] == "material-variance"
    assert issue["category"] == "data_reconciliation"
    assert issue["severity"] == "high"
