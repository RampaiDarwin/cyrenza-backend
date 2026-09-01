"""A Deal supplies Assistant context; it is not a composition dashboard."""

from __future__ import annotations

import pytest

from tests.conftest import auth_headers


@pytest.mark.asyncio
async def test_deal_detail_does_not_emit_work_or_dashboard_composition(test_client):
    from cyrenza.models import DealRow

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        session.add(
            DealRow(
                id="context-only-deal",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                name="Northbank acquisition",
                deal_type="acquisition",
                stage="underwriting",
                status="active",
                currency="USD",
                created_by_user_id="test-user-123",
            )
        )
        await session.commit()

    response = await test_client.get(
        "/v1/deals/context-only-deal",
        headers=auth_headers(),
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert set(result) == {"deal", "property", "properties", "capabilities"}
    assert result["deal"]["deal_id"] == "context-only-deal"
    assert "brief" not in result
    assert "summary" not in result
    assert "professional_work" not in result
    assert "current_result" not in result

    for legacy_path in ("brief", "composition"):
        legacy = await test_client.get(
            f"/v1/deals/context-only-deal/{legacy_path}",
            headers=auth_headers(),
        )
        assert legacy.status_code == 404
