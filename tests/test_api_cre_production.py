"""Acceptance tests for governed CRE professional production."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from tests.conftest import auth_headers


async def _seed_deal_evidence_and_output(test_client) -> tuple[str, str]:
    from cyrenza.models import (
        ArtifactRow,
        DealDocumentRow,
        DealRow,
        PropertyRow,
        VaultFileRow,
    )

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        property_row = PropertyRow(
            id="property-production-api",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Atlantic Quarter",
            asset_class="retail",
            city="Cape Town",
            country_code="ZA",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        deal = DealRow(
            id="deal-production-api",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=property_row.id,
            name="Atlantic Quarter Acquisition",
            deal_type="acquisition",
            stage="underwriting",
            currency="ZAR",
            target_price=480_000_000,
            created_by_user_id="test-user-123",
        )
        vault_file = VaultFileRow(
            id="file-production-rent-roll",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="Atlantic Quarter Rent Roll.xlsx",
            document_type="xlsx",
            size_bytes=1024,
            storage_path="vault/atlantic-quarter-rent-roll.xlsx",
            content_hash="a" * 64,
            status="ready",
            security_status="clean",
            owner_id="test-user-123",
            indexing_status="indexed",
            version=1,
            is_latest=True,
        )
        document = DealDocumentRow(
            id="document-production-rent-roll",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            vault_file_id=vault_file.id,
            document_kind="rent_roll",
            as_of_date=date(2026, 6, 30),
            extraction_status="completed",
            review_status="approved",
            is_primary=True,
            linked_by_user_id="test-user-123",
        )
        artifact = ArtifactRow(
            id="artifact-production-underwriting",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            title="Atlantic Quarter Underwriting Model",
            format="xlsx",
            artifact_type="underwriting_model",
            storage_path="artifacts/atlantic-quarter-underwriting.xlsx",
            size_bytes=4096,
            version=1,
            is_latest=True,
        )
        session.add_all([property_row, deal, vault_file, document, artifact])
        await session.commit()
    return deal.id, artifact.id


@pytest.mark.asyncio
async def test_professional_production_review_acceptance_and_metrics(test_client):
    deal_id, artifact_id = await _seed_deal_evidence_and_output(test_client)
    headers = auth_headers()

    for party, role, cost in [
        ("cyrenza", "CRE Analyst", "1000.00"),
        ("customer", "Acquisitions Director", "1800.00"),
    ]:
        response = await test_client.post(
            "/v1/workspaces/test-ws-001/production-cost-rates",
            headers=headers,
            json={
                "reviewer_party": party,
                "role_name": role,
                "hourly_cost": cost,
                "currency": "ZAR",
                "effective_from": "2026-01-01",
            },
        )
        assert response.status_code == 201, response.text

    created = await test_client.post(
        f"/v1/deals/{deal_id}/production-deliverables",
        headers=headers,
        json={
            "deliverable_type": "acquisition_underwriting",
            "title": "Atlantic Quarter Acquisition Underwriting",
            "scope": {
                "work": ["lease review", "NOI reconstruction", "underwriting"],
                "currency": "ZAR",
            },
            "exclusions": ["legal opinion", "environmental certification"],
            "responsibility_boundary": {
                "cyrenza": "produce and evidence the underwriting",
                "institution": "retain investment authority",
            },
            "source_cutoff_at": datetime.now(UTC).isoformat(),
            "responsible_user_id": "test-user-123",
        },
    )
    assert created.status_code == 201, created.text
    deliverable = created.json()
    deliverable_id = deliverable["deliverable_id"]
    professional_work_id = deliverable["professional_work_id"]
    assert professional_work_id
    assert deliverable["acceptance_requirements"] == [
        "source_integrity",
        "cre_structure",
        "calculation_integrity",
        "professional_judgment",
    ]

    produced = await test_client.post(
        f"/v1/deals/{deal_id}/production-deliverables/{deliverable_id}/versions",
        headers=headers,
        json={
            "artifact_id": artifact_id,
            "output_context": {"underwriting_run_id": "run-atlantic-quarter"},
            "production_metadata": {"engine": "acquisition-v1"},
        },
    )
    assert produced.status_code == 201, produced.text
    version = produced.json()
    version_id = version["deliverable_version_id"]
    assert version["version"] == 1
    assert version["source_snapshot"]["document_count"] == 1
    assert version["source_snapshot"]["documents"][0]["content_hash"] == "a" * 64
    assert version["output_snapshot"]["artifact"]["artifact_id"] == artifact_id
    work_in_review = await test_client.get(
        f"/v1/deals/{deal_id}/professional-work/{professional_work_id}",
        headers=headers,
    )
    assert work_in_review.json()["professional_work"]["status"] == "in_review"

    review = await test_client.post(
        f"/v1/deals/{deal_id}/production-deliverables/{deliverable_id}/versions/{version_id}/review-sessions",
        headers=headers,
        json={
            "reviewer_role": "CRE Analyst",
            "reviewer_party": "cyrenza",
            "review_layer": "analyst",
        },
    )
    assert review.status_code == 201, review.text
    review_id = review.json()["review_session_id"]
    assert review.json()["cost_rate_per_hour"] == "1000.0000"

    finding = await test_client.post(
        f"/v1/deals/{deal_id}/production-deliverables/{deliverable_id}/versions/{version_id}/findings",
        headers=headers,
        json={
            "severity": "t3",
            "category": "lease_chain",
            "title": "Anchor termination right omitted",
            "description": "Amendment 3 introduced a termination right in year three.",
            "affected_object_type": "lease",
            "affected_object_id": "anchor-lease",
            "source_links": {"vault_file_ids": ["file-production-rent-roll"]},
            "economic_impact": {"currency": "ZAR", "downside_value": 41_200_000},
            "detected_by": "cyrenza_reviewer",
            "root_cause": "amendment_supersession_failure",
            "preventability": "Require a complete controlling-provision chain.",
        },
    )
    assert finding.status_code == 201, finding.text
    finding_id = finding.json()["finding_id"]

    correction = await test_client.post(
        f"/v1/deals/{deal_id}/production-deliverables/{deliverable_id}/versions/{version_id}/corrections",
        headers=headers,
        json={
            "finding_id": finding_id,
            "target_type": "lease_review_cell",
            "target_id": "anchor-break-right",
            "previous_value": {"value": None},
            "corrected_value": {"value": "Year 3 termination right"},
            "reason": "Amendment 3 controls the current-effective provision.",
            "root_cause": "amendment_supersession_failure",
            "prevention_candidate": "Block lease review until amendment chain is complete.",
        },
    )
    assert correction.status_code == 201, correction.text

    blocked = await test_client.post(
        f"/v1/deals/{deal_id}/production-deliverables/{deliverable_id}/versions/{version_id}/acceptance",
        headers=headers,
        json={
            "decision": "accepted",
            "note": "Accept the completed acquisition underwriting.",
            "accepted_by_role": "Acquisitions Director",
        },
    )
    assert blocked.status_code == 409

    resolved = await test_client.post(
        f"/v1/deals/{deal_id}/production-deliverables/{deliverable_id}/versions/{version_id}/findings/{finding_id}/resolve",
        headers=headers,
        json={
            "status": "resolved",
            "resolution": "The lease review and downside case now include the termination right.",
        },
    )
    assert resolved.status_code == 200, resolved.text

    completed_review = await test_client.post(
        f"/v1/deals/{deal_id}/production-deliverables/{deliverable_id}/versions/{version_id}/review-sessions/{review_id}/action",
        headers=headers,
        json={
            "action": "complete",
            "result": "passed",
            "review_note": "Corrected lease-chain issue and rechecked downside outputs.",
        },
    )
    assert completed_review.status_code == 200, completed_review.text

    for evaluation_type in deliverable["acceptance_requirements"]:
        started = await test_client.post(
            f"/v1/deals/{deal_id}/production-deliverables/{deliverable_id}/versions/{version_id}/evaluations",
            headers=headers,
            json={
                "evaluation_type": evaluation_type,
                "evaluator_type": "deterministic" if evaluation_type != "professional_judgment" else "human",
                "evaluator_id": f"{evaluation_type}-v1",
            },
        )
        assert started.status_code == 201, started.text
        evaluation_id = started.json()["evaluation_id"]
        finished = await test_client.post(
            f"/v1/deals/{deal_id}/production-deliverables/{deliverable_id}/versions/{version_id}/evaluations/{evaluation_id}/complete",
            headers=headers,
            json={
                "status": "passed",
                "summary": f"{evaluation_type} passed after correction.",
                "metrics": {"checks": 12, "failed": 0},
            },
        )
        assert finished.status_code == 200, finished.text

    customer_review = await test_client.post(
        f"/v1/deals/{deal_id}/production-deliverables/{deliverable_id}/versions/{version_id}/review-sessions",
        headers=headers,
        json={
            "reviewer_role": "Acquisitions Director",
            "reviewer_party": "customer",
            "review_layer": "customer_acceptance",
        },
    )
    assert customer_review.status_code == 201, customer_review.text
    customer_review_id = customer_review.json()["review_session_id"]
    customer_complete = await test_client.post(
        f"/v1/deals/{deal_id}/production-deliverables/{deliverable_id}/versions/{version_id}/review-sessions/{customer_review_id}/action",
        headers=headers,
        json={"action": "complete", "result": "passed", "review_note": "Accepted."},
    )
    assert customer_complete.status_code == 200, customer_complete.text

    accepted = await test_client.post(
        f"/v1/deals/{deal_id}/production-deliverables/{deliverable_id}/versions/{version_id}/acceptance",
        headers=headers,
        json={
            "decision": "accepted",
            "note": "Accepted after the controlling lease provision was corrected.",
            "accepted_by_role": "Acquisitions Director",
        },
    )
    assert accepted.status_code == 201, accepted.text
    acceptance = accepted.json()
    assert acceptance["decision"] == "accepted"
    manifest = acceptance["responsibility_manifest"]
    assert manifest["source_snapshot"]["snapshot_hash"]
    assert manifest["manifest_hash"]
    assert manifest["acceptance"]["institution_retains_final_authority"] is True
    assert len(manifest["professional_reviews"]) == 2
    completed_work = await test_client.get(
        f"/v1/deals/{deal_id}/professional-work/{professional_work_id}",
        headers=headers,
    )
    assert completed_work.json()["professional_work"]["status"] == "completed"

    metrics = await test_client.get(
        f"/v1/deals/{deal_id}/production-deliverables/{deliverable_id}/versions/{version_id}/metrics",
        headers=headers,
    )
    assert metrics.status_code == 200, metrics.text
    assert metrics.json()["finding_counts"]["t3"] == 1
    assert metrics.json()["t3_t4_escape_count"] == 0
    assert {item["party"] for item in metrics.json()["costs"]} == {
        "cyrenza",
        "customer",
    }

    detail = await test_client.get(
        f"/v1/deals/{deal_id}/production-deliverables/{deliverable_id}/versions/{version_id}",
        headers=headers,
    )
    assert detail.status_code == 200, detail.text
    payload = detail.json()
    assert payload["version"]["status"] == "accepted"
    assert len(payload["evaluations"]) == 4
    assert len(payload["corrections"]) == 1
    assert payload["capabilities"]["can_accept"] is True
