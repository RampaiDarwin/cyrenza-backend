"""PR1.A2 — ``/v1/agents/{agent_id}`` tenant scoping.

The detail endpoint must apply the same tenant-industry filter that the
list endpoint at ``/v1/agents`` already applies via
``registry.get_for_tenant(enabled, disabled)``. Without this filter,
any authenticated user can enumerate agent metadata across every
industry in the catalog (and reveal internal ``_system`` reviewer
agents that should never appear in user-facing routing).

Three behaviour tests:

  1. An agent in an industry the tenant does NOT have enabled returns
     404 (not 403, to avoid existence enumeration).
  2. An internal ``_system`` reviewer (industry starts with ``_``)
     returns 404 even when the tenant has no industry restrictions.
  3. An agent in an enabled industry returns 200 with the metadata.
"""

from __future__ import annotations

import pytest

from tests.conftest import auth_headers


@pytest.mark.asyncio
async def test_get_agent_outside_enabled_industries_returns_404(
    test_client, agent_registry,
):
    """When a tenant's ``enabled_industries`` excludes an agent's
    industry, the detail endpoint must 404."""
    # Restrict the seeded test tenant to only `finance`. The `cre-valuation`
    # agent (industry `commercial_real_estate`) is then out of scope.
    from sqlalchemy import update

    # The conftest test_client patches `_db_module.get_session` AFTER it
    # registers the dependency override, so importing get_session via
    # `cyrenza.db` returns the patched (test) function, which is NOT the
    # override-dict key. `cyrenza.app_deps.get_session` was imported
    # before the patch and still references the original function, which
    # IS the dict key.
    from cyrenza.app_deps import get_session as _key_get_session
    from cyrenza.models import TenantRow

    overrides = test_client._transport.app.dependency_overrides
    get_session_override = overrides[_key_get_session]
    async for s in get_session_override():
        await s.execute(
            update(TenantRow)
            .where(TenantRow.id == "test-tenant-456")
            .values(enabled_industries=["finance"])
        )
        await s.commit()
        break

    resp = await test_client.get(
        "/v1/agents/cre-valuation",
        headers=auth_headers(),
    )
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_get_agent_internal_system_reviewer_returns_404(
    test_client, real_agent_registry,
):
    """Internal ``_system/...`` agents (industry starts with ``_``) are
    never exposed via the user-facing detail endpoint, regardless of
    tenant industry config."""
    transport_app = test_client._transport.app
    transport_app.state.agent_registry = real_agent_registry

    resp = await test_client.get(
        "/v1/agents/system-reviewer",
        headers=auth_headers(),
    )
    assert resp.status_code == 404, resp.text


@pytest.mark.asyncio
async def test_get_agent_in_enabled_industry_returns_200(
    test_client, agent_registry,
):
    """An agent within an enabled industry returns its metadata."""
    # The seeded tenant in conftest enables all 8 industries; the
    # test agent_registry includes `cre-valuation` in
    # `commercial_real_estate`.
    resp = await test_client.get(
        "/v1/agents/cre-valuation",
        headers=auth_headers(),
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["agent_id"] == "cre-valuation"
    assert body["industry"] == "commercial_real_estate"
