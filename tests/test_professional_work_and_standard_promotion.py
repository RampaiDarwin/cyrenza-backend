"""Acceptance tests for corrected Deal composition and governed firm learning."""

from __future__ import annotations

import pytest

from cyrenza.assistant.instructions import _validate_tabular_context
from cyrenza.auth.middleware import AuthContext
from cyrenza.models import AssistantTabularContext, ChatRequest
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
async def test_multi_property_deal_uses_one_authority_and_one_tabular_identity(test_client):
    from unittest.mock import AsyncMock

    from cyrenza.tools.base import ToolContext
    from cyrenza.tools.review_tools import TabularOperationsTool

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
                second["property_id"],
                third["property_id"],
            ],
            "currency": "ZAR",
        },
    )
    assert created.status_code == 201, created.text
    deal_id = created.json()["deal"]["deal_id"]
    assert [row["property_id"] for row in created.json()["properties"]] == [
        first["property_id"],
        second["property_id"],
        third["property_id"],
    ]

    work = await test_client.post(
        "/v1/professional-work",
        headers=headers,
        json={
            "workspace_id": "test-ws-001",
            "deal_context_id": deal_id,
            "assignment_type": "lease_review",
            "subjects": [
                {"subject_type": "property", "subject_id": first["property_id"], "role": "primary"},
                {"subject_type": "property", "subject_id": second["property_id"], "role": "supporting"},
                {"subject_type": "property", "subject_id": third["property_id"], "role": "supporting"},
            ],
            "title": "Three-Property Current-Effective Lease Review",
            "purpose": "Establish current-effective lease terms across the three acquisition assets.",
            "expected_outputs": ["source-connected lease schedule"],
            "responsibility_manifest": {
                "cyrenza_produces": ["source-connected lease review"],
                "client_provides": ["complete lease evidence"],
                "client_retains": ["professional judgment and final authority"],
            },
            "owner_user_id": "test-user-123",
            "reviewer_user_id": "test-user-123",
            "attention_reason": "Two amendment chains require confirmation.",
            "next_action": "Confirm the controlling renewal provisions.",
        },
    )
    assert work.status_code == 201, work.text
    authority_work = work.json()["professional_work"]
    work_id = authority_work["professional_work_id"]
    assert authority_work["deal_context_id"] == deal_id
    assert len(authority_work["subjects"]) == 3

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        tabular = await TabularOperationsTool().safe_execute(
            {
                "action": "create",
                "title": "Current-Effective Lease Schedule",
                "purpose": "Review base leases and amendments across the Deal.",
                "row_subject_type": "tenant",
                "columns": [{
                    "key": "tenant",
                    "label": "Tenant",
                    "mode": "manual",
                    "data_type": "text",
                }],
            },
            ToolContext(
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                user_id="test-user-123",
                db=session,
                redis=AsyncMock(),
                tenant_role="admin",
                deal_id=deal_id,
                professional_work_id=work_id,
            ),
        )
        assert tabular.is_error is False, tabular.error_message
        tabular_id = tabular.data["tabular_id"]

    grid = await test_client.get(f"/v1/tabular/{tabular_id}/grid", headers=headers)
    assert grid.status_code == 200, grid.text
    assert grid.json()["tabular"]["title"] == "Current-Effective Lease Schedule"

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as context_session:
        request = ChatRequest(
            workspace_id="test-ws-001",
            message="Review the remaining lease exceptions.",
            deal_id=deal_id,
            tabular_context=AssistantTabularContext(tabular_id=tabular_id),
        )
        await _validate_tabular_context(
            request,
            AuthContext(
                user_id="test-user-123",
                tenant_id="test-tenant-456",
                role="admin",
            ),
            context_session,
        )
        assert request._execution_context is not None
        assert request._execution_context.professional_work_id == work_id
        assert request._execution_context.component_id == tabular_id

    deal = await test_client.get(f"/v1/deals/{deal_id}", headers=headers)
    assert deal.status_code == 200, deal.text
    assert len(deal.json()["properties"]) == 3
    assert "professional_work" not in deal.json()

    promote_primary = await test_client.patch(
        f"/v1/deals/{deal_id}/properties/{second['property_id']}",
        headers=headers,
        json={"is_primary": True},
    )
    assert promote_primary.status_code == 200, promote_primary.text
    assert (
        await test_client.delete(
            f"/v1/deals/{deal_id}/properties/{first['property_id']}",
            headers=headers,
        )
    ).status_code == 204
    assert (
        await test_client.delete(
            f"/v1/deals/{deal_id}/properties/{second['property_id']}",
            headers=headers,
        )
    ).status_code == 409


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
        session.add(
            FirmIntelligenceRecordRow(
                id="decision-precedent-standard-candidate",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                record_type="decision",
                title="Approved logistics acquisition",
                summary="Committee approved the acquisition subject to lease-chain confirmation.",
                content={"decision": "approved", "conditions": ["Confirm all amendments"]},
                source_links={"decision_package_id": "decision-package-example"},
                created_by_user_id="test-user-123",
            )
        )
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
        "/v1/firm-intelligence/standards",
        headers=headers,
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
        "/v1/firm-intelligence/standards",
        headers=headers,
    )
    assert active_standards.json()["total"] == 1
    assert active_standards.json()["standards"][0]["rule_count"] == 1
