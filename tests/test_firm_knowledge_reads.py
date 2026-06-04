"""User-facing firm-knowledge read endpoints (/v1/firm-knowledge/povs).

The endpoints expose only *live* (approved, non-superseded) firm POVs to
authenticated users in the tenant. Drafts + superseded rows stay
admin-only; cross-tenant rows are never visible.
"""

from __future__ import annotations

from datetime import datetime, timezone, timedelta

from tests.conftest import auth_headers
from cyrenza.models import FirmKnowledgePOVRow

TENANT = "test-tenant-456"


async def _seed_povs(test_client) -> None:
    factory = test_client._transport.app.state.session_factory_test
    now = datetime.now(timezone.utc)
    async with factory() as s:
        s.add(
            FirmKnowledgePOVRow(
                id="pov-live",
                tenant_id=TENANT,
                industry="finance",
                topic="leverage_tolerance",
                pov_text="The firm underwrites LBOs to a 5.5x net-debt/EBITDA ceiling.",
                supporting_artifact_ids=[],
                confidence=0.82,
                generated_at=now - timedelta(days=2),
                approved_at=now - timedelta(days=1),
                approved_by="test-user-123",
            )
        )
        # Draft — approved_at is NULL → must never surface to users.
        s.add(
            FirmKnowledgePOVRow(
                id="pov-draft",
                tenant_id=TENANT,
                industry="legal",
                topic="indemnification_caps",
                pov_text="Draft position pending admin review.",
                supporting_artifact_ids=[],
                confidence=0.5,
                generated_at=now,
            )
        )
        # Superseded — superseded_at set → must never surface to users.
        s.add(
            FirmKnowledgePOVRow(
                id="pov-super",
                tenant_id=TENANT,
                industry="finance",
                topic="credit_spreads",
                pov_text="Superseded older stance.",
                supporting_artifact_ids=[],
                confidence=0.6,
                generated_at=now - timedelta(days=30),
                approved_at=now - timedelta(days=29),
                approved_by="test-user-123",
                superseded_at=now - timedelta(days=1),
            )
        )
        await s.commit()


async def test_list_returns_only_live_povs(test_client):
    await _seed_povs(test_client)
    resp = await test_client.get("/v1/firm-knowledge/povs", headers=auth_headers())
    assert resp.status_code == 200
    ids = {p["id"] for p in resp.json()}
    assert ids == {"pov-live"}, "draft + superseded must be excluded from user reads"


async def test_detail_returns_live_pov(test_client):
    await _seed_povs(test_client)
    resp = await test_client.get("/v1/firm-knowledge/povs/pov-live", headers=auth_headers())
    assert resp.status_code == 200
    body = resp.json()
    assert body["topic"] == "leverage_tolerance"
    assert body["industry"] == "finance"
    assert body["supporting_artifacts"] == []
    assert body["supporting_artifact_count"] == 0


async def test_detail_404_for_draft(test_client):
    await _seed_povs(test_client)
    resp = await test_client.get("/v1/firm-knowledge/povs/pov-draft", headers=auth_headers())
    assert resp.status_code == 404


async def test_detail_404_for_superseded(test_client):
    await _seed_povs(test_client)
    resp = await test_client.get("/v1/firm-knowledge/povs/pov-super", headers=auth_headers())
    assert resp.status_code == 404


async def test_tenant_isolation(test_client):
    await _seed_povs(test_client)
    # A different tenant's user sees none of test-tenant-456's POVs.
    resp = await test_client.get(
        "/v1/firm-knowledge/povs", headers=auth_headers(tenant_id="other-tenant-789")
    )
    assert resp.status_code == 200
    assert resp.json() == []


async def test_industry_filter(test_client):
    await _seed_povs(test_client)
    finance = await test_client.get(
        "/v1/firm-knowledge/povs?industry=finance", headers=auth_headers()
    )
    assert {p["id"] for p in finance.json()} == {"pov-live"}
    # The only legal row is a draft → filtered out.
    legal = await test_client.get(
        "/v1/firm-knowledge/povs?industry=legal", headers=auth_headers()
    )
    assert legal.json() == []


async def test_requires_auth(test_client):
    resp = await test_client.get("/v1/firm-knowledge/povs")
    assert resp.status_code in (401, 403)
