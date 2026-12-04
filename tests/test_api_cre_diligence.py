"""CRE diligence issue register acceptance tests."""
from __future__ import annotations

from decimal import Decimal

import pytest

from cyrenza.models import (
    DealDiligenceIssueRow,
    DealDocumentRow,
    DealVarianceRow,
    LeaseRecordRow,
    RentRollEntryRow,
    VaultFileRow,
)
from tests.conftest import auth_headers


async def _create_deal(test_client) -> str:
    response = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Diligence Test Acquisition",
            "deal_type": "acquisition",
            "subject_label": "Diligence test opportunity",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["deal"]["deal_id"]


@pytest.mark.asyncio
async def test_manual_diligence_issue_lifecycle(test_client) -> None:
    deal_id = await _create_deal(test_client)
    created = await test_client.post(
        f"/v1/deals/{deal_id}/diligence/issues",
        headers=auth_headers(),
        json={
            "title": "Environmental report identifies recognized condition",
            "category": "environmental",
            "severity": "high",
            "description": "The Phase I report identifies a former fuel tank.",
            "impact": "Potential remediation cost and closing delay.",
            "recommendation": "Complete Phase II testing before committee.",
            "evidence": [
                {"type": "vault_file", "file_id": "phase-i", "page": 34},
            ],
            "owner_user_id": "test-user-123",
        },
    )
    assert created.status_code == 201, created.text
    issue = created.json()["issue"]
    assert issue["status"] == "open"
    assert issue["severity"] == "high"
    assert issue["capabilities"]["can_accept_risk"] is True

    listed = await test_client.get(
        f"/v1/deals/{deal_id}/diligence/issues",
        headers=auth_headers(),
    )
    assert listed.status_code == 200
    assert listed.json()["count"] == 1
    assert listed.json()["total"] == 1
    assert listed.json()["has_more"] is False

    from cyrenza.models import UserRow, WorkspaceMemberRow

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        session.add_all([
            UserRow(
                id="diligence-editor",
                tenant_id="test-tenant-456",
                email="diligence-editor@cyrenza.test",
                role="user",
                status="active",
                email_verified=True,
            ),
            WorkspaceMemberRow(
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                user_id="diligence-editor",
                role="editor",
            ),
        ])
        await session.commit()

    forbidden_acceptance = await test_client.patch(
        f"/v1/deals/{deal_id}/diligence/issues/{issue['issue_id']}",
        headers=auth_headers(user_id="diligence-editor", role="user"),
        json={
            "status": "accepted_risk",
            "resolution": "Committee accepts the quantified remediation risk.",
        },
    )
    assert forbidden_acceptance.status_code == 403

    accepted = await test_client.patch(
        f"/v1/deals/{deal_id}/diligence/issues/{issue['issue_id']}",
        headers=auth_headers(),
        json={
            "status": "accepted_risk",
            "resolution": (
                "Investment Committee accepts the quantified remediation risk."
            ),
        },
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["issue"]["status"] == "accepted_risk"
    assert accepted.json()["issue"]["capabilities"]["can_reopen"] is True

    reopened = await test_client.patch(
        f"/v1/deals/{deal_id}/diligence/issues/{issue['issue_id']}",
        headers=auth_headers(),
        json={"status": "open"},
    )
    assert reopened.status_code == 200

    unresolved = await test_client.patch(
        f"/v1/deals/{deal_id}/diligence/issues/{issue['issue_id']}",
        headers=auth_headers(),
        json={"status": "resolved"},
    )
    assert unresolved.status_code == 400

    resolved = await test_client.patch(
        f"/v1/deals/{deal_id}/diligence/issues/{issue['issue_id']}",
        headers=auth_headers(),
        json={
            "status": "resolved",
            "resolution": "Phase II found no actionable contamination.",
        },
    )
    assert resolved.status_code == 200
    assert resolved.json()["issue"]["resolved_by_user_id"] == "test-user-123"


@pytest.mark.asyncio
async def test_material_variance_promotes_to_diligence_issue(test_client) -> None:
    deal_id = await _create_deal(test_client)
    created_work = await test_client.post(
        "/v1/professional-work",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "deal_context_id": deal_id,
            "assignment_type": "acquisition_analysis",
            "title": "Diligence ownership test",
            "purpose": "Keep generated findings inside the Work that requested reconciliation.",
            "subjects": [{"subject_type": "deal", "subject_id": deal_id, "role": "primary"}],
            "expected_outputs": ["material diligence findings"],
            "responsibility_manifest": {
                "cyrenza_produces": ["source-connected diligence findings"],
                "client_provides": ["complete Deal evidence"],
                "client_retains": ["professional judgment and final authority"],
            },
            "owner_user_id": "test-user-123",
        },
    )
    assert created_work.status_code == 201, created_work.text
    professional_work_id = created_work.json()["professional_work"]["professional_work_id"]
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        lease_file = VaultFileRow(
            id="lease-evidence-file",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="executed-lease.pdf",
            storage_path="test/executed-lease.pdf",
            document_type="pdf",
            content_type="application/pdf",
            size_bytes=100,
            status="ready",
            owner_id="test-user-123",
        )
        rent_file = VaultFileRow(
            id="rent-evidence-file",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="rent-roll.xlsx",
            storage_path="test/rent-roll.xlsx",
            document_type="xlsx",
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            size_bytes=100,
            status="ready",
            owner_id="test-user-123",
        )
        lease_document = DealDocumentRow(
            id="lease-evidence-document",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal_id,
            vault_file_id=lease_file.id,
            document_kind="lease",
            extraction_status="extracted",
        )
        rent_document = DealDocumentRow(
            id="rent-evidence-document",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal_id,
            vault_file_id=rent_file.id,
            document_kind="rent_roll",
            extraction_status="extracted",
        )
        session.add_all([lease_file, rent_file, lease_document, rent_document])
        session.add_all([
            LeaseRecordRow(
                id="lease-evidence-record",
                tenant_id="test-tenant-456",
                deal_id=deal_id,
                deal_document_id=lease_document.id,
                record_key="suite-210",
                record_type="lease",
                tenant_name="Anchor Tenant",
                source_locator={"page": 14, "table": 1, "normalized_row": 2},
            ),
            RentRollEntryRow(
                id="rent-evidence-record",
                tenant_id="test-tenant-456",
                deal_id=deal_id,
                deal_document_id=rent_document.id,
                record_key="suite-210",
                tenant_name="Anchor Tenant",
                occupancy_status="occupied",
                source_locator={"sheet": "Rent Roll", "normalized_row": 12},
            ),
        ])
        session.add(DealVarianceRow(
            id="material-variance",
            tenant_id="test-tenant-456",
            deal_id=deal_id,
            category="lease_vs_rent_roll",
            canonical_key="suite-210:base_rent_monthly",
            left_label="Executed lease",
            right_label="Rent roll",
            left_value={
                "value": "125000",
                "lease_record_id": "lease-evidence-record",
            },
            right_value={
                "value": "100000",
                "rent_roll_entry_id": "rent-evidence-record",
            },
            financial_impact=Decimal("300000"),
            currency="ZAR",
            materiality="material",
            status="open",
        ))
        await session.commit()

    synced = await test_client.post(
        f"/v1/deals/{deal_id}/diligence/issues/sync",
        headers=auth_headers(),
        params={"professional_work_id": professional_work_id},
    )
    assert synced.status_code == 200
    assert synced.json()["changed"] == 1

    listed = await test_client.get(
        f"/v1/deals/{deal_id}/diligence/issues",
        headers=auth_headers(),
    )
    issue = listed.json()["issues"][0]
    async with factory() as session:
        issue_row = await session.get(DealDiligenceIssueRow, issue["issue_id"])
        assert issue_row is not None
        assert issue_row.professional_work_id == professional_work_id
    assert issue["source_variance_id"] == "material-variance"
    assert issue["category"] == "financial_reconciliation"
    assert issue["severity"] == "high"
    assert issue["description"] == (
        "Executed lease reports 125000; Rent roll reports 100000."
    )
    assert issue["evidence"][0]["financial_impact"] == "300000.000000"
    assert issue["evidence"][0]["left_value"]["lease_record_id"] == (
        "lease-evidence-record"
    )
    assert issue["evidence"][1]["type"] == "source_record"
    assert issue["evidence"][1]["side"] == "left"
    assert issue["evidence"][1]["record_type"] == "lease"
    assert issue["evidence"][1]["record_id"] == "lease-evidence-record"
    assert issue["evidence"][1]["deal_document_id"] == "lease-evidence-document"
    assert issue["evidence"][1]["vault_file_id"] == "lease-evidence-file"
    assert issue["evidence"][1]["filename"] == "executed-lease.pdf"
    assert issue["evidence"][1]["document_kind"] == "lease"
    assert issue["evidence"][1]["source_locator"] == {
        "page": 14, "table": 1, "normalized_row": 2,
    }
    assert issue["evidence"][2]["vault_file_id"] == "rent-evidence-file"
    assert issue["evidence"][2]["source_locator"] == {
        "sheet": "Rent Roll", "normalized_row": 12,
    }

    issue_id = issue["issue_id"]
    async with factory() as session:
        variance = await session.get(DealVarianceRow, "material-variance")
        variance.left_value = {
            "value": "150000",
            "lease_record_id": "lease-evidence-record",
        }
        variance.financial_impact = Decimal("600000")
        await session.commit()

    refreshed = await test_client.post(
        f"/v1/deals/{deal_id}/diligence/issues/sync",
        headers=auth_headers(),
    )
    assert refreshed.status_code == 200
    assert refreshed.json()["changed"] == 1
    listed = await test_client.get(
        f"/v1/deals/{deal_id}/diligence/issues",
        headers=auth_headers(),
    )
    issue = listed.json()["issues"][0]
    assert issue["issue_id"] == issue_id
    assert "150000" in issue["description"]
    assert "600000.000000" in issue["impact"]

    async with factory() as session:
        variance = await session.get(DealVarianceRow, "material-variance")
        variance.materiality = "review"
        await session.commit()
    demoted = await test_client.post(
        f"/v1/deals/{deal_id}/diligence/issues/sync",
        headers=auth_headers(),
    )
    assert demoted.status_code == 200
    listed = await test_client.get(
        f"/v1/deals/{deal_id}/diligence/issues?status=dismissed",
        headers=auth_headers(),
    )
    assert listed.json()["issues"][0]["resolution"] == (
        "Linked variance is no longer material after reconciliation."
    )

    async with factory() as session:
        variance = await session.get(DealVarianceRow, "material-variance")
        variance.materiality = "material"
        await session.commit()
    reopened = await test_client.post(
        f"/v1/deals/{deal_id}/diligence/issues/sync",
        headers=auth_headers(),
    )
    assert reopened.status_code == 200
    listed = await test_client.get(
        f"/v1/deals/{deal_id}/diligence/issues?status=open",
        headers=auth_headers(),
    )
    assert listed.json()["issues"][0]["issue_id"] == issue_id
    assert listed.json()["issues"][0]["resolution"] is None
