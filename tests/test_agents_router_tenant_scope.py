"""The public agent API exposes only the Cyrenza CRE Concierge."""

from __future__ import annotations

import pytest

from tests.conftest import auth_headers


@pytest.mark.asyncio
async def test_get_agent_internal_system_reviewer_returns_404(
    test_client, real_agent_registry,
):
    """Internal ``_system/...`` agents (industry starts with ``_``) are
    never exposed via the user-facing detail endpoint, regardless of
    firm configuration."""
    transport_app = test_client._transport.app
    transport_app.state.agent_registry = real_agent_registry

    resp = await test_client.get(
        "/v1/agents/system-reviewer",
        headers=auth_headers(),
    )
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_get_concierge_returns_200(
    test_client, agent_registry,
):
    """The Concierge is public while its CRE skills remain internal."""
    resp = await test_client.get(
        "/v1/agents/cyrenza-concierge",
        headers=auth_headers(),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["agent_id"] == "cyrenza-concierge"
    assert body["industry"] == "commercial_real_estate"

    internal = await test_client.get(
        "/v1/agents/cre-valuation",
        headers=auth_headers(),
    )
    assert internal.status_code == 404
