"""Work review binds to the production actually submitted, never a later version."""

from unittest.mock import AsyncMock

import pytest
from sqlalchemy import func, select

from cyrenza import models
from cyrenza.models import (
    DeliverableEvaluationRow,
    ProductionDeliverableVersionRow,
    ProfessionalWorkAcceptanceRow,
    ProfessionalWorkRow,
)
from tests.conftest import auth_headers
from tests.test_api_cre_decisions import _seed_completed_underwriting


async def _submitted_decision_work(client, monkeypatch, *, include_analysis=False):
    deal_id, run_id = await _seed_completed_underwriting(client)
    monkeypatch.setattr(
        "cyrenza.vault.storage.store_artifact",
        AsyncMock(return_value=("artifacts/basis.docx", "https://signed/basis.docx")),
    )
    prepared = await client.post(
        f"/v1/deals/{deal_id}/decision-packages",
        headers=auth_headers(),
        json={
            "underwriting_run_id": run_id,
            "recommendation": "approve",
            "checkpoints": [
                {"name": "Acquisitions Review", "assigned_user_id": "test-user-123"},
                {"name": "Investment Committee", "assigned_user_id": "ic-independent-approver"},
            ],
        },
    )
    assert prepared.status_code == 201, prepared.text
    package = prepared.json()["package"]
    work_id = prepared.json()["materials_position"]["professional_work_id"]
    if include_analysis:
        from cyrenza.models import ProfessionalWorkComponentRow

        factory = client._transport.app.state.session_factory_test
        async with factory() as session:
            session.add(ProfessionalWorkComponentRow(
                tenant_id="test-tenant-456", workspace_id="test-ws-001",
                professional_work_id=work_id, component_type="analysis",
                analysis_run_id=run_id, role="supporting", created_by_user_id="test-user-123",
            ))
            await session.commit()
    detail = await client.get(f"/v1/professional-work/{work_id}", headers=auth_headers())
    submitted = await client.post(
        f"/v1/professional-work/{work_id}/submit",
        headers=auth_headers(),
        json={
            "expected_version": detail.json()["professional_work"]["version"],
            "note": "Review this exact decision-materials production.",
        },
    )
    assert submitted.status_code == 200, submitted.text
    return deal_id, package, submitted.json()["professional_work"]


async def _accept_work(client, work):
    return await client.post(
        f"/v1/professional-work/{work['professional_work_id']}/acceptances",
        headers=auth_headers(),
        json={
            "expected_version": work["version"],
            "decision": "accepted",
            "note": "Accept only the exact body of work I reviewed.",
            "unresolved_material_matters": [],
            "reviewer_role": "Client professional",
            "authority_source": "Authenticated review",
        },
    )


@pytest.mark.asyncio
async def test_submitted_work_pins_output_and_blocks_new_production(test_client, monkeypatch):
    deal_id, package, work = await _submitted_decision_work(test_client, monkeypatch)
    revisions = await test_client.get(
        f"/v1/professional-work/{work['professional_work_id']}/revisions",
        headers=auth_headers(),
    )
    snapshot = revisions.json()[0]["snapshot"]
    versions = snapshot["production_basis"]["deliverable_versions"]
    assert versions[0]["version_id"] == package["production_version_id"]
    assert versions[0]["artifact_id"] == package["memo_artifact_id"]
    changed = await test_client.post(
        f"/v1/deals/{deal_id}/production-deliverables/{package['production_deliverable_id']}/versions",
        headers=auth_headers(),
        json={"artifact_id": package["memo_artifact_id"], "produced_by": "cyrenza"},
    )
    assert changed.status_code == 409, changed.text
    assert "Work" in changed.text
    detail = await test_client.get(
        f"/v1/professional-work/{work['professional_work_id']}",
        headers=auth_headers(),
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["professional_work"]["status"] == "in_review"


@pytest.mark.asyncio
async def test_analysis_reports_its_real_owner_not_a_supporting_assignment(test_client, monkeypatch):
    deal_id, package, work = await _submitted_decision_work(
        test_client,
        monkeypatch,
        include_analysis=True,
    )
    response = await test_client.get(
        f"/v1/deals/{deal_id}/analysis/runs/{package['underwriting_run_id']}",
        headers=auth_headers(),
    )
    assert response.status_code == 200, response.text
    assert response.json()["run"]["run_id"] == package["underwriting_run_id"]
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        stored = await db.get(models.DealUnderwritingRunRow, package["underwriting_run_id"])
        assert response.json()["run"]["professional_work_id"] == stored.professional_work_id
        assert stored.professional_work_id != work["professional_work_id"]

    wrong_owner = await test_client.get(
        f"/v1/professional-work/{work['professional_work_id']}"
        f"/analysis/runs/{package['underwriting_run_id']}",
        headers=auth_headers(),
    )
    assert wrong_owner.status_code == 404


@pytest.mark.asyncio
async def test_work_review_rejects_replaced_or_changed_production(test_client, monkeypatch):
    _, package, work = await _submitted_decision_work(test_client, monkeypatch)
    factory = test_client._transport.app.state.session_factory_test
    # Simulate a stale worker/producer bypassing the public mutation guard.
    async with factory() as session:
        original = await session.get(ProductionDeliverableVersionRow, package["production_version_id"])
        session.add(ProductionDeliverableVersionRow(
            tenant_id=original.tenant_id,
            workspace_id=original.workspace_id,
            deliverable_id=original.deliverable_id,
            version=original.version + 1,
            status="produced",
            artifact_id=original.artifact_id,
            source_snapshot=original.source_snapshot,
            output_snapshot={"context": {"changed_after_submission": True}},
            policy_version_ids=original.policy_version_ids,
            production_metadata={},
            produced_by="cyrenza",
            created_by_user_id="test-user-123",
        ))
        await session.commit()
    accepted = await _accept_work(test_client, work)
    assert accepted.status_code == 409, accepted.text
    assert "changed since submission" in accepted.text
    async with factory() as session:
        assert await session.scalar(select(func.count()).select_from(
            ProfessionalWorkAcceptanceRow,
        )) == 0
        assert await session.scalar(select(func.count()).select_from(
            DeliverableEvaluationRow,
        ).where(DeliverableEvaluationRow.evaluation_type == "professional_judgment")) == 0


@pytest.mark.asyncio
async def test_decision_readiness_requires_immutable_acceptance_not_status(test_client, monkeypatch):
    deal_id, package, work = await _submitted_decision_work(test_client, monkeypatch)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        row = await session.get(ProfessionalWorkRow, work["professional_work_id"])
        row.status = "accepted"
        await session.commit()
    detail = await test_client.get(
        f"/v1/deals/{deal_id}/decision-packages/{package['package_id']}", headers=auth_headers(),
    )
    assert detail.status_code == 200, detail.text
    position = detail.json()["materials_position"]
    assert position["ready_for_authority"] is False
    assert any("immutably accepted" in reason for reason in position["blocking_reasons"])


@pytest.mark.asyncio
async def test_work_review_rejects_changed_analysis_without_a_new_component_id(test_client, monkeypatch):
    from cyrenza.models import DealUnderwritingRunRow

    _, _, work = await _submitted_decision_work(test_client, monkeypatch, include_analysis=True)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        analysis = await session.get(DealUnderwritingRunRow, "underwriting-run-ic-api")
        analysis.metrics = {"net_operating_income": 9_999_999}
        await session.commit()
    accepted = await _accept_work(test_client, work)
    assert accepted.status_code == 409, accepted.text
    assert "changed since submission" in accepted.text


@pytest.mark.asyncio
async def test_decision_rechecks_content_of_already_accepted_output(test_client, monkeypatch):
    from tests.test_api_cre_decisions import _accept_decision_materials

    deal_id, package, _ = await _submitted_decision_work(test_client, monkeypatch)
    await _accept_decision_materials(test_client, deal_id=deal_id, package=package)
    route = f"/v1/deals/{deal_id}/decision-packages/{package['package_id']}"
    ready = await test_client.get(route, headers=auth_headers())
    assert ready.json()["materials_position"]["ready_for_authority"] is True
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        version = await session.get(ProductionDeliverableVersionRow, package["production_version_id"])
        version.output_snapshot = {"context": {"changed_after_acceptance": True}}
        await session.commit()
    changed = await test_client.get(route, headers=auth_headers())
    position = changed.json()["materials_position"]
    assert position["ready_for_authority"] is False
    assert any("changed after Work acceptance" in reason for reason in position["blocking_reasons"])


@pytest.mark.asyncio
@pytest.mark.parametrize("work_status", ["in_review", "accepted", "cancelled"])
async def test_schedule_production_obeys_owning_work_lock_but_comments_remain_available(test_client, work_status):
    from cyrenza.tools.base import ToolContext
    from cyrenza.tools.review_tools import TabularOperationsTool
    from cyrenza.tools.tabular import TabularTool
    from tests.test_api_cre_tabular import _deal_with_documents

    deal_id, _ = await _deal_with_documents(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        created = await TabularOperationsTool().safe_execute(
            {
                "action": "create",
                "title": "Lease schedule",
                "purpose": "Establish the current lease schedule.",
                "row_subject_type": "document",
                "columns": [
                    {
                        "key": "document",
                        "label": "Document",
                        "mode": "manual",
                        "data_type": "text",
                    }
                ],
            },
            ToolContext(
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                user_id="test-user-123",
                deal_id=deal_id,
                db=session,
                redis=AsyncMock(),
                tenant_role="admin",
                enforce_authorization=True,
            ),
        )
        assert created.is_error is False, created.error_message
        tabular_id = created.data["tabular_id"]
        table = await session.get(models.TabularTableRow, tabular_id)
        assert table is not None
        work = await session.get(ProfessionalWorkRow, table.professional_work_id)
        work.status = work_status
        await session.commit()
    route = f"/v1/tabular/{tabular_id}"
    for suffix, body in (
        ("columns", {"key": "rent", "label": "Rent", "mode": "manual", "data_type": "money"}),
        ("runs", {"idempotency_key": "cannot-replace-accepted-schedule"}),
    ):
        result = await test_client.post(f"{route}/{suffix}", headers=auth_headers(), json=body)
        assert result.status_code == 409, result.text
        assert "owning Work" in result.text
    detail = await test_client.get(route, headers=auth_headers())
    assert detail.json()["capabilities"]["can_run"] is False
    comment = await test_client.post(f"{route}/comments", headers=auth_headers(), json={
        "body": "A review note does not change the accepted production.",
    })
    assert comment.status_code == 201, comment.text
    async with factory() as session:
        result = await TabularTool().safe_execute({"action": "compose", "tabular_id": tabular_id}, ToolContext(
            tenant_id="test-tenant-456", workspace_id="test-ws-001", user_id="test-user-123",
            deal_id=deal_id, db=session, redis=AsyncMock(), tenant_role="admin", enforce_authorization=True,
        ))
        assert result.is_error
        assert "owning Work" in result.error_message


@pytest.mark.asyncio
async def test_internal_decision_service_cannot_bypass_material_acceptance(test_client, monkeypatch):
    from cyrenza.cre.decision_packages import (
        DecisionPackageConflictError,
        finalize_investment_decision,
    )
    from cyrenza.models import DealDecisionPackageRow, DealInvestmentDecisionRow, DealRow

    deal_id, package, _ = await _submitted_decision_work(test_client, monkeypatch)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        deal = await session.get(DealRow, deal_id)
        package_row = await session.get(DealDecisionPackageRow, package["package_id"])
        with pytest.raises(DecisionPackageConflictError, match="Professional Work must be accepted"):
            await finalize_investment_decision(
                session, deal=deal, package=package_row, user_id="test-user-123",
                recorder_workspace_role="owner", decision="approved",
                rationale="This internal caller must obey the same authority boundary.", conditions=[],
            )
        assert await session.scalar(select(func.count()).select_from(DealInvestmentDecisionRow)) == 0
