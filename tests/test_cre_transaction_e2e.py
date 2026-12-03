"""One complete CRE acquisition flow across Vault, Deals, and Firm Intelligence."""
from __future__ import annotations

from datetime import UTC, date, datetime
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
        ConversationRow,
        DealDocumentRow,
        DealProductionDeliverableRow,
        DealRow,
        DealUnderwritingRunRow,
        FirmPolicyRuleRow,
        FirmPolicySetRow,
        FirmPolicyVersionRow,
        PropertyRow,
        UserRow,
        VaultFileRow,
        WorkspaceMemberRow,
        WorkspaceRow,
    )

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        workspace = await session.get(WorkspaceRow, "test-ws-001")
        workspace.is_personal = False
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
        approver = UserRow(
            id="transaction-e2e-approver",
            tenant_id="test-tenant-456",
            email="transaction-approver@cyrenza.test",
            role="user",
            status="active",
            email_verified=True,
        )
        approver_membership = WorkspaceMemberRow(
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            user_id=approver.id,
            role="admin",
        )
        policy_set = FirmPolicySetRow(
            id="policy-set-transaction-e2e",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Transaction E2E Decision Authority",
            created_by_user_id="test-user-123",
        )
        policy_version = FirmPolicyVersionRow(
            id="policy-version-transaction-e2e",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            policy_set_id=policy_set.id,
            version=1,
            status="active",
            scope={"deal_types": ["acquisition"]},
            effective_from=datetime.now(UTC),
            created_by_user_id="test-user-123",
            activated_by_user_id="test-user-123",
            activated_at=datetime.now(UTC),
        )
        authority_rule = FirmPolicyRuleRow(
            id="policy-rule-transaction-e2e",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            policy_version_id=policy_version.id,
            rule_code="E2E-AUTH-001",
            category="decision_authority",
            rule_type="decision_authority",
            severity="blocking",
            title="Independent investment approval",
            description="The package preparer records an independent committee decision.",
            definition={
                "mode": "independent_approver",
                "decision_gate_types": ["final"],
                "allow_preparer_to_record": True,
                "finalizer_must_be_approved_checkpoint": False,
                "all_assigned_must_decide": True,
                "decline_is_veto": True,
                "conditional_votes_require_final_conditions": True,
                "abstentions_count_for_quorum": False,
                "allow_additional_checkpoints": False,
                "permitted_recorder_workspace_roles": ["admin", "owner"],
                "permitted_recorder_user_ids": [],
                "minimum_assigned_approvers": 1,
                "minimum_independent_approvers": 1,
                "quorum": 1,
                "minimum_affirmative_votes": 1,
                "required_checkpoints": [{
                    "code": "investment_committee",
                    "name": "Investment Committee",
                    "required_role": "Committee Member",
                    "minimum_assignments": 1,
                    "minimum_affirmative": 1,
                    "independent_of_preparer": True,
                }],
            },
            failure_message="Independent investment approval is incomplete.",
        )
        conversation = ConversationRow(
            id="transaction-e2e-conversation",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            user_id="test-user-123",
            deal_id=deal.id,
            title="Harbour Exchange acquisition",
        )
        session.add_all([
            property_row, deal, rent_file, statement_file, lease_file,
            rent_document, statement_document, lease_document,
            approver, approver_membership,
            policy_set, policy_version, authority_rule, conversation,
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

    from cyrenza.tools.base import ToolContext
    from cyrenza.tools.deal_analysis import DealAnalysisTool
    from cyrenza.tools.deal_decision import DealDecisionTool
    from cyrenza.tools.firm_intelligence import FirmIntelligenceOperations
    from cyrenza.tools.tabular import TabularTool

    async with factory() as assistant_session:
        assistant_ctx = ToolContext(
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            user_id="test-user-123",
            db=assistant_session,
            redis=AsyncMock(),
            deal_id="deal-transaction-e2e",
            tenant_role="admin",
            enforce_authorization=True,
            conversation_id="transaction-e2e-conversation",
        )

        async def _submit_and_accept_work(work_id: str, *, note: str):
            detail = await test_client.get(
                f"/v1/professional-work/{work_id}", headers=auth_headers(),
            )
            assert detail.status_code == 200, detail.text
            assert detail.json()["professional_work"]["status"] == "in_progress"
            submitted = await test_client.post(
                f"/v1/professional-work/{work_id}/submit",
                headers=auth_headers(),
                json={
                    "expected_version": detail.json()["professional_work"]["version"],
                    "note": note,
                },
            )
            assert submitted.status_code == 200, submitted.text
            accepted = await test_client.post(
                f"/v1/professional-work/{work_id}/acceptances",
                headers=auth_headers(
                    user_id="transaction-e2e-approver", role="user",
                ),
                json={
                    "expected_version": submitted.json()["professional_work"]["version"],
                    "decision": "accepted",
                    "note": f"Accepted: {note}",
                    "unresolved_material_matters": [],
                    "reviewer_role": "Investment Committee Member",
                    "authority_source": "Authenticated client review",
                },
            )
            assert accepted.status_code == 201, accepted.text
            assert accepted.json()["professional_work"]["status"] == "accepted"
            return accepted.json()["acceptance"]

        review_tool = TabularTool()
        for table_name in ("rent-roll", "operating-statement", "leases"):
            table = await review_tool.safe_execute({
                "action": "get_table", "table_name": table_name,
            }, assistant_ctx)
            assert table.is_error is False, table.error_message
            reviewed = await review_tool.safe_execute({
                "action": "review_rows",
                "table_name": table_name,
                "row_ids": [row["row_id"] for row in table.data["rows"]],
                "review_status": "approved",
            }, assistant_ctx)
            assert reviewed.is_error is False, reviewed.error_message

        synced = await review_tool.safe_execute({
            "action": "sync_diligence",
        }, assistant_ctx)
        assert synced.is_error is False, synced.error_message
        issues = await review_tool.safe_execute({
            "action": "list_diligence",
        }, assistant_ctx)
        assert issues.is_error is False, issues.error_message
        issue_rows = issues.data["issues"]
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
            resolved = await review_tool.safe_execute({
                "action": "update_diligence",
                "issue_id": issue["issue_id"],
                "status": "resolved",
                "resolution": "Reviewed against the source workbook and accepted.",
            }, assistant_ctx)
            assert resolved.is_error is False, resolved.error_message

        variances = await review_tool.safe_execute({
            "action": "list_variances", "status": "open",
        }, assistant_ctx)
        assert variances.is_error is False, variances.error_message
        for variance in variances.data["variances"]:
            resolved = await review_tool.safe_execute({
                "action": "resolve_variance",
                "variance_id": variance["variance_id"],
                "status": "resolved",
                "resolution": "Source documents reviewed and normalized value accepted.",
            }, assistant_ctx)
            assert resolved.is_error is False, resolved.error_message

        monkeypatch.setattr(
            "cyrenza.vault.storage.store_artifact",
            AsyncMock(return_value=("artifacts/test/output", "https://signed/output")),
        )
        analysis_tool = DealAnalysisTool()
        analysis = await analysis_tool.safe_execute({
            "action": "run",
            "inputs": {"cap_rate": "0.08", "annual_rate": "0.09"},
        }, assistant_ctx)
        assert analysis.is_error is False, analysis.error_message
        run_id = analysis.data["run"]["run_id"]
        analysis_run = await assistant_session.get(DealUnderwritingRunRow, run_id)
        assert analysis_run is not None
        analysis_work_id = analysis_run.professional_work_id
        assert analysis.data["run"]["status"] == "completed"
        analysis_review = await test_client.post(
            f"/v1/deals/deal-transaction-e2e/analysis/runs/{run_id}/review",
            headers=auth_headers(),
            json={
                "review_status": "approved",
                "note": "Approved after source-table and diligence review.",
            },
        )
        assert analysis_review.status_code == 200, analysis_review.text
        analysis_acceptance = await _submit_and_accept_work(
            analysis_work_id,
            note="Submit the reviewed deterministic acquisition analysis.",
        )
        assert analysis_acceptance["reviewed_by_user_id"] == (
            "transaction-e2e-approver"
        )

        decision_tool = DealDecisionTool()
        package = await decision_tool.safe_execute({
            "action": "prepare",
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
                "assigned_user_id": "transaction-e2e-approver",
            }],
        }, assistant_ctx)
        assert package.is_error is False, package.error_message
        package_id = package.data["package"]["package_id"]
        checkpoint_id = package.data["checkpoints"][0]["checkpoint_id"]
        decision_deliverable_id = package.data["package"]["production_deliverable_id"]
        decision_deliverable = await assistant_session.get(
            DealProductionDeliverableRow,
            decision_deliverable_id,
        )
        assert decision_deliverable is not None
        decision_work_id = decision_deliverable.professional_work_id

        decision_materials_acceptance = await _submit_and_accept_work(
            decision_work_id,
            note="Submit the evidence-backed investment decision materials.",
        )
        assert decision_materials_acceptance["reviewed_by_user_id"] == (
            "transaction-e2e-approver"
        )

        decision_materials_output = package.data["package"]
        output_acceptance = await test_client.post(
            "/v1/deals/deal-transaction-e2e/production-deliverables/"
            f"{decision_materials_output['production_deliverable_id']}/versions/"
            f"{decision_materials_output['production_version_id']}/acceptance",
            headers=auth_headers(
                user_id="transaction-e2e-approver", role="user",
            ),
            json={
                "decision": "accepted",
                "note": "Accepted the exact evidence-backed decision package.",
                "accepted_by_role": "Investment Committee Member",
            },
        )
        assert output_acceptance.status_code == 201, output_acceptance.text

        approval = await test_client.patch(
            f"/v1/deals/deal-transaction-e2e/decision-packages/{package_id}"
            f"/checkpoints/{checkpoint_id}",
            headers=auth_headers(
                user_id="transaction-e2e-approver", role="user",
            ),
            json={
                "decision": "approved",
                "note": "Approved on verified downside case.",
            },
        )
        assert approval.status_code == 200, approval.text

        final = await test_client.post(
            f"/v1/deals/deal-transaction-e2e/decision-packages/{package_id}/finalize",
            headers=auth_headers(),
            json={
                "decision": "approved",
                "rationale": (
                    "The reconciled operating case supports the proposed basis."
                ),
            },
        )
        assert final.status_code == 200, final.text

        published = await test_client.post(
            "/v1/firm-intelligence/precedent/"
            f"{final.json()['decision']['decision_id']}/publish",
            headers=auth_headers(role="admin"),
            json={
                "publication_workspace_id": "test-ws-001",
                "title": "Harbour Exchange acquisition decision",
                "summary": "The firm approved the acquisition on its reconciled operating case and recorded conditions.",
                "include_fields": [
                    "subject",
                    "rationale",
                    "recommendation",
                    "material_conditions",
                    "headline_economics",
                ],
            },
        )
        assert published.status_code == 201, published.text

        accepted_decision_work = await test_client.get(
            f"/v1/professional-work/{decision_work_id}", headers=auth_headers(),
        )
        assert accepted_decision_work.json()["professional_work"]["status"] == (
            "accepted"
        )

        intelligence = await FirmIntelligenceOperations().safe_execute({
            "action": "search",
            "record_types": [
                "decision", "assumption", "benchmark", "risk", "criteria",
            ],
            "limit": 100,
        }, assistant_ctx)
        assert intelligence.is_error is False, intelligence.error_message
        records = intelligence.data["records"]
        assert intelligence.data["canonical_count"] == len(records)
        assert "legacy_record_count" not in intelligence.data
        assert {record["family"] for record in records} == {
            "standards", "precedent",
        }
        assert all(record["citation_marker"].startswith("[FIRM:") for record in records)
        assert any(
            record["record_kind"] == "precedent"
            and record["title"] == "Harbour Exchange acquisition decision"
            for record in records
        )
