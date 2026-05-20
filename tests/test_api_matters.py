"""Phase H Week 3 — matter API endpoint tests.

Locks the contract for the four matter dashboard endpoints:

  * GET /v1/matters                       — list, filtered
  * GET /v1/matters/{id}                  — full matter view
  * GET /v1/matters/{id}/workplan         — just the workplan
  * GET /v1/matters/{id}/conversations    — linked conversations

Auth + tenant isolation are tested via the standard test_client fixture
(JWT auth, in-memory SQLite, seeded test tenant + user). Test-side
seeding goes through the session_factory the test_client fixture
exposes on ``app.state.session_factory_test`` so seed data lands in
the same in-memory DB the API endpoints read from.
"""
from __future__ import annotations

import pytest

from tests.conftest import auth_headers


def _session_factory_from(test_client):
    """Pull the test app's session_factory from the AsyncClient."""
    # httpx.AsyncClient with ASGITransport exposes the app at _transport.app
    return test_client._transport.app.state.session_factory_test


async def _seed(test_client, fn):
    """Run an async seeding function inside a test-app DB session."""
    factory = _session_factory_from(test_client)
    async with factory() as session:
        result = await fn(session)
        await session.commit()
        return result


# =============================================================================
# Auth — every endpoint requires a valid JWT
# =============================================================================


@pytest.mark.asyncio
async def test_list_matters_requires_auth(test_client) -> None:
    response = await test_client.get("/v1/matters")
    assert response.status_code in (401, 403)


@pytest.mark.asyncio
async def test_get_matter_requires_auth(test_client) -> None:
    response = await test_client.get("/v1/matters/some-id")
    assert response.status_code in (401, 403)


# =============================================================================
# List endpoint
# =============================================================================


@pytest.mark.asyncio
async def test_list_matters_returns_empty_when_none_exist(test_client) -> None:
    response = await test_client.get("/v1/matters", headers=auth_headers())
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 0
    assert body["matters"] == []


@pytest.mark.asyncio
async def test_list_matters_returns_seeded_matters(test_client) -> None:
    """Seed two matters via the resolver, then verify they appear in
    the list endpoint with the correct shape."""
    from cyrenza.matters import resolve_matter

    async def _seed_two(session):
        await resolve_matter(
            tenant_id="test-tenant-456", entity_type="matter",
            entity_id="aurora-cabrera",
            name="Aurora — Cabrera FLSA action", db=session,
        )
        await resolve_matter(
            tenant_id="test-tenant-456", entity_type="deal",
            entity_id="project-triton",
            name="Project Triton — Polaris acquisition", db=session,
        )

    await _seed(test_client, _seed_two)

    response = await test_client.get("/v1/matters", headers=auth_headers())
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 2
    names = {m["name"] for m in body["matters"]}
    assert "Aurora — Cabrera FLSA action" in names
    assert "Project Triton — Polaris acquisition" in names


@pytest.mark.asyncio
async def test_list_matters_filters_by_status(test_client) -> None:
    from cyrenza.matters import resolve_matter

    async def _seed(session):
        await resolve_matter(
            tenant_id="test-tenant-456", entity_type="matter",
            entity_id="active-matter", db=session,
        )
        closed = await resolve_matter(
            tenant_id="test-tenant-456", entity_type="matter",
            entity_id="closed-matter", db=session,
        )
        closed.status = "closed"

    factory = _session_factory_from(test_client)
    async with factory() as session:
        await _seed(session)
        await session.commit()

    # Default — list all.
    response = await test_client.get("/v1/matters", headers=auth_headers())
    assert response.json()["count"] == 2

    # Filtered to active.
    response = await test_client.get(
        "/v1/matters?status=active", headers=auth_headers(),
    )
    body = response.json()
    assert body["count"] == 1
    assert body["matters"][0]["entity_id"] == "active-matter"

    # Filtered to closed.
    response = await test_client.get(
        "/v1/matters?status=closed", headers=auth_headers(),
    )
    assert response.json()["count"] == 1


@pytest.mark.asyncio
async def test_list_matters_filters_by_entity_type(test_client) -> None:
    from cyrenza.matters import resolve_matter

    async def _seed_one_each(session):
        await resolve_matter(
            tenant_id="test-tenant-456", entity_type="matter",
            entity_id="m1", db=session,
        )
        await resolve_matter(
            tenant_id="test-tenant-456", entity_type="deal",
            entity_id="d1", db=session,
        )

    await _seed(test_client, _seed_one_each)

    response = await test_client.get(
        "/v1/matters?entity_type=deal", headers=auth_headers(),
    )
    body = response.json()
    assert body["count"] == 1
    assert body["matters"][0]["entity_type"] == "deal"


# =============================================================================
# Get-by-id endpoint
# =============================================================================


@pytest.mark.asyncio
async def test_get_matter_returns_404_for_missing(test_client) -> None:
    response = await test_client.get(
        "/v1/matters/does-not-exist", headers=auth_headers(),
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_get_matter_returns_full_view(test_client) -> None:
    from cyrenza.matters import (
        WorkplanUpdate,
        load_or_create_workplan,
        resolve_matter,
        update_workplan,
    )

    factory = _session_factory_from(test_client)
    async with factory() as session:
        matter = await resolve_matter(
            tenant_id="test-tenant-456", entity_type="matter",
            entity_id="aurora-cabrera",
            name="Aurora — Cabrera FLSA action", db=session,
        )
        await load_or_create_workplan(
            matter_id=matter.id, tenant_id="test-tenant-456", db=session,
        )
        await update_workplan(
            matter_id=matter.id, expected_revision=0,
            update_payload=WorkplanUpdate(
                summary="Reserve adequacy review in progress.",
                next_planned_move="Pull defense budget; re-run bridge.",
                open_items=[
                    {
                        "item_id": "i1",
                        "description": "Reserve memo",
                        "status": "blocked",
                    },
                ],
            ),
            db=session,
        )
        await session.commit()
        matter_id = matter.id

    response = await test_client.get(
        f"/v1/matters/{matter_id}", headers=auth_headers(),
    )
    assert response.status_code == 200
    body = response.json()

    # Matter row shape
    assert body["matter"]["id"] == matter_id
    assert body["matter"]["name"] == "Aurora — Cabrera FLSA action"
    assert body["matter"]["status"] == "active"
    assert body["matter"]["async_work_enabled"] is True

    # Workplan
    assert body["workplan"] is not None
    assert body["workplan"]["summary"] == (
        "Reserve adequacy review in progress."
    )
    assert body["workplan"]["next_planned_move"] == (
        "Pull defense budget; re-run bridge."
    )
    assert len(body["workplan"]["open_items"]) == 1
    assert body["workplan"]["revision"] == 1

    # History sections all present (empty in this test)
    assert isinstance(body["recent_conversations"], list)
    assert isinstance(body["recent_artifacts"], list)
    assert isinstance(body["recent_vault_files"], list)
    assert isinstance(body["delegated_work_in_flight"], list)


# =============================================================================
# Workplan endpoint
# =============================================================================


@pytest.mark.asyncio
async def test_get_workplan_returns_null_when_not_yet_created(
    test_client,
) -> None:
    """A freshly-created matter without a workplan yet returns 200 with
    workplan=null. The FE renders an empty state."""
    from cyrenza.matters import resolve_matter

    factory = _session_factory_from(test_client)
    async with factory() as session:
        matter = await resolve_matter(
            tenant_id="test-tenant-456", entity_type="matter",
            entity_id="aurora-cabrera", db=session,
        )
        await session.commit()
        matter_id = matter.id

    response = await test_client.get(
        f"/v1/matters/{matter_id}/workplan", headers=auth_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["matter_id"] == matter_id
    assert body["workplan"] is None


@pytest.mark.asyncio
async def test_get_workplan_returns_serialized_state(test_client) -> None:
    from cyrenza.matters import (
        WorkplanUpdate,
        load_or_create_workplan,
        resolve_matter,
        update_workplan,
    )

    factory = _session_factory_from(test_client)
    async with factory() as session:
        matter = await resolve_matter(
            tenant_id="test-tenant-456", entity_type="matter",
            entity_id="aurora-cabrera", db=session,
        )
        await load_or_create_workplan(
            matter_id=matter.id, tenant_id="test-tenant-456", db=session,
        )
        await update_workplan(
            matter_id=matter.id, expected_revision=0,
            update_payload=WorkplanUpdate(
                summary="Test summary.",
                decisions=[{"decision_id": "d1", "decision": "X"}],
            ),
            db=session,
        )
        await session.commit()
        matter_id = matter.id

    response = await test_client.get(
        f"/v1/matters/{matter_id}/workplan", headers=auth_headers(),
    )
    body = response.json()
    assert body["workplan"]["summary"] == "Test summary."
    assert len(body["workplan"]["decisions"]) == 1
    assert body["workplan"]["revision"] == 1


# =============================================================================
# Conversations endpoint
# =============================================================================


@pytest.mark.asyncio
async def test_get_matter_conversations_returns_empty_when_no_links(
    test_client,
) -> None:
    from cyrenza.matters import resolve_matter

    factory = _session_factory_from(test_client)
    async with factory() as session:
        matter = await resolve_matter(
            tenant_id="test-tenant-456", entity_type="matter",
            entity_id="aurora-cabrera", db=session,
        )
        await session.commit()
        matter_id = matter.id

    response = await test_client.get(
        f"/v1/matters/{matter_id}/conversations", headers=auth_headers(),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 0
    assert body["conversations"] == []
