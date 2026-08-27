"""End-to-end backend acceptance for the two added CRE transaction families."""
from __future__ import annotations

import pytest

from tests.conftest import auth_headers


async def _create_deal(test_client, *, name: str, deal_type: str) -> str:
    property_response = await test_client.post(
        "/v1/properties",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": f"{name} Property",
            "asset_class": "office",
            "city": "Johannesburg",
            "currency": "ZAR",
        },
    )
    response = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "property_id": property_response.json()["property"]["property_id"],
            "name": name,
            "deal_type": deal_type,
            "currency": "ZAR",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["deal"]["deal_id"]


async def _link_document(
    test_client, *, deal_id: str, file_id: str, kind: str,
) -> str:
    from cyrenza.models import VaultFileRow

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        session.add(VaultFileRow(
            id=file_id,
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename=f"{kind}.xlsx",
            document_type="xlsx",
            size_bytes=256,
            storage_path=f"test/{kind}.xlsx",
            status="ready",
            security_status="clean",
            owner_id="test-user-123",
        ))
        await session.commit()
    response = await test_client.post(
        f"/v1/deals/{deal_id}/documents",
        headers=auth_headers(),
        json={
            "vault_file_id": file_id,
            "document_kind": kind,
            "is_primary": True,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["document"]["document_id"]


async def _replace_and_approve(
    test_client, *, deal_id: str, table_name: str,
    document_id: str, rows: list[dict],
) -> None:
    governed_rows = [
        {
            **row,
            "source_locator": row.get("source_locator") or {
                "sheet": table_name,
                "row": position + 1,
            },
            "confidence": row.get("confidence", 0.99),
        }
        for position, row in enumerate(rows, start=1)
    ]
    response = await test_client.put(
        f"/v1/deals/{deal_id}/review-tables/{table_name}",
        headers=auth_headers(),
        json={"deal_document_id": document_id, "rows": governed_rows},
    )
    assert response.status_code == 200, response.text
    review = await test_client.post(
        f"/v1/deals/{deal_id}/review-tables/{table_name}/review",
        headers=auth_headers(),
        json={
            "row_ids": [row["row_id"] for row in response.json()["rows"]],
            "review_status": "approved",
        },
    )
    assert review.status_code == 200, review.text


@pytest.mark.asyncio
async def test_lease_transaction_review_analysis_and_schema(
    test_client, monkeypatch,
) -> None:
    deal_id = await _create_deal(
        test_client, name="Anchor Renewal", deal_type="lease_transaction",
    )
    document_id = await _link_document(
        test_client,
        deal_id=deal_id,
        file_id="flow-lease-proposal",
        kind="lease_proposal",
    )
    await _replace_and_approve(
        test_client,
        deal_id=deal_id,
        table_name="lease-proposals",
        document_id=document_id,
        rows=[{
            "record_key": "approved-proposal",
            "values": {
                "tenant": "Anchor Tenant",
                "space": "Level 3",
                "rentable_area": 1200,
                "term_months": 60,
                "base_rent_monthly": 120000,
                "annual_escalation_rate": 0.05,
                "free_rent_months": 3,
                "tenant_improvement_allowance": 500000,
                "leasing_commission": 200000,
                "proposal_status": "agreed",
            },
        }],
    )

    async def _store(**kwargs):
        return "artifacts/test/lease-analysis.xlsx", "https://signed/lease-analysis.xlsx"

    monkeypatch.setattr("cyrenza.vault.storage.store_artifact", _store)
    schema = await test_client.get(
        f"/v1/deals/{deal_id}/analysis/input-schema",
        headers=auth_headers(),
    )
    assert schema.status_code == 200, schema.text
    assert schema.json()["title"] == "Lease economics"
    run = await test_client.post(
        f"/v1/deals/{deal_id}/analysis/runs",
        headers=auth_headers(),
        json={
            "recovery_income_monthly": 10000,
            "landlord_operating_cost_monthly": 4000,
            "discount_rate": 0.10,
        },
    )
    assert run.status_code == 201, run.text
    assert run.json()["run"]["metrics"]["net_present_value"] > 0
    assert set(run.json()["run"]["source_snapshot"]) == {
        "lease_terms", "review_table:lease-proposals",
    }
    detail = await test_client.get(
        f"/v1/deals/{deal_id}", headers=auth_headers(),
    )
    capabilities = detail.json()["capabilities"]
    assert capabilities["analysis_title"] == "Lease economics"
    assert capabilities["decision_label"] == "Lease approval"
    assert capabilities["can_run_analysis"] is True


@pytest.mark.asyncio
async def test_workout_requires_reviewed_debt_and_runs_recovery_analysis(
    test_client, monkeypatch,
) -> None:
    from cyrenza.cre.review_validation import apply_core_row_validation
    from cyrenza.models import DealDocumentRow, OperatingStatementLineRow

    deal_id = await _create_deal(
        test_client, name="Office Loan Workout", deal_type="workout",
    )
    documents = {}
    for kind in ("loan_agreement", "operating_statement", "appraisal"):
        documents[kind] = await _link_document(
            test_client,
            deal_id=deal_id,
            file_id=f"flow-workout-{kind}",
            kind=kind,
        )
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        statement = await session.get(
            DealDocumentRow, documents["operating_statement"],
        )
        statement.extraction_status = "extracted"
        statement.review_status = "approved"
        appraisal = await session.get(
            DealDocumentRow, documents["appraisal"],
        )
        appraisal.extraction_status = "extracted"
        appraisal.review_status = "approved"
        operating_row = OperatingStatementLineRow(
            tenant_id="test-tenant-456",
            deal_id=deal_id,
            deal_document_id=statement.id,
            record_key="current-noi",
            statement_basis="actual",
            line_item="Net operating income",
            normalized_category="net_operating_income",
            amount=2500000,
            currency="ZAR",
            normalized_amount=2500000,
            source_locator={"sheet": "Operating Statement", "row": 2},
            confidence=0.99,
            review_status="approved",
            reviewed_by_user_id="test-user-123",
        )
        assert apply_core_row_validation(
            operating_row, "operating_statement",
        ) == "passed"
        session.add(operating_row)
        await session.commit()
    await _replace_and_approve(
        test_client,
        deal_id=deal_id,
        table_name="debt-terms",
        document_id=documents["loan_agreement"],
        rows=[{
            "record_key": "senior-loan",
            "values": {
                "facility": "Senior term loan",
                "lender": "Institutional Lender",
                "loan_amount": 30000000,
                "interest_rate": 0.08,
                "amortisation_years": 25,
                "maturity_date": "2026-12-31",
                "status": "defaulted",
            },
        }],
    )

    async def _store(**kwargs):
        return "artifacts/test/workout-analysis.xlsx", "https://signed/workout-analysis.xlsx"

    monkeypatch.setattr("cyrenza.vault.storage.store_artifact", _store)
    run = await test_client.post(
        f"/v1/deals/{deal_id}/analysis/runs",
        headers=auth_headers(),
        json={
            "accrued_interest": 1000000,
            "collateral_value": 26000000,
            "current_noi": 2500000,
            "current_annual_debt_service": 3000000,
            "borrower_cash_contribution": 2000000,
            "extension_months": 24,
            "enforcement_cost_rate": 0.08,
            "time_to_recovery_months": 18,
            "recovery_discount_rate": 0.12,
            "guarantor_recovery": 500000,
        },
    )
    assert run.status_code == 201, run.text
    metrics = run.json()["run"]["metrics"]
    assert metrics["total_exposure"] == 31000000
    assert metrics["preferred_strategy"] in {"modification", "enforcement"}
    assert metrics["recovery_rate"] > 0
    detail = await test_client.get(
        f"/v1/deals/{deal_id}", headers=auth_headers(),
    )
    assert detail.json()["capabilities"]["analysis_title"] == (
        "Workout and recovery analysis"
    )
    assert detail.json()["capabilities"]["decision_label"] == "Workout decision"


@pytest.mark.asyncio
async def test_outcome_schema_is_transaction_specific(test_client) -> None:
    deal_id = await _create_deal(
        test_client, name="Lease Outcome Schema", deal_type="lease_transaction",
    )
    schema = await test_client.get(
        f"/v1/deals/{deal_id}/outcomes/input-schema",
        headers=auth_headers(),
    )
    assert schema.status_code == 200, schema.text
    assert schema.json()["deal_type"] == "lease_transaction"
    assert {field["name"] for field in schema.json()["fields"]} >= {
        "actual_monthly_base_rent", "actual_landlord_investment",
        "actual_net_effective_rent",
    }
