"""Conversation working material becomes Deal work only by explicit action."""

from __future__ import annotations

import pytest

from tests.conftest import auth_headers


async def _seed_working_material(test_client) -> tuple[str, str]:
    from cyrenza.models import ArtifactRow, DealRow

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        deal = DealRow(
            id="deal-working-material",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Northbank Logistics Acquisition",
            deal_type="acquisition",
            stage="screening",
            currency="USD",
            created_by_user_id="test-user-123",
        )
        artifact = ArtifactRow(
            id="artifact-working-material",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            conversation_id=None,
            deal_id=None,
            title="Northbank screening note",
            format="docx",
            artifact_type="cre_investment_memo",
            storage_path="artifacts/northbank-screening-note.docx",
            metadata_={
                "material_state": "conversation_working_material",
                "authoritative_deal_work": False,
            },
            size_bytes=1024,
            version=1,
            is_latest=True,
        )
        session.add_all([deal, artifact])
        await session.commit()
    return artifact.id, deal.id


@pytest.mark.asyncio
async def test_user_promotes_working_material_into_governed_deal_work(test_client):
    artifact_id, deal_id = await _seed_working_material(test_client)
    payload = {
        "deal_id": deal_id,
        "instruction": "Revise this into the screening memorandum using admitted Deal evidence.",
    }

    response = await test_client.post(
        f"/v1/artifacts/{artifact_id}/continue-as-professional-work",
        headers=auth_headers(),
        json=payload,
    )
    assert response.status_code == 200, response.text
    promoted = response.json()
    assert promoted["deal_id"] == deal_id
    assert promoted["already_promoted"] is False

    work_response = await test_client.get(
        f"/v1/deals/{deal_id}/professional-work/{promoted['professional_work_id']}",
        headers=auth_headers(),
    )
    assert work_response.status_code == 200, work_response.text
    work = work_response.json()["professional_work"]
    assert work["status"] == "in_progress"
    assert work["assignment_type"] == "other_cre_work"
    assert work["purpose"] == payload["instruction"]
    assert any(
        component["component_id"] == promoted["deliverable_id"]
        for component in work["components"]
    )

    from cyrenza.models import ArtifactRow

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        artifact = await session.get(ArtifactRow, artifact_id)
        assert artifact is not None
        assert artifact.deal_id == deal_id
        assert artifact.metadata_["material_state"] == "authoritative_deal_work"
        assert artifact.metadata_["authoritative_deal_work"] is True

    repeated = await test_client.post(
        f"/v1/artifacts/{artifact_id}/continue-as-professional-work",
        headers=auth_headers(),
        json=payload,
    )
    assert repeated.status_code == 200, repeated.text
    assert repeated.json()["already_promoted"] is True
    assert repeated.json()["professional_work_id"] == promoted["professional_work_id"]


@pytest.mark.asyncio
async def test_authoritative_deal_artifact_cannot_be_promoted_again(test_client):
    artifact_id, deal_id = await _seed_working_material(test_client)

    from cyrenza.models import ArtifactRow

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        artifact = await session.get(ArtifactRow, artifact_id)
        assert artifact is not None
        artifact.deal_id = deal_id
        artifact.metadata_ = {
            **dict(artifact.metadata_ or {}),
            "material_state": "authoritative_deal_work",
            "authoritative_deal_work": True,
        }
        await session.commit()

    response = await test_client.post(
        f"/v1/artifacts/{artifact_id}/continue-as-professional-work",
        headers=auth_headers(),
        json={
            "deal_id": deal_id,
            "instruction": "Create another assignment from this output.",
        },
    )
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Only conversation working material can use this action"
    )
