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
        DealRow,
        DealUnderwritingRunRow,
        DealUnderwritingScenarioRow,
        PropertyRow,
        UserRow,
        WorkspaceMemberRow,
    )

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        from cyrenza.models import WorkspaceRow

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
        session.add_all([
            property_row, deal, run, approver, approver_membership,
        ])
        await session.flush()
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
    decision = final.json()["decision"]
    assert decision["decision"] == "conditional"
    assert decision["decided_by_user_id"] == "test-user-123"

    detail = await test_client.get(
        f"/v1/deals/{deal_id}/decision-packages/{package_id}",
        headers=auth_headers(),
    )
    assert detail.status_code == 200
    assert detail.json()["decision"]["decision_id"] == decision["decision_id"]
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
        assert deal.stage == "committee"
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
    assert precedents.status_code == 200, precedents.text
    assert precedents.json()["count"] == 1
    precedent_summary = precedents.json()["precedents"][0]
    assert precedent_summary["base_metrics"]["net_operating_income"] == 2_400_000
    precedent_id = precedent_summary["precedent_id"]

    precedent_detail = await test_client.get(
        f"/v1/firm-intelligence/underwriting-precedents/{precedent_id}",
        headers=auth_headers(),
    )
    assert precedent_detail.status_code == 200
    assert precedent_detail.json()["source_links"] == {
        "underwriting_run_id": run_id,
        "decision_package_id": package_id,
        "investment_decision_id": decision["decision_id"],
        "model_artifact_id": None,
        "memo_artifact_id": artifact_id,
    }
    assert precedent_detail.json()["source_snapshot"]["rent_roll"][
        "vault_file_id"
    ] == "file-ic-rent-roll"

    intelligence = await test_client.get(
        "/v1/firm-intelligence/records",
        headers=auth_headers(),
        params={"deal_id": deal_id},
    )
    assert intelligence.status_code == 200, intelligence.text
    assert {
        row["record_type"] for row in intelligence.json()["records"]
    } == {
        "decision", "assumption", "benchmark", "risk", "criteria",
        "relationship",
    }
    decision_record = next(
        row for row in intelligence.json()["records"]
        if row["record_type"] == "decision"
    )
    assert decision_record["source_links"]["investment_decision_id"] == decision[
        "decision_id"
    ]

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
    assert outcome.status_code == 201, outcome.text
    outcome_record = outcome.json()["record"]
    assert outcome_record["record_type"] == "outcome"
    assert outcome_record["content"]["approved_metrics"][
        "net_operating_income"
    ] == 2_400_000
    assert outcome_record["content"]["variances"][
        "net_operating_income"
    ] == 150_000

    refreshed = await test_client.get(
        "/v1/firm-intelligence/records",
        headers=auth_headers(),
        params={"deal_id": deal_id},
    )
    assert {
        row["record_type"] for row in refreshed.json()["records"]
    } == {
        "decision", "assumption", "benchmark", "risk", "criteria",
        "relationship", "outcome",
    }

    comparables = await test_client.get(
        "/v1/deals/deal-comparable-target/comparable-precedents",
        headers=auth_headers(),
    )
    assert comparables.status_code == 200, comparables.text
    assert comparables.json()["count"] == 1
    comparable = comparables.json()["precedents"][0]
    assert comparable["precedent_id"] == precedent_id
    assert comparable["comparability_score"] == 11.0
    assert comparable["match_reasons"] == [
        "same deal type",
        "same asset class",
        "same city",
        "same region",
        "same country",
        "purchase price within 10%",
    ]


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
        "checkpoints": [{
            "name": "Investment Committee",
            "assigned_user_id": "ic-independent-approver",
        }],
    }
    blocked = await test_client.post(
        f"/v1/deals/{deal_id}/decision-packages",
        headers=auth_headers(),
        json=minimal,
    )
    assert blocked.status_code == 409
    assert "must be approved" in blocked.text

    review = await test_client.post(
        f"/v1/deals/{deal_id}/underwriting/runs/{run_id}/review",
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
    assert response.status_code == 200
    assert [row["precedent_id"] for row in response.json()["precedents"]] == [
        "shared-precedent",
    ]
    assert (
        await test_client.get(
            "/v1/firm-intelligence/underwriting-precedents/shared-precedent",
            headers=headers,
        )
    ).status_code == 200
    assert (
        await test_client.get(
            "/v1/firm-intelligence/underwriting-precedents/hidden-precedent",
            headers=headers,
        )
    ).status_code == 403
    assert (
        await test_client.get(
            "/v1/firm-intelligence/underwriting-precedents/personal-precedent",
            headers=headers,
        )
    ).status_code == 403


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
