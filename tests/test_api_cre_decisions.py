"""Investment-committee package and final decision acceptance tests."""
from __future__ import annotations

import io
from datetime import UTC, datetime

import pytest
from docx import Document
from sqlalchemy import select

from tests.conftest import auth_headers


async def _seed_completed_underwriting(test_client) -> tuple[str, str]:
    from cyrenza.models import (
        DealDocumentRow,
        DealRow,
        DealUnderwritingRunRow,
        DealUnderwritingScenarioRow,
        FirmPolicyRuleRow,
        FirmPolicySetRow,
        FirmPolicyVersionRow,
        PropertyRow,
        UserRow,
        WorkspaceMemberRow,
    )

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        from cyrenza.models import VaultFileRow, WorkspaceRow

        session.add_all([
            VaultFileRow(id=file_id, tenant_id="test-tenant-456", workspace_id="test-ws-001", filename=file_id + ".csv", document_type="csv", size_bytes=10, storage_path="controlled", status="ready", owner_id="test-user-123")
            for file_id in ("file-ic-rent-roll", "file-ic-t12")
        ])

        workspace = await session.get(WorkspaceRow, "test-ws-001")
        workspace.is_personal = False
        property_row = PropertyRow(
            id="property-ic-api",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Lund Pointe Plaza",
            asset_class="retail",
            city="Cape Town",
            region="Western Cape",
            country_code="ZA",
            gross_leasable_area=12_500,
            area_unit="sqm",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        deal = DealRow(
            id="deal-ic-api",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=property_row.id,
            name="Lund Pointe Acquisition",
            deal_type="acquisition",
            stage="underwriting",
            currency="ZAR",
            target_price=30_000_000,
            metadata_={
                "relationships": [
                    {
                        "role": "seller",
                        "organization": "Meridian Properties",
                        "summary": "Repeat Cape Town seller relationship.",
                    },
                ],
            },
            created_by_user_id="test-user-123",
        )
        run = DealUnderwritingRunRow(
            id="underwriting-run-ic-api",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            status="completed",
            review_status="approved",
            reviewed_by_user_id="test-user-123",
            reviewed_at=datetime.now(UTC),
            source_snapshot={
                "rent_roll": {
                    "deal_document_id": "document-ic-rent-roll",
                    "vault_file_id": "file-ic-rent-roll",
                    "as_of_date": "2026-06-30",
                    "effective_date": None,
                },
                "operating_statement": {
                    "deal_document_id": "document-ic-t12",
                    "vault_file_id": "file-ic-t12",
                    "as_of_date": "2026-06-30",
                    "effective_date": None,
                },
                "leases": [],
            },
            assumptions={"purchase_price": 30_000_000, "cap_rate": 0.08},
            readiness={"ready": True},
            metrics={"net_operating_income": 2_400_000},
            warnings=["Two rent-roll rows remain unreviewed."],
            created_by_user_id="test-user-123",
        )
        approver = UserRow(
            id="ic-independent-approver",
            tenant_id="test-tenant-456",
            email="ic-independent-approver@cyrenza.test",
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
            id="policy-set-ic-api",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Acquisition Decision Authority",
            created_by_user_id="test-user-123",
        )
        policy_version = FirmPolicyVersionRow(
            id="policy-version-ic-api",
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
            id="policy-rule-authority-ic-api",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            policy_version_id=policy_version.id,
            rule_code="ACQ-AUTH-001",
            category="decision_authority",
            rule_type="decision_authority",
            severity="blocking",
            title="Acquisition authority",
            description="Acquisitions review followed by independent committee authority.",
            definition={
                "mode": "multi_stage",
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
                "minimum_assigned_approvers": 2,
                "minimum_independent_approvers": 1,
                "quorum": 2,
                "minimum_affirmative_votes": 2,
                "required_checkpoints": [
                    {
                        "code": "acquisitions_review",
                        "name": "Acquisitions Review",
                        "required_role": "Acquisitions Director",
                        "minimum_assignments": 1,
                        "minimum_affirmative": 1,
                        "independent_of_preparer": False,
                    },
                    {
                        "code": "investment_committee",
                        "name": "Investment Committee",
                        "required_role": "Committee Member",
                        "minimum_assignments": 1,
                        "minimum_affirmative": 1,
                        "independent_of_preparer": True,
                    },
                ],
            },
            failure_message="The acquisition authority path is not satisfied.",
        )
        from tests.production_ownership import own_production

        own_production(session, run)
        session.add_all([
            property_row, deal, run, approver, approver_membership,
            policy_set, policy_version, authority_rule,
        ])
        await session.flush()
        session.add_all([
            DealDocumentRow(id=document_id, tenant_id=deal.tenant_id, workspace_id=deal.workspace_id,
                deal_id=deal.id, vault_file_id=file_id, document_kind=kind,
                extraction_status="extracted", linked_by_user_id="test-user-123")
            for document_id, file_id, kind in (
                ("document-ic-rent-roll", "file-ic-rent-roll", "rent_roll"),
                ("document-ic-t12", "file-ic-t12", "operating_statement"),
            )
        ])
        scenario_metrics = {
            "base": {
                "net_operating_income": 2_400_000,
                "going_in_cap_rate": 0.08,
                "implied_value": 30_000_000,
                "max_loan": 18_000_000,
                "binding_constraint": "DSCR",
                "dscr": 1.30,
                "debt_yield": 0.1333,
                "equity_required": 12_000_000,
                "cash_on_cash": 0.075,
            },
            "downside": {
                "net_operating_income": 2_000_000,
                "going_in_cap_rate": 0.0667,
                "implied_value": 23_529_412,
                "max_loan": 15_000_000,
                "binding_constraint": "DSCR",
                "dscr": 1.25,
                "debt_yield": 0.1333,
                "equity_required": 15_000_000,
                "cash_on_cash": 0.045,
            },
            "upside": {
                "net_operating_income": 2_700_000,
                "going_in_cap_rate": 0.09,
                "implied_value": 34_838_710,
                "max_loan": 19_500_000,
                "binding_constraint": "LTV",
                "dscr": 1.42,
                "debt_yield": 0.1385,
                "equity_required": 10_500_000,
                "cash_on_cash": 0.095,
            },
        }
        session.add_all([
            DealUnderwritingScenarioRow(
                tenant_id="test-tenant-456",
                deal_id=deal.id,
                underwriting_run_id=run.id,
                scenario_name=name,
                assumptions={},
                metrics=metrics,
            )
            for name, metrics in scenario_metrics.items()
        ])
        await session.commit()
    return deal.id, run.id


async def _accept_decision_materials(
    test_client,
    *,
    deal_id: str,
    package: dict,
    reviewer_user_id: str = "test-user-123",
) -> str:
    """Review the bounded Work and accept the exact output before authority acts."""

    from cyrenza.models import (
        ProfessionalWorkComponentRow,
        ProfessionalWorkRow,
    )

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        component = await session.scalar(
            select(ProfessionalWorkComponentRow).where(
                ProfessionalWorkComponentRow.deliverable_id
                == package["production_deliverable_id"],
            )
        )
        assert component is not None
        work = await session.get(
            ProfessionalWorkRow, component.professional_work_id,
        )
        assert work is not None
        work_id = work.id

    headers = auth_headers(user_id=reviewer_user_id, role="user")
    detail = await test_client.get(
        f"/v1/professional-work/{work_id}", headers=headers,
    )
    assert detail.status_code == 200, detail.text
    work_payload = detail.json()["professional_work"]
    if work_payload["status"] == "in_progress":
        submitted = await test_client.post(
            f"/v1/professional-work/{work_id}/submit",
            headers=headers,
            json={
                "expected_version": work_payload["version"],
                "note": "Submit the produced decision materials for review.",
            },
        )
        assert submitted.status_code == 200, submitted.text
        work_payload = submitted.json()["professional_work"]
    if work_payload["status"] == "in_review":
        accepted = await test_client.post(
            f"/v1/professional-work/{work_id}/acceptances",
            headers=headers,
            json={
                "expected_version": work_payload["version"],
                "decision": "accepted",
                "note": "The bounded decision-materials Work is accepted.",
                "unresolved_material_matters": [],
                "reviewer_role": "Authorized client professional",
                "authority_source": "Authenticated client review",
            },
        )
        assert accepted.status_code == 201, accepted.text
        assert accepted.json()["professional_work"]["status"] == "accepted"

    output_acceptance = await test_client.post(
        f"/v1/deals/{deal_id}/production-deliverables/"
        f"{package['production_deliverable_id']}/versions/"
        f"{package['production_version_id']}/acceptance",
        headers=headers,
        json={
            "decision": "accepted",
            "note": "The exact produced decision package is accepted.",
            "accepted_by_role": "Authorized client professional",
        },
    )
    assert output_acceptance.status_code == 201, output_acceptance.text
    return work_id


@pytest.mark.asyncio
async def test_ic_package_approvals_and_conditional_final_decision(
    test_client, monkeypatch,
) -> None:
    from cyrenza.models import (
        ArtifactRow,
        DealInvestmentDecisionRow,
        DealRow,
        DealUnderwritingPrecedentRow,
        PropertyRow,
    )

    deal_id, run_id = await _seed_completed_underwriting(test_client)
    stored = {}

    async def _store(**kwargs):
        stored.update(kwargs)
        return "artifacts/test/ic-package.docx", "https://signed/ic-package.docx"

    monkeypatch.setattr("cyrenza.vault.storage.store_artifact", _store)
    self_approved = await test_client.post(
        f"/v1/deals/{deal_id}/decision-packages",
        headers=auth_headers(),
        json={
            "underwriting_run_id": run_id,
            "recommendation": "conditional",
            "checkpoints": [{
                "name": "Investment Committee",
                "assigned_user_id": "test-user-123",
            }],
        },
    )
    assert self_approved.status_code == 409
    assert "independent" in self_approved.text

    response = await test_client.post(
        f"/v1/deals/{deal_id}/decision-packages",
        headers=auth_headers(),
        json={
            "underwriting_run_id": run_id,
            "recommendation": "conditional",
            "executive_summary": (
                "Acquire Lund Pointe subject to lease verification and completion of "
                "the remaining tenant diligence before capital commitment."
            ),
            "investment_thesis": [
                "Entry yield is supported by verified in-place NOI.",
                "Vacant space provides measurable leasing upside.",
            ],
            "key_risks": [
                {
                    "risk": "Anchor tenant lease terms remain partly unreviewed.",
                    "severity": "high",
                    "mitigant": "Complete legal abstraction before signing.",
                }
            ],
            "conditions": ["Complete anchor lease abstraction."],
            "checkpoints": [
                {
                    "name": "Acquisitions Review",
                    "required_role": "Acquisitions Director",
                    "assigned_user_id": "test-user-123",
                },
                {
                    "name": "Investment Committee",
                    "required_role": "Committee Member",
                    "assigned_user_id": "ic-independent-approver",
                },
            ],
        },
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    package_id = payload["package"]["package_id"]
    artifact_id = payload["artifact"]["artifact_id"]
    assert payload["package"]["status"] == "pending_approval"
    assert payload["artifact"]["format"] == "docx"
    assert payload["underwriting_memo_artifact"]["format"] == "docx"
    assert payload["package"]["underwriting_memo_artifact_id"] == payload[
        "underwriting_memo_artifact"
    ]["artifact_id"]
    assert [row["status"] for row in payload["checkpoints"]] == ["pending", "pending"]
    memo = Document(io.BytesIO(stored["content"]))
    text = "\n".join(paragraph.text for paragraph in memo.paragraphs)
    assert "Recommendation" in text
    assert "Analysis Summary" in text
    assert "Approval Checkpoints" in text
    assert "Sources And Audit Trail" in text
    assert len(memo.tables) == 5

    premature = await test_client.post(
        f"/v1/deals/{deal_id}/decision-packages/{package_id}/finalize",
        headers=auth_headers(),
        json={
            "decision": "conditional",
            "rationale": "Proceed subject to the recorded lease condition.",
            "conditions": ["Complete anchor lease abstraction."],
        },
    )
    assert premature.status_code == 409

    first_id, second_id = [row["checkpoint_id"] for row in payload["checkpoints"]]
    first = await test_client.patch(
        f"/v1/deals/{deal_id}/decision-packages/{package_id}/checkpoints/{first_id}",
        headers=auth_headers(),
        json={"decision": "approved", "note": "Acquisitions supports the basis."},
    )
    assert first.status_code == 200
    assert first.json()["package"]["status"] == "pending_approval"
    rewritten_vote = await test_client.patch(
        f"/v1/deals/{deal_id}/decision-packages/{package_id}/checkpoints/{first_id}",
        headers=auth_headers(),
        json={"decision": "declined", "note": "Attempt to replace the recorded vote."},
    )
    assert rewritten_vote.status_code == 409
    assert "already been decided" in rewritten_vote.text

    second = await test_client.patch(
        f"/v1/deals/{deal_id}/decision-packages/{package_id}/checkpoints/{second_id}",
        headers=auth_headers(user_id="ic-independent-approver", role="user"),
        json={
            "decision": "conditional",
            "note": "Committee approval is subject to the anchor lease review.",
            "conditions": ["Complete anchor lease abstraction."],
        },
    )
    assert second.status_code == 200
    assert second.json()["package"]["status"] == "ready_for_decision"

    materials_missing = await test_client.post(
        f"/v1/deals/{deal_id}/decision-packages/{package_id}/finalize",
        headers=auth_headers(),
        json={
            "decision": "conditional",
            "rationale": "Attempt authority before accepting the produced package.",
            "conditions": ["Complete anchor lease abstraction."],
        },
    )
    assert materials_missing.status_code == 409
    assert "Professional Work must be accepted" in materials_missing.text
    await _accept_decision_materials(
        test_client,
        deal_id=deal_id,
        package=payload["package"],
    )

    # The package remains governed by the policy version applied when it was
    # produced. A later policy version must not silently change work already in
    # the firm's approval process.
    from cyrenza.models import FirmPolicyRuleRow, FirmPolicyVersionRow

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        version_one = await session.get(FirmPolicyVersionRow, "policy-version-ic-api")
        version_one.status = "retired"
        version_one.effective_to = datetime.now(UTC)
        version_two = FirmPolicyVersionRow(
            id="policy-version-ic-api-v2",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            policy_set_id="policy-set-ic-api",
            version=2,
            status="active",
            scope={"deal_types": ["acquisition"]},
            effective_from=datetime.now(UTC),
            created_by_user_id="test-user-123",
            activated_by_user_id="test-user-123",
            activated_at=datetime.now(UTC),
        )
        version_two_rule = FirmPolicyRuleRow(
            id="policy-rule-new-evidence-ic-api",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            policy_version_id=version_two.id,
            rule_code="ACQ-EVIDENCE-002",
            category="diligence",
            rule_type="required_evidence",
            severity="blocking",
            title="Environmental evidence",
            description="New policy requires environmental evidence.",
            definition={
                "document_kinds": ["environmental_report"],
                "minimum_each": 1,
                "applies_at": "decision",
            },
            failure_message="Environmental evidence is required.",
        )
        session.add_all([version_two, version_two_rule])
        await session.commit()

    inconsistent = await test_client.post(
        f"/v1/deals/{deal_id}/decision-packages/{package_id}/finalize",
        headers=auth_headers(),
        json={
            "decision": "approved",
            "rationale": "Approve without retaining the committee condition.",
        },
    )
    assert inconsistent.status_code == 409

    final = await test_client.post(
        f"/v1/deals/{deal_id}/decision-packages/{package_id}/finalize",
        headers=auth_headers(),
        json={
            "decision": "conditional",
            "rationale": (
                "The committee approved the acquisition subject to completing the "
                "anchor lease abstraction before signing."
            ),
            "conditions": ["Complete anchor lease abstraction."],
        },
    )
    assert final.status_code == 200, final.text
    assert final.json()["package"]["status"] == "conditional"
    assert {
        row["policy_version_id"] for row in final.json()["policy_evaluations"]
    } == {"policy-version-ic-api"}
    decision = final.json()["decision"]
    assert decision["decision"] == "conditional"
    assert decision["decided_by_user_id"] == "test-user-123"

    detail = await test_client.get(
        f"/v1/deals/{deal_id}/decision-packages/{package_id}",
        headers=auth_headers(),
    )
    assert detail.status_code == 200
    assert detail.json()["decision"]["decision_id"] == decision["decision_id"]
    precedent_list = await test_client.get(
        "/v1/firm-intelligence/precedent",
        headers=auth_headers(),
        params={
            "workspace_id": "test-ws-001",
            "deal_type": "acquisition",
            "decision": "conditional",
        },
    )
    assert precedent_list.status_code == 200, precedent_list.text
    # A completed Decision remains private Deal history until an authorized
    # professional deliberately publishes a bounded snapshot to the firm book.
    assert precedent_list.json()["total"] == 0
    published = await test_client.post(
        f"/v1/firm-intelligence/precedent/{decision['decision_id']}/publish",
        headers=auth_headers(role="admin"),
        json={
            "publication_workspace_id": "test-ws-001",
            "title": "Lund Pointe conditional acquisition decision",
            "summary": "The firm approved the acquisition subject to completing the anchor lease review.",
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
    publication_id = published.json()["publication_id"]
    precedent_list = await test_client.get(
        "/v1/firm-intelligence/precedent",
        headers=auth_headers(),
        params={
            "workspace_id": "test-ws-001",
            "deal_type": "acquisition",
            "decision": "conditional",
        },
    )
    assert precedent_list.status_code == 200, precedent_list.text
    assert precedent_list.json()["total"] == 1
    assert precedent_list.json()["precedents"][0]["precedent_id"] == publication_id
    precedent_detail = await test_client.get(
        f"/v1/firm-intelligence/precedent/{publication_id}",
        headers=auth_headers(),
    )
    assert precedent_detail.status_code == 200, precedent_detail.text
    assert precedent_detail.json()["snapshot"]["decision"] == "conditional"
    assert precedent_detail.json()["source"]["source_decision_package_id"] == package_id
    activity = await test_client.get(
        f"/v1/deals/{deal_id}/decision-packages/{package_id}/activity",
        headers=auth_headers(),
    )
    assert activity.status_code == 200, activity.text
    activity_payload = activity.json()
    assert activity_payload["deal_id"] == deal_id
    assert activity_payload["package_id"] == package_id
    activity_events = activity_payload["events"]
    assert [event["event_type"] for event in activity_events].count(
        "checkpoint_decided",
    ) == 2
    assert {
        "package_created",
        "package_submitted",
        "policy_evaluated",
        "checkpoint_decided",
        "decision_finalized",
    } <= {event["event_type"] for event in activity_events}
    assert [event["occurred_at"] for event in activity_events] == sorted(
        event["occurred_at"] for event in activity_events
    )
    final_activity = next(
        event for event in activity_events
        if event["event_type"] == "decision_finalized"
    )
    assert final_activity["actor_user_id"] == "test-user-123"
    assert final_activity["status"] == "conditional"
    assert final_activity["detail"]["conditions"] == [
        "Complete anchor lease abstraction.",
    ]
    provenance = await test_client.get(
        f"/v1/artifacts/{artifact_id}/provenance", headers=auth_headers(),
    )
    assert provenance.status_code == 200
    assert {row["detail"]["document_kind"] for row in provenance.json()} == {
        "rent_roll", "operating_statement",
    }
    assert all(row["detail"]["claim_key"] for row in provenance.json())
    assert all(row["open_url"].endswith("/signed-url") for row in provenance.json())
    underwriting_provenance = await test_client.get(
        f"/v1/artifacts/{payload['underwriting_memo_artifact']['artifact_id']}/provenance",
        headers=auth_headers(),
    )
    assert underwriting_provenance.status_code == 200
    assert {
        row["detail"]["claim_type"] for row in underwriting_provenance.json()
    } >= {"calculation"}

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        recorded = await session.get(
            DealInvestmentDecisionRow, decision["decision_id"],
        )
        assert recorded.conditions == ["Complete anchor lease abstraction."]
        artifact = await session.get(ArtifactRow, artifact_id)
        assert artifact.metadata_["final_decision"]["decision_id"] == recorded.id
        deal = await session.get(DealRow, deal_id)
        assert deal.stage == "underwriting"
        precedent = await session.scalar(
            select(DealUnderwritingPrecedentRow).where(
                DealUnderwritingPrecedentRow.investment_decision_id == recorded.id,
            )
        )
        assert precedent is not None
        assert precedent.property_name == "Lund Pointe Plaza"
        assert precedent.asset_class == "retail"
        assert precedent.base_metrics["going_in_cap_rate"] == 0.08
        assert precedent.downside_metrics["dscr"] == 1.25
        assert precedent.memo_artifact_id == artifact_id
        comparable_property = PropertyRow(
            id="property-comparable-target",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Cape Retail Centre",
            asset_class="retail",
            city="Cape Town",
            region="Western Cape",
            country_code="ZA",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        comparable_deal = DealRow(
            id="deal-comparable-target",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=comparable_property.id,
            name="Cape Retail Acquisition",
            deal_type="acquisition",
            currency="ZAR",
            target_price=31_000_000,
            created_by_user_id="test-user-123",
        )
        session.add_all([comparable_property, comparable_deal])
        await session.commit()

    precedents = await test_client.get(
        "/v1/firm-intelligence/underwriting-precedents",
        headers=auth_headers(),
        params={
            "decision": "conditional",
            "asset_class": "retail",
            "q": "Lund Pointe",
            "min_going_in_cap_rate": 0.07,
            "max_going_in_cap_rate": 0.09,
            "min_dscr": 1.25,
        },
    )
    assert precedents.status_code == 404
    async with factory() as session:
        precedent=await session.scalar(select(DealUnderwritingPrecedentRow).where(
            DealUnderwritingPrecedentRow.investment_decision_id==decision["decision_id"]))
        assert precedent.base_metrics["net_operating_income"]==2_400_000
        precedent_id=precedent.id
        assert precedent.underwriting_run_id==run_id and precedent.decision_package_id==package_id
        assert precedent.memo_artifact_id==artifact_id
        assert precedent.source_snapshot["rent_roll"]["vault_file_id"]=="file-ic-rent-roll"

    precedent_detail = await test_client.get(
        f"/v1/firm-intelligence/underwriting-precedents/{precedent_id}",
        headers=auth_headers(),
    )
    assert precedent_detail.status_code == 404

    intelligence = await test_client.get(
        "/v1/firm-intelligence/records",
        headers=auth_headers(),
        params={"deal_id": deal_id},
    )
    assert intelligence.status_code == 404

    outcome = await test_client.post(
        f"/v1/deals/{deal_id}/outcomes",
        headers=auth_headers(),
        json={
            "summary": "Year-one NOI exceeded the approved underwriting.",
            "status": "outperforming",
            "actual_metrics": {"net_operating_income": 2_550_000},
            "source_links": {"asset_management_report_id": "am-report-1"},
            "tags": ["year_one"],
        },
    )
    assert outcome.status_code == 404  # Ungoverned outcome-writing surface is retired.

    refreshed = await test_client.get(
        "/v1/firm-intelligence/outcome-comparisons",
        headers=auth_headers(),
        params={"deal_id": deal_id},
    )
    assert refreshed.status_code == 404

    comparables = await test_client.get(
        "/v1/deals/deal-comparable-target/comparable-precedents",
        headers=auth_headers(),
    )
    assert comparables.status_code == 404
    published=await test_client.get("/v1/firm-intelligence/precedent",headers=auth_headers())
    assert published.status_code==200
    assert precedent_id not in published.text  # Decision preservation is not automatic publication.


@pytest.mark.asyncio
async def test_screening_decision_uses_evidence_without_forcing_analysis(
    test_client, monkeypatch,
) -> None:
    from cyrenza.models import (
        DealDocumentRow,
        DealInvestmentDecisionRow,
        DealUnderwritingPrecedentRow,
        FirmPolicyRuleRow,
        VaultFileRow,
    )

    deal_id, _ = await _seed_completed_underwriting(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        offering_memorandum = VaultFileRow(
            id="file-screening-om",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="Lund Pointe OM.pdf",
            document_type="pdf",
            size_bytes=1200,
            storage_path="vault/lund-pointe-om.pdf",
            owner_id="test-user-123",
            status="ready",
            security_status="clean",
            indexing_status="indexed",
        )
        deal_document = DealDocumentRow(
            id="document-screening-om",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal_id,
            vault_file_id=offering_memorandum.id,
            document_kind="offering_memorandum",
            extraction_status="completed",
            review_status="reviewed",
            is_primary=True,
        )
        screening_authority = FirmPolicyRuleRow(
            id="policy-rule-screening-authority-ic-api",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            policy_version_id="policy-version-ic-api",
            rule_code="ACQ-SCREEN-AUTH-001",
            category="decision_authority",
            rule_type="decision_authority",
            severity="blocking",
            title="Acquisition screening authority",
            description="An authorized principal may record the screening decision.",
            definition={
                "mode": "authorized_principal",
                "decision_gate_types": ["screening"],
                "allow_preparer_to_record": True,
                "finalizer_must_be_approved_checkpoint": False,
                "all_assigned_must_decide": True,
                "decline_is_veto": False,
                "conditional_votes_require_final_conditions": True,
                "abstentions_count_for_quorum": False,
                "allow_additional_checkpoints": False,
                "permitted_recorder_workspace_roles": ["admin", "owner"],
                "permitted_recorder_user_ids": [],
                "minimum_assigned_approvers": 0,
                "minimum_independent_approvers": 0,
                "quorum": 0,
                "minimum_affirmative_votes": 0,
                "required_checkpoints": [],
            },
            failure_message="Screening authority is not satisfied.",
            position=2,
        )
        session.add_all([
            offering_memorandum,
            deal_document,
            screening_authority,
        ])
        await session.commit()

    async def _store(**kwargs):
        return "artifacts/test/screening-package.docx", "https://signed/screening-package.docx"

    monkeypatch.setattr("cyrenza.vault.storage.store_artifact", _store)
    prepared = await test_client.post(
        f"/v1/deals/{deal_id}/decision-packages",
        headers=auth_headers(),
        json={
            "decision_gate_type": "screening",
            "supporting_deal_document_ids": ["document-screening-om"],
            "recommendation": "approve",
            "executive_summary": (
                "Proceed with initial acquisition screening based on the offering "
                "memorandum, subject to full financial, lease, and technical diligence."
            ),
            "investment_thesis": [
                "The opportunity fits the initial acquisition mandate sufficiently to justify diligence."
            ],
            "key_risks": [{
                "risk": "The offering memorandum has not yet been verified against primary evidence.",
                "severity": "high",
                "mitigant": "Do not make a capital commitment before full source-linked review.",
            }],
            "checkpoints": [],
        },
    )
    assert prepared.status_code == 201, prepared.text
    package = prepared.json()["package"]
    assert package["underwriting_run_id"] is None
    assert package["supporting_deal_document_ids"] == ["document-screening-om"]
    assert package["status"] == "ready_for_decision"
    assert package["authority"]["mode"] == "authorized_principal"
    assert prepared.json()["underwriting_memo_artifact"] is None

    await _accept_decision_materials(
        test_client,
        deal_id=deal_id,
        package=package,
    )

    finalized = await test_client.post(
        f"/v1/deals/{deal_id}/decision-packages/{package['package_id']}/finalize",
        headers=auth_headers(),
        json={
            "decision": "approved",
            "rationale": "The opportunity merits controlled diligence without constituting final investment approval.",
        },
    )
    assert finalized.status_code == 200, finalized.text
    assert finalized.json()["decision"]["underwriting_run_id"] is None
    assert finalized.json()["decision"]["decision_gate_type"] == "screening"

    async with factory() as session:
        decision = await session.get(
            DealInvestmentDecisionRow,
            finalized.json()["decision"]["decision_id"],
        )
        precedent = await session.scalar(
            select(DealUnderwritingPrecedentRow).where(
                DealUnderwritingPrecedentRow.investment_decision_id == decision.id,
            )
        )
        assert precedent is None


@pytest.mark.asyncio
async def test_package_requires_completed_underwriting_run(test_client) -> None:
    from cyrenza.models import DealRow, DealUnderwritingRunRow, PropertyRow

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        property_row = PropertyRow(
            id="property-ic-incomplete",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Incomplete IC Property",
            asset_class="office",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        deal = DealRow(
            id="deal-ic-incomplete",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=property_row.id,
            name="Incomplete IC Deal",
            deal_type="acquisition",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        run = DealUnderwritingRunRow(
            id="run-ic-incomplete",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            status="blocked",
            created_by_user_id="test-user-123",
        )
        from tests.production_ownership import own_production

        own_production(session, run)
        session.add_all([property_row, deal, run])
        await session.commit()

    response = await test_client.post(
        "/v1/deals/deal-ic-incomplete/decision-packages",
        headers=auth_headers(),
        json={
            "underwriting_run_id": "run-ic-incomplete",
            "recommendation": "decline",
            "executive_summary": (
                "The deal is not ready for committee because underwriting has not "
                "completed and verified financial outputs are unavailable."
            ),
            "investment_thesis": ["No supportable investment thesis is available."],
            "key_risks": [{
                "risk": "Underwriting is incomplete.",
                "severity": "critical",
                "mitigant": "Complete verified underwriting before resubmission.",
            }],
            "checkpoints": [{
                "name": "Investment Committee",
                "assigned_user_id": "test-user-123",
            }],
        },
    )
    assert response.status_code == 409


@pytest.mark.asyncio
async def test_package_requires_approval_and_can_generate_decision_content(
    test_client, monkeypatch,
) -> None:
    from unittest.mock import AsyncMock

    from cyrenza.models import DealUnderwritingRunRow

    deal_id, run_id = await _seed_completed_underwriting(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        run = await session.get(DealUnderwritingRunRow, run_id)
        run.review_status = "pending"
        run.reviewed_by_user_id = None
        run.reviewed_at = None
        await session.commit()

    minimal = {
        "underwriting_run_id": run_id,
        "recommendation": "conditional",
        "checkpoints": [
            {
                "name": "Acquisitions Review",
                "assigned_user_id": "test-user-123",
            },
            {
                "name": "Investment Committee",
                "assigned_user_id": "ic-independent-approver",
            },
        ],
    }
    blocked = await test_client.post(
        f"/v1/deals/{deal_id}/decision-packages",
        headers=auth_headers(),
        json=minimal,
    )
    assert blocked.status_code == 409
    assert "must be approved" in blocked.text

    review = await test_client.post(
        f"/v1/deals/{deal_id}/analysis/runs/{run_id}/review",
        headers=auth_headers(),
        json={"review_status": "approved", "note": "Approved for package generation."},
    )
    assert review.status_code == 200
    monkeypatch.setattr(
        "cyrenza.vault.storage.store_artifact",
        AsyncMock(return_value=("artifacts/test/output", "https://signed/output")),
    )
    generated = await test_client.post(
        f"/v1/deals/{deal_id}/decision-packages",
        headers=auth_headers(),
        json=minimal,
    )
    assert generated.status_code == 201, generated.text
    package = generated.json()["package"]
    assert "approved acquisition underwriting" in package["executive_summary"].lower()
    assert len(package["investment_thesis"]) >= 2
    assert package["key_risks"]
    assert generated.json()["underwriting_memo_artifact"]["artifact_id"]


@pytest.mark.asyncio
async def test_authorized_principal_can_record_without_invented_committee(
    test_client, monkeypatch,
) -> None:
    from unittest.mock import AsyncMock

    from cyrenza.models import FirmPolicyRuleRow

    deal_id, run_id = await _seed_completed_underwriting(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        rule = await session.get(FirmPolicyRuleRow, "policy-rule-authority-ic-api")
        rule.definition = {
            "mode": "authorized_principal",
            "decision_gate_types": ["final"],
            "allow_preparer_to_record": True,
            "finalizer_must_be_approved_checkpoint": False,
            "all_assigned_must_decide": True,
            "decline_is_veto": True,
            "conditional_votes_require_final_conditions": True,
            "abstentions_count_for_quorum": False,
            "allow_additional_checkpoints": False,
            "permitted_recorder_workspace_roles": ["owner"],
            "permitted_recorder_user_ids": [],
            "minimum_assigned_approvers": 0,
            "minimum_independent_approvers": 0,
            "quorum": 0,
            "minimum_affirmative_votes": 0,
            "required_checkpoints": [],
        }
        await session.commit()

    authority = await test_client.get(
        f"/v1/deals/{deal_id}/decision-authority",
        headers=auth_headers(),
        params={"decision_gate_type": "final"},
    )
    assert authority.status_code == 200, authority.text
    assert authority.json()["mode"] == "authorized_principal"

    monkeypatch.setattr(
        "cyrenza.vault.storage.store_artifact",
        AsyncMock(return_value=("artifacts/test/principal", "https://signed/principal")),
    )
    package = await test_client.post(
        f"/v1/deals/{deal_id}/decision-packages",
        headers=auth_headers(),
        json={
            "underwriting_run_id": run_id,
            "recommendation": "approve",
            "checkpoints": [],
        },
    )
    assert package.status_code == 201, package.text
    assert package.json()["package"]["status"] == "ready_for_decision"
    assert package.json()["checkpoints"] == []
    package_payload = package.json()["package"]
    package_id = package_payload["package_id"]

    await _accept_decision_materials(
        test_client,
        deal_id=deal_id,
        package=package_payload,
    )

    decision = await test_client.post(
        f"/v1/deals/{deal_id}/decision-packages/{package_id}/finalize",
        headers=auth_headers(),
        json={
            "decision": "approved",
            "rationale": "The authorized principal approves the verified acquisition case.",
        },
    )
    assert decision.status_code == 200, decision.text
    recorded = decision.json()["decision"]
    assert recorded["authority_mode"] == "authorized_principal"
    assert recorded["authority_participant_user_ids"] == ["test-user-123"]
    assert recorded["recorded_by_user_id"] == "test-user-123"


@pytest.mark.asyncio
async def test_decision_authority_fails_closed_when_not_configured(test_client) -> None:
    from cyrenza.models import FirmPolicyRuleRow

    deal_id, run_id = await _seed_completed_underwriting(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        rule = await session.get(FirmPolicyRuleRow, "policy-rule-authority-ic-api")
        await session.delete(rule)
        await session.commit()

    authority = await test_client.get(
        f"/v1/deals/{deal_id}/decision-authority",
        headers=auth_headers(),
    )
    assert authority.status_code == 200, authority.text
    assert authority.json()["status"] == "unconfigured"
    assert authority.json()["configured"] is False

    package = await test_client.post(
        f"/v1/deals/{deal_id}/decision-packages",
        headers=auth_headers(),
        json={
            "underwriting_run_id": run_id,
            "recommendation": "approve",
            "checkpoints": [],
        },
    )
    assert package.status_code == 409
    assert "will not invent an approval path" in package.text


@pytest.mark.asyncio
async def test_decision_package_does_not_invent_three_required_scenarios(
    test_client, monkeypatch,
) -> None:
    from unittest.mock import AsyncMock

    from sqlalchemy import delete

    from cyrenza.models import DealUnderwritingScenarioRow

    deal_id, run_id = await _seed_completed_underwriting(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        await session.execute(
            delete(DealUnderwritingScenarioRow).where(
                DealUnderwritingScenarioRow.underwriting_run_id == run_id,
                DealUnderwritingScenarioRow.scenario_name == "upside",
            )
        )
        await session.commit()
    monkeypatch.setattr(
        "cyrenza.vault.storage.store_artifact",
        AsyncMock(return_value=("artifacts/test/two-scenarios", "https://signed/two-scenarios")),
    )
    response = await test_client.post(
        f"/v1/deals/{deal_id}/decision-packages",
        headers=auth_headers(),
        json={
            "underwriting_run_id": run_id,
            "recommendation": "approve",
            "checkpoints": [
                {
                    "name": "Acquisitions Review",
                    "assigned_user_id": "test-user-123",
                },
                {
                    "name": "Investment Committee",
                    "assigned_user_id": "ic-independent-approver",
                },
            ],
        },
    )
    assert response.status_code == 201, response.text
    package = response.json()["package"]
    checkpoints = response.json()["checkpoints"]
    first = await test_client.patch(
        f"/v1/deals/{deal_id}/decision-packages/{package['package_id']}/checkpoints/{checkpoints[0]['checkpoint_id']}",
        headers=auth_headers(),
        json={
            "decision": "approved",
            "note": "Acquisitions approves the two required cases.",
        },
    )
    assert first.status_code == 200, first.text
    second = await test_client.patch(
        f"/v1/deals/{deal_id}/decision-packages/{package['package_id']}/checkpoints/{checkpoints[1]['checkpoint_id']}",
        headers=auth_headers(user_id="ic-independent-approver", role="user"),
        json={
            "decision": "approved",
            "note": "Committee approves the policy-compliant case set.",
        },
    )
    assert second.status_code == 200, second.text
    await _accept_decision_materials(
        test_client,
        deal_id=deal_id,
        package=package,
    )
    final = await test_client.post(
        f"/v1/deals/{deal_id}/decision-packages/{package['package_id']}/finalize",
        headers=auth_headers(),
        json={
            "decision": "approved",
            "rationale": "The authority approves the analysis required by the effective Firm Policy.",
        },
    )
    assert final.status_code == 200, final.text
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        from cyrenza.models import DealUnderwritingPrecedentRow

        precedent = await session.scalar(
            select(DealUnderwritingPrecedentRow).where(
                DealUnderwritingPrecedentRow.investment_decision_id
                == final.json()["decision"]["decision_id"],
            )
        )
        assert precedent is not None
        assert precedent.base_metrics
        assert precedent.downside_metrics
        assert precedent.upside_metrics == {}


@pytest.mark.asyncio
async def test_underwriting_precedents_respect_workspace_membership(test_client) -> None:
    from cyrenza.models import (
        UserRow,
        WorkspaceMemberRow,
        WorkspaceRow,
    )

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        user = UserRow(
            id="precedent-reader",
            tenant_id="test-tenant-456",
            email="precedent-reader@cyrenza.test",
            role="user",
            status="active",
            email_verified=True,
        )
        hidden_workspace = WorkspaceRow(
            id="hidden-precedent-workspace",
            tenant_id="test-tenant-456",
            name="Hidden Deals",
            slug="hidden-deals",
            owner_id="test-user-123",
        )
        shared_workspace = WorkspaceRow(
            id="shared-precedent-workspace",
            tenant_id="test-tenant-456",
            name="Shared Deals",
            slug="shared-deals",
            owner_id="test-user-123",
        )
        membership = WorkspaceMemberRow(
            tenant_id="test-tenant-456",
            workspace_id=shared_workspace.id,
            user_id=user.id,
            role="viewer",
        )
        personal_membership = WorkspaceMemberRow(
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            user_id=user.id,
            role="viewer",
        )
        shared = _precedent_row(
            precedent_id="shared-precedent",
            workspace_id=shared_workspace.id,
            deal_id="shared-precedent-deal",
            decision_id="shared-precedent-decision",
            deal_name="Shared Retail Deal",
        )
        hidden = _precedent_row(
            precedent_id="hidden-precedent",
            workspace_id=hidden_workspace.id,
            deal_id="hidden-precedent-deal",
            decision_id="hidden-precedent-decision",
            deal_name="Hidden Retail Deal",
        )
        personal = _precedent_row(
            precedent_id="personal-precedent",
            workspace_id="test-ws-001",
            deal_id="personal-precedent-deal",
            decision_id="personal-precedent-decision",
            deal_name="Personal Retail Deal",
        )
        session.add_all([
            user, hidden_workspace, shared_workspace, membership,
            personal_membership, shared, hidden, personal,
        ])
        await session.commit()

    headers = auth_headers(user_id="precedent-reader", role="user")
    response = await test_client.get(
        "/v1/firm-intelligence/underwriting-precedents",
        headers=headers,
    )
    assert response.status_code == 404
    assert (
        await test_client.get(
            "/v1/firm-intelligence/underwriting-precedents/shared-precedent",
            headers=headers,
        )
    ).status_code == 404
    assert (
        await test_client.get(
            "/v1/firm-intelligence/underwriting-precedents/hidden-precedent",
            headers=headers,
        )
    ).status_code == 404
    assert (
        await test_client.get(
            "/v1/firm-intelligence/underwriting-precedents/personal-precedent",
            headers=headers,
        )
    ).status_code == 404


def _precedent_row(*, precedent_id, workspace_id, deal_id, decision_id, deal_name):
    from cyrenza.models import DealUnderwritingPrecedentRow

    return DealUnderwritingPrecedentRow(
        id=precedent_id,
        tenant_id="test-tenant-456",
        workspace_id=workspace_id,
        deal_id=deal_id,
        underwriting_run_id=f"{precedent_id}-run",
        decision_package_id=f"{precedent_id}-package",
        investment_decision_id=decision_id,
        deal_name=deal_name,
        deal_type="acquisition",
        currency="ZAR",
        purchase_price=25_000_000,
        recommendation="approve",
        decision="approved",
        rationale="Approved on the verified underwriting case.",
        assumptions={},
        base_metrics={"going_in_cap_rate": 0.08, "dscr": 1.3},
        downside_metrics={},
        upside_metrics={},
        source_snapshot={},
        decided_at=datetime.now(UTC),
    )
