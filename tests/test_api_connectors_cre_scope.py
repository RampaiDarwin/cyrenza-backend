"""The product exposes exactly Cyrenza's five CRE-relevant sources."""
from __future__ import annotations

import pytest

from tests.conftest import auth_headers


@pytest.mark.asyncio
async def test_available_connections_are_closed_to_five_cre_sources(test_client) -> None:
    response = await test_client.get(
        "/v1/connectors/available",
        headers=auth_headers(),
    )
    assert response.status_code == 200, response.text
    sources = {
        row["connector_type"]: row for row in response.json()["connectors"]
    }
    assert set(sources) == {
        "gmail", "outlook", "google_drive", "onedrive", "costar",
    }
    assert sources["costar"]["capability"] == "runtime_cre_data"
    assert all(
        sources[source]["capability"] == "deal_evidence"
        for source in {"gmail", "outlook", "google_drive", "onedrive"}
    )
