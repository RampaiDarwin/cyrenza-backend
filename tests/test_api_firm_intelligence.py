"""Firm Intelligence record API tests."""
from __future__ import annotations

import pytest

from tests.conftest import auth_headers


@pytest.mark.asyncio
async def test_firm_intelligence_accepts_relationship_and_outcome_records(
    test_client,
) -> None:
    for record_type, title in (
        ("relationship", "Seller relationship: Meridian Properties"),
        ("outcome", "Lund Pointe year-one operating result"),
    ):
        response = await test_client.post(
            "/v1/firm-intelligence/records",
            headers=auth_headers(),
            json={
                "workspace_id": "test-ws-001",
                "record_type": record_type,
                "title": title,
                "summary": "Verified CRE firm knowledge.",
                "content": {"status": "verified"},
                "source_links": {"artifact_id": f"{record_type}-artifact"},
                "tags": ["south_africa", "retail"],
                "asset_class": "retail",
                "country_code": "za",
            },
        )
        assert response.status_code == 201, response.text
        assert response.json()["record"]["location"]["country_code"] == "ZA"

    listed = await test_client.get(
        "/v1/firm-intelligence/records",
        headers=auth_headers(),
        params={"record_type": "outcome", "q": "year-one"},
    )
    assert listed.status_code == 200
    assert listed.json()["count"] == 1
    assert listed.json()["records"][0]["record_type"] == "outcome"
