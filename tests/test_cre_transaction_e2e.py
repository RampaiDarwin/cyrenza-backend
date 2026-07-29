"""One complete CRE acquisition flow across Vault, Deals, and Firm Intelligence."""
from __future__ import annotations

from datetime import date
from unittest.mock import AsyncMock

import pytest

from tests.conftest import auth_headers


@pytest.mark.asyncio
async def test_acquisition_from_documents_to_firm_intelligence(
    test_client, monkeypatch,
) -> None:
    from cyrenza.cre.lease_ingestion import ingest_lease_document
    from cyrenza.cre.operating_statement_ingestion import (
        ingest_operating_statement_document,
    )
    from cyrenza.cre.rent_roll_ingestion import ingest_rent_roll_document
    from cyrenza.models import (
        DealDocumentRow,
        DealRow,
        PropertyRow,
        VaultFileRow,
    )

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        property_row = PropertyRow(
            id="property-transaction-e2e",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Harbour Exchange",
            asset_class="office",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        deal = DealRow(
            id="deal-transaction-e2e",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=property_row.id,
            name="Harbour Exchange Acquisition",
            deal_type="acquisition",
            stage="due_diligence",
            currency="ZAR",
            target_price=30_000_000,
            created_by_user_id="test-user-123",
        )
        rent_file = VaultFileRow(
            id="file-transaction-rent",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="rent-roll.xlsx",
            document_type="xlsx",
            size_bytes=2048,
            storage_path="test/transaction-rent-roll.xlsx",
            status="ready",
            security_status="clean",
            owner_id="test-user-123",
        )
        statement_file = VaultFileRow(
            id="file-transaction-t12",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="t12.xlsx",
            document_type="xlsx",
            size_bytes=2048,
            storage_path="test/transaction-t12.xlsx",
            status="ready",
            security_status="clean",
            owner_id="test-user-123",
        )
        lease_file = VaultFileRow(
            id="file-transaction-lease",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="anchor-tenant-executed-lease.pdf",
            document_type="pdf",
            content_type="application/pdf",
            size_bytes=4096,
            storage_path="test/anchor-tenant-executed-lease.pdf",
            status="ready",
            security_status="clean",
            owner_id="test-user-123",
        )
        rent_document = DealDocumentRow(
            id="document-transaction-rent",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            vault_file_id=rent_file.id,
            document_kind="rent_roll",
            is_primary=True,
            linked_by_user_id="test-user-123",
        )
        statement_document = DealDocumentRow(
            id="document-transaction-t12",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            vault_file_id=statement_file.id,
            document_kind="operating_statement",
            as_of_date=date(2026, 6, 30),
            is_primary=True,
            linked_by_user_id="test-user-123",
        )
        lease_document = DealDocumentRow(
            id="document-transaction-lease",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            vault_file_id=lease_file.id,
            document_kind="lease",
            extraction_status="pending",
            linked_by_user_id="test-user-123",
        )
        session.add_all([
            property_row, deal, rent_file, statement_file, lease_file,
            rent_document, statement_document, lease_document,
        ])
        await session.commit()

    async def _read_tabular(*, storage_path, **_kwargs):
        if "rent-roll" in storage_path:
            return {
                "sheet": "Rent Roll",
                "normalized": {
                    "headers": [
                        "Suite", "Tenant Name", "GLA sqm", "Monthly Rent",
                        "Annual Rent", "Lease Expiry", "Status",
                    ],
                    "rows": [
                        ["100", "Anchor Tenant", "4500", "150000", "1800000", "31/05/2031", "Occupied"],
                        ["101", "Local Services", "2500", "75000", "900000", "30/06/2029", "Occupied"],
                        ["102", "VACANT", "1500", "0", "0", "", "Vacant"],
                    ],
                    "totals_check": [],
                    "notes": [],
                },
            }
        return {
            "headers": ["Harbour Exchange T-12", "", "", ""],
            "rows": [
                ["Account Name", "Jan 2026", "Feb 2026", "Total"],
                ["Base Rental Income", "1350000", "1350000", "2700000"],
                ["Other Income", "100000", "100000", "200000"],
                ["Municipal Rates", "-250000", "-250000", "-500000"],
                ["Insurance", "-50000", "-50000", "-100000"],
                ["Utilities", "-75000", "-75000", "-150000"],
                ["Repairs and Maintenance", "-100000", "-100000", "-200000"],
                ["Property Management", "-50000", "-50000", "-100000"],
                ["Net Operating Income", "925000", "925000", "1850000"],
            ],
            "sheet": "T12",
        }

    monkeypatch.setattr(
        "cyrenza.tools.vault.tabular.read_tabular",
        AsyncMock(side_effect=_read_tabular),
    )
    monkeypatch.setattr(
        "cyrenza.vault.reader.read_file_with_quality",
        AsyncMock(return_value={
            "text": "Anchor Tenant executed lease",
            "quality": {
                "method": "digital",
                "confidence": 0.95,
                "ocr_used": False,
                "page_count": 24,
                "has_tables": True,
            },
            "tables": [{
                "page": 14,
                "headers": [
                    "Suite", "Tenant", "GLA sqm", "Current Monthly Rent",
                    "Lease Expiry", "Recovery Type",
                ],
                "rows": [
                    [
                        "100", "Anchor Tenant", "4500", "140000",
                        "31/05/2031", "Gross",
                    ],
                    [
                        "101", "Local Services", "2500", "75000",
                        "30/06/2029", "Gross",
                    ],
                ],
            }],
        }),
    )
    rent_result = await ingest_rent_roll_document(
        "document-transaction-rent", session_factory=factory,
    )
    statement_result = await ingest_operating_statement_document(
        "document-transaction-t12", session_factory=factory,
    )
    lease_result = await ingest_lease_document(
        "document-transaction-lease", session_factory=factory,
    )
    assert rent_result.status == "extracted"
    assert statement_result.status == "extracted"
    assert lease_result.status == "extracted"
    assert lease_result.variance_count == 1

    for table_name in ("rent-roll", "operating-statement", "leases"):
        table = await test_client.get(
            f"/v1/deals/deal-transaction-e2e/tables/{table_name}",
            headers=auth_headers(),
        )
        assert table.status_code == 200
        reviewed = await test_client.post(
            f"/v1/deals/deal-transaction-e2e/tables/{table_name}/review",
            headers=auth_headers(),
            json={
                "row_ids": [row["id"] for row in table.json()["rows"]],
                "review_status": "approved",
            },
        )
        assert reviewed.status_code == 200, reviewed.text

    sync = await test_client.post(
        "/v1/deals/deal-transaction-e2e/diligence/issues/sync",
        headers=auth_headers(),
    )
    assert sync.status_code == 200
    issues = await test_client.get(
        "/v1/deals/deal-transaction-e2e/diligence/issues",
        headers=auth_headers(),
    )
    assert issues.status_code == 200
    issue_rows = issues.json()["issues"]
    assert len(issue_rows) == 1
    assert issue_rows[0]["evidence"][1]["source_locator"] == {
        "page": 14,
        "table": 1,
        "normalized_row": 1,
    }
    assert issue_rows[0]["evidence"][2]["source_locator"] == {
        "sheet": "Rent Roll",
        "normalized_row": 1,
    }
    for issue in issue_rows:
        resolved = await test_client.patch(
            f"/v1/deals/deal-transaction-e2e/diligence/issues/{issue['issue_id']}",
            headers=auth_headers(),
            json={
                "status": "resolved",
                "resolution": "Reviewed against the source workbook and accepted.",
            },
        )
        assert resolved.status_code == 200

    variances = await test_client.get(
        "/v1/deals/deal-transaction-e2e/variances?status=open",
        headers=auth_headers(),
    )
    assert variances.status_code == 200
    for variance in variances.json()["variances"]:
        resolved = await test_client.patch(
            f"/v1/deals/deal-transaction-e2e/variances/{variance['variance_id']}",
            headers=auth_headers(),
            json={
                "status": "resolved",
                "resolution": "Source documents reviewed and normalized value accepted.",
            },
        )
        assert resolved.status_code == 200

    monkeypatch.setattr(
        "cyrenza.vault.storage.store_artifact",
        AsyncMock(return_value=("artifacts/test/output", "https://signed/output")),
    )
    underwriting = await test_client.post(
        "/v1/deals/deal-transaction-e2e/underwriting/runs",
        headers=auth_headers(),
        json={"cap_rate": "0.08", "annual_rate": "0.09"},
    )
    assert underwriting.status_code == 201, underwriting.text
    run_id = underwriting.json()["run"]["run_id"]
    assert underwriting.json()["run"]["status"] == "completed"
    underwriting_review = await test_client.post(
        f"/v1/deals/deal-transaction-e2e/underwriting/runs/{run_id}/review",
        headers=auth_headers(),
        json={
            "review_status": "approved",
            "note": "Approved after source-table and diligence review.",
        },
    )
    assert underwriting_review.status_code == 200

    package = await test_client.post(
        "/v1/deals/deal-transaction-e2e/decision-packages",
        headers=auth_headers(),
        json={
            "underwriting_run_id": run_id,
            "recommendation": "approve",
            "executive_summary": (
                "Acquire Harbour Exchange based on the reconciled rent roll, "
                "verified operating history, and downside-tested debt capacity."
            ),
            "investment_thesis": ["Durable in-place income with leasing upside."],
            "key_risks": [{
                "risk": "Vacant suite delays stabilized occupancy.",
                "severity": "moderate",
                "mitigant": "Carry leasing downtime in the downside case.",
            }],
            "checkpoints": [{
                "name": "Investment Committee",
                "required_role": "Committee Member",
                "assigned_user_id": "test-user-123",
            }],
        },
    )
    assert package.status_code == 201, package.text
    package_id = package.json()["package"]["package_id"]
    checkpoint_id = package.json()["checkpoints"][0]["checkpoint_id"]

    approval = await test_client.patch(
        f"/v1/deals/deal-transaction-e2e/decision-packages/{package_id}"
        f"/checkpoints/{checkpoint_id}",
        headers=auth_headers(),
        json={"decision": "approved", "note": "Approved on verified downside case."},
    )
    assert approval.status_code == 200
    final = await test_client.post(
        f"/v1/deals/deal-transaction-e2e/decision-packages/{package_id}/finalize",
        headers=auth_headers(),
        json={
            "decision": "approved",
            "rationale": "The reconciled operating case supports the proposed basis.",
        },
    )
    assert final.status_code == 200, final.text

    intelligence = await test_client.get(
        "/v1/firm-intelligence/records?deal_id=deal-transaction-e2e",
        headers=auth_headers(),
    )
    assert intelligence.status_code == 200
    assert {"decision", "assumption", "benchmark", "risk", "criteria"}.issubset(
        {record["record_type"] for record in intelligence.json()["records"]}
    )
