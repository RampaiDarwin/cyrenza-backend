"""Acceptance tests for corrected Deal composition and governed firm learning."""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from cyrenza.auth.middleware import AuthContext
from cyrenza.models import ChatRequest, ProfessionalWorkContext
from cyrenza.routers.chat import _validate_professional_context
from tests.conftest import auth_headers


async def _property(test_client, name: str, code: str) -> dict:
    response = await test_client.post(
        "/v1/properties",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": name,
            "property_code": code,
            "asset_class": "industrial",
            "city": "Johannesburg",
            "country_code": "ZA",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["property"]


@pytest.mark.asyncio
async def test_multi_property_deal_and_first_class_professional_work(test_client):
    first = await _property(test_client, "North Logistics", "NORTH-LOG")
    second = await _property(test_client, "South Logistics", "SOUTH-LOG")
    third = await _property(test_client, "East Logistics", "EAST-LOG")
    headers = auth_headers()

    created = await test_client.post(
        "/v1/deals",
        headers=headers,
        json={
            "workspace_id": "test-ws-001",
            "name": "Three-Asset Logistics Acquisition",
            "deal_type": "acquisition",
            "property_id": first["property_id"],
            "additional_property_ids": [
                second["property_id"], third["property_id"],
            ],
            "currency": "ZAR",
        },
    )
    assert created.status_code == 201, created.text
    deal_id = created.json()["deal"]["deal_id"]
    assert [row["property_id"] for row in created.json()["properties"]] == [
        first["property_id"], second["property_id"], third["property_id"],
    ]

    properties = await test_client.get(
        f"/v1/deals/{deal_id}/properties", headers=headers,
    )
    assert properties.status_code == 200, properties.text
    assert properties.json()["subject_scope"] == "multi_property"
    assert properties.json()["primary_property_id"] == first["property_id"]

    work = await test_client.post(
        f"/v1/deals/{deal_id}/professional-work",
        headers=headers,
        json={
            "assignment_type": "lease_review",
            "subject_type": "property_group",
            "subjects": [
                {"subject_type": "property", "subject_id": first["property_id"], "role": "primary"},
                {"subject_type": "property", "subject_id": second["property_id"], "role": "supporting"},
                {"subject_type": "property", "subject_id": third["property_id"], "role": "supporting"},
            ],
            "title": "Three-Property Current-Effective Lease Review",
            "purpose": "Establish current-effective lease terms across the three acquisition assets.",
            "expected_outputs": ["saved_tabular_review", "lease_exception_schedule"],
            "owner_user_id": "test-user-123",
            "reviewer_user_id": "test-user-123",
            "attention_reason": "Two amendment chains require confirmation.",
            "next_action": "Confirm the controlling renewal provisions.",
        },
    )
    assert work.status_code == 201, work.text
    work_id = work.json()["professional_work"]["professional_work_id"]
    assert work.json()["professional_work"]["natural_surface"] == "tabular"
    assert len(work.json()["professional_work"]["subjects"]) == 3
    assert work.json()["professional_work"]["needs_attention"] is True
    assert work.json()["professional_work"]["action_required_by_user_id"] == (
        "test-user-123"
    )

    tabular = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews",
        headers=headers,
        json={
            "workspace_id": "test-ws-001",
            "title": "Current-Effective Lease Schedule",
            "purpose": "Review base leases and amendments across the Deal.",
            "row_subject_type": "tenant",
            "professional_work_id": work_id,
        },
    )
    assert tabular.status_code == 201, tabular.text
    assert tabular.json()["professional_work_id"] == work_id
    review_id = tabular.json()["id"]

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as context_session:
        request = ChatRequest(
            workspace_id="test-ws-001",
            message="Review the remaining lease exceptions.",
            deal_id=deal_id,
            professional_context=ProfessionalWorkContext(
                professional_work_id=work_id,
                surface="tabular",
                component_id=review_id,
            ),
        )
        await _validate_professional_context(
            request,
            AuthContext(
                user_id="test-user-123",
                tenant_id="test-tenant-456",
                role="admin",
            ),
            context_session,
        )
        invalid = request.model_copy(update={
            "professional_context": ProfessionalWorkContext(
                professional_work_id=work_id,
                surface="analysis",
            ),
        })
        with pytest.raises(HTTPException) as exc_info:
            await _validate_professional_context(
                invalid,
                AuthContext(
                    user_id="test-user-123",
                    tenant_id="test-tenant-456",
                    role="admin",
                ),
                context_session,
            )
        assert exc_info.value.status_code == 409

    detail = await test_client.get(
        f"/v1/deals/{deal_id}/professional-work/{work_id}", headers=headers,
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["professional_work"]["component_counts"] == {
        "tabular_review": 1,
    }
    assert detail.json()["professional_work"]["status"] == "in_progress"
    assert detail.json()["professional_work"]["version"] == 2

    updated = await test_client.patch(
        f"/v1/deals/{deal_id}/professional-work/{work_id}",
        headers=headers,
        json={
            "expected_version": 2,
            "change_summary": "Submit the agreed lease review.",
            "status": "in_review",
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["professional_work"]["version"] == 3
    assert updated.json()["professional_work"]["capabilities"]["can_review"] is True
    assert updated.json()["professional_work"]["next_action"] == (
        "Confirm the controlling renewal provisions."
    )
    revisions = await test_client.get(
        f"/v1/deals/{deal_id}/professional-work/{work_id}/revisions",
        headers=headers,
    )
    assert [row["version"] for row in revisions.json()] == [3, 2, 1]

    deal = await test_client.get(f"/v1/deals/{deal_id}", headers=headers)
    assert deal.status_code == 200, deal.text
    assert len(deal.json()["properties"]) == 3
    brief_work = deal.json()["brief"]["professional_work"]
    assert len(brief_work) == 1
    assert brief_work[0]["professional_work_id"] == work_id
    assert brief_work[0]["assignment_type"] == "lease_review"
    assert deal.json()["brief"]["decision_gates"] == []

    promote_primary = await test_client.patch(
        f"/v1/deals/{deal_id}/properties/{second['property_id']}",
        headers=headers,
        json={"is_primary": True},
    )
    assert promote_primary.status_code == 200, promote_primary.text
    remove_old_primary = await test_client.delete(
        f"/v1/deals/{deal_id}/properties/{first['property_id']}", headers=headers,
    )
    assert remove_old_primary.status_code == 204, remove_old_primary.text
    cannot_remove_current_primary = await test_client.delete(
        f"/v1/deals/{deal_id}/properties/{second['property_id']}", headers=headers,
    )
    assert cannot_remove_current_primary.status_code == 409


@pytest.mark.asyncio
async def test_learning_requires_review_and_only_promotes_to_draft_standard(test_client):
    from cyrenza.models import FirmIntelligenceRecordRow, ProductionLearningEventRow

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        event = ProductionLearningEventRow(
            id="learning-standard-candidate",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            event_type="professional_correction",
            source_object_type="production_correction",
            source_object_id="correction-anchor-lease",
            payload={
                "finding": "Lease amendments were missing from the initial source set",
                "prevention_candidate": "Require complete lease amendment chains",
            },
            source_links={"deal_document_ids": ["lease-base", "lease-amendment"]},
            created_by_user_id="test-user-123",
        )
        session.add(event)
        session.add(FirmIntelligenceRecordRow(
            id="decision-precedent-standard-candidate",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            record_type="decision",
            title="Approved logistics acquisition",
            summary="Committee approved the acquisition subject to lease-chain confirmation.",
            content={"decision": "approved", "conditions": ["Confirm all amendments"]},
            source_links={"decision_package_id": "decision-package-example"},
            created_by_user_id="test-user-123",
        ))
        await session.commit()

    headers = auth_headers()
    precedent_candidate = await test_client.post(
        "/v1/firm-intelligence/standard-candidates",
        headers=headers,
        json={
            "workspace_id": "test-ws-001",
            "source_type": "deal_precedent",
            "source_object_id": "decision-precedent-standard-candidate",
            "title": "Candidate lease-chain condition",
            "rationale": "An approved Deal condition should be considered deliberately, not copied into policy.",
            "proposed_scope": {"deal_types": ["acquisition"]},
            "proposed_rule": {
                "rule_code": "LEASE-EVID-PRECEDENT",
                "category": "lease_evidence",
                "rule_type": "required_evidence",
                "severity": "warning",
                "title": "Lease amendment evidence",
                "description": "Require the lease amendments used for current-effective review.",
                "definition": {"document_kinds": ["lease_amendment"], "minimum_each": 1},
                "failure_message": "Lease amendment evidence is incomplete.",
            },
        },
    )
    assert precedent_candidate.status_code == 201, precedent_candidate.text
    assert precedent_candidate.json()["candidate"]["source_snapshot"]["record_type"] == "decision"

    policy_set = await test_client.post(
        "/v1/workspaces/test-ws-001/firm-policy-sets",
        headers=headers,
        json={
            "name": "Lease Evidence Standard",
            "description": "Governed lease-chain evidence requirements.",
        },
    )
    assert policy_set.status_code == 201, policy_set.text
    policy_set_id = policy_set.json()["policy_set_id"]

    proposed = await test_client.post(
        "/v1/firm-intelligence/standard-candidates",
        headers=headers,
        json={
            "workspace_id": "test-ws-001",
            "source_type": "production_learning",
            "source_object_id": "learning-standard-candidate",
            "title": "Complete lease amendment chain",
            "rationale": "A prior professional correction showed that missing amendments can change current-effective terms.",
            "proposed_scope": {
                "deal_types": ["acquisition"],
                "asset_classes": ["office", "retail", "industrial", "logistics"],
            },
            "proposed_rule": {
                "rule_code": "LEASE-EVID-001",
                "category": "lease_evidence",
                "rule_type": "required_evidence",
                "severity": "blocking",
                "title": "Complete lease evidence",
                "description": "Require the lease and amendment evidence used for current-effective review.",
                "definition": {
                    "document_kinds": ["lease", "lease_amendment"],
                    "minimum_each": 1,
                },
                "failure_message": "Lease and amendment evidence is incomplete.",
                "exception_permitted": False,
                "position": 0,
            },
        },
    )
    assert proposed.status_code == 201, proposed.text
    candidate_id = proposed.json()["candidate"]["candidate_id"]
    assert proposed.json()["candidate"]["status"] == "proposed"

    cannot_promote = await test_client.post(
        f"/v1/firm-intelligence/standard-candidates/{candidate_id}/promote",
        headers=headers,
        json={
            "policy_set_id": policy_set_id,
            "change_summary": "Promote lease evidence learning into the Standard.",
        },
    )
    assert cannot_promote.status_code == 409

    approved = await test_client.post(
        f"/v1/firm-intelligence/standard-candidates/{candidate_id}/decision",
        headers=headers,
        json={
            "decision": "approved",
            "note": "The evidence requirement is supported and should enter controlled drafting.",
        },
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["candidate"]["status"] == "approved"

    promoted = await test_client.post(
        f"/v1/firm-intelligence/standard-candidates/{candidate_id}/promote",
        headers=headers,
        json={
            "policy_set_id": policy_set_id,
            "change_summary": "Add the approved lease-chain evidence requirement.",
        },
    )
    assert promoted.status_code == 200, promoted.text
    assert promoted.json()["candidate"]["status"] == "promoted"
    assert promoted.json()["draft_version"]["status"] == "draft"
    version_id = promoted.json()["draft_version"]["policy_version_id"]

    active_standards = await test_client.get(
        "/v1/firm-intelligence/standards", headers=headers,
    )
    assert active_standards.status_code == 200, active_standards.text
    assert active_standards.json()["total"] == 0

    activated = await test_client.post(
        f"/v1/workspaces/test-ws-001/firm-policy-sets/{policy_set_id}/versions/{version_id}/activate",
        headers=headers,
        json={},
    )
    assert activated.status_code == 200, activated.text
    active_standards = await test_client.get(
        "/v1/firm-intelligence/standards", headers=headers,
    )
    assert active_standards.json()["total"] == 1
    assert active_standards.json()["standards"][0]["rule_count"] == 1
