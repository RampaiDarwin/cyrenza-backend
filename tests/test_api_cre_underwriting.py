"""Deal-native acquisition underwriting workflow acceptance tests."""
from __future__ import annotations

import io
from datetime import date
from unittest.mock import AsyncMock

import pytest
from openpyxl import load_workbook
from sqlalchemy import func, select

from tests.conftest import auth_headers


@pytest.mark.asyncio
async def test_refinance_uses_its_own_deterministic_engine(
    test_client,
) -> None:
    created = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Lund Pointe Refinance",
            "deal_type": "refinance",
            "subject_label": "Lund Pointe existing loan",
            "currency": "ZAR",
            "headline_amount_type": "payoff_amount",
            "headline_amount": 25_000_000,
        },
    )
    assert created.status_code == 201, created.text
    deal_id = created.json()["deal"]["deal_id"]
    assert created.json()["capabilities"]["can_run_underwriting"] is True
    assert created.json()["capabilities"]["underwriting_engine"] == "refinance"
    assert created.json()["capabilities"]["underwriting_unavailable_reason"] is None

    response = await test_client.post(
        f"/v1/deals/{deal_id}/underwriting/runs",
        headers=auth_headers(),
        json={
            "cap_rate": "0.08",
            "annual_rate": "0.09",
            "current_debt_balance": 10_000_000,
        },
    )
    assert response.status_code == 409, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "underwriting_not_ready"
    failed = {
        item["name"] for item in detail["readiness"]["checks"]
        if not item["passed"]
    }
    assert {"rent_roll", "operating_statement"} <= failed

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        from cyrenza.models import DealUnderwritingRunRow

        count = int(await session.scalar(
            select(func.count()).select_from(DealUnderwritingRunRow).where(
                DealUnderwritingRunRow.deal_id == deal_id,
            ),
        ) or 0)
    assert count == 1


async def _seed_underwriting_deal(test_client, *, material_variance=False) -> str:
    from cyrenza.cre.review_validation import apply_core_row_validation
    from cyrenza.models import (
        DealDocumentRow,
        DealRow,
        DealVarianceRow,
        OperatingStatementLineRow,
        PropertyRow,
        RentRollEntryRow,
        VaultFileRow,
    )

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        property_row = PropertyRow(
            id="property-underwriting-api",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Lund Pointe Plaza",
            asset_class="retail",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        deal = DealRow(
            id="deal-underwriting-api",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=property_row.id,
            name="Lund Pointe Acquisition",
            deal_type="acquisition",
            stage="screening",
            currency="ZAR",
            target_price=30_000_000,
            created_by_user_id="test-user-123",
        )
        rent_file = VaultFileRow(
            id="file-underwriting-rent",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="rent-roll.xlsx",
            document_type="xlsx",
            size_bytes=100,
            storage_path="test/rent-roll.xlsx",
            status="ready",
            security_status="clean",
            owner_id="test-user-123",
        )
        t12_file = VaultFileRow(
            id="file-underwriting-t12",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="t12.xlsx",
            document_type="xlsx",
            size_bytes=100,
            storage_path="test/t12.xlsx",
            status="ready",
            security_status="clean",
            owner_id="test-user-123",
        )
        rent_document = DealDocumentRow(
            id="document-underwriting-rent",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            vault_file_id=rent_file.id,
            document_kind="rent_roll",
            as_of_date=date(2026, 6, 30),
            extraction_status="extracted",
            is_primary=True,
            linked_by_user_id="test-user-123",
        )
        t12_document = DealDocumentRow(
            id="document-underwriting-t12",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            vault_file_id=t12_file.id,
            document_kind="operating_statement",
            extraction_status="extracted",
            is_primary=True,
            linked_by_user_id="test-user-123",
        )
        session.add_all([
            property_row, deal, rent_file, t12_file, rent_document, t12_document,
        ])
        await session.flush()
        rent_rows = [
            RentRollEntryRow(
                tenant_id="test-tenant-456",
                deal_id=deal.id,
                deal_document_id=rent_document.id,
                record_key="suite-100",
                suite="100",
                tenant_name="MegaBank Corp",
                occupancy_status="occupied",
                rentable_area=4500,
                area_unit="sqm",
                base_rent_monthly=150000,
                base_rent_annual=1800000,
                lease_expiration_date=date(2028, 6, 30),
                source_locator={"sheet": "Rent Roll", "row": 2},
                confidence=0.99,
                review_status="approved",
            ),
            RentRollEntryRow(
                tenant_id="test-tenant-456",
                deal_id=deal.id,
                deal_document_id=rent_document.id,
                record_key="suite-101",
                suite="101",
                tenant_name="Local Dentist",
                occupancy_status="occupied",
                rentable_area=2500,
                area_unit="sqm",
                base_rent_monthly=75000,
                base_rent_annual=900000,
                lease_expiration_date=date(2030, 6, 30),
                source_locator={"sheet": "Rent Roll", "row": 3},
                confidence=0.99,
                review_status="approved",
            ),
            RentRollEntryRow(
                tenant_id="test-tenant-456",
                deal_id=deal.id,
                deal_document_id=rent_document.id,
                record_key="suite-102",
                suite="102",
                tenant_name=None,
                occupancy_status="vacant",
                rentable_area=1500,
                area_unit="sqm",
                market_rent_monthly=50000,
                source_locator={"sheet": "Rent Roll", "row": 4},
                confidence=0.99,
                review_status="approved",
            ),
        ]
        for row in rent_rows:
            assert apply_core_row_validation(row, "rent_roll") == "passed"
        session.add_all(rent_rows)
        categories = {
            "property_tax": 500000,
            "insurance": 100000,
            "utilities": 150000,
            "repairs_maintenance": 200000,
            "property_management": 100000,
            "administrative": 100000,
            "reserves": 50000,
            "other_income": 200000,
        }
        statement_rows = [
            OperatingStatementLineRow(
                tenant_id="test-tenant-456",
                deal_id=deal.id,
                deal_document_id=t12_document.id,
                record_key=f"line-{position}",
                line_item=category.replace("_", " ").title(),
                normalized_category=category,
                amount=amount,
                normalized_amount=amount,
                currency="ZAR",
                source_locator={"sheet": "T12", "row": position + 1},
                confidence=0.99,
                review_status="approved",
            )
            for position, (category, amount) in enumerate(categories.items(), start=1)
        ]
        for row in statement_rows:
            assert apply_core_row_validation(row, "operating_statement") == "passed"
        session.add_all(statement_rows)
        if material_variance:
            session.add(DealVarianceRow(
                tenant_id="test-tenant-456",
                deal_id=deal.id,
                category="lease_vs_rent_roll",
                canonical_key="100:base_rent_monthly",
                left_label="Lease rent",
                right_label="Rent roll rent",
                left_value={"value": "140000"},
                right_value={"value": "150000"},
                financial_impact=120000,
                currency="ZAR",
                materiality="material",
                status="open",
            ))
        await session.commit()
    return deal.id


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("deal_type", "request_body", "expected_metric"),
    [
        (
            "refinance",
            {"cap_rate": "0.08", "annual_rate": "0.09", "current_debt_balance": 10_000_000},
            "net_proceeds",
        ),
        (
            "debt_placement",
            {"cap_rate": "0.08", "annual_rate": "0.09", "requested_loan_amount": 20_000_000},
            "binding_constraint",
        ),
        (
            "disposition",
            {"sale_price": 40_000_000, "current_debt_balance": 10_000_000},
            "net_sale_proceeds",
        ),
        (
            "asset_review",
            {"cap_rate": "0.08", "current_debt_balance": 10_000_000},
            "refinance_capacity",
        ),
    ],
)
async def test_non_acquisition_engines_persist_complete_source_linked_runs(
    test_client, monkeypatch, deal_type, request_body, expected_metric,
) -> None:
    from cyrenza.models import DealRow

    deal_id = await _seed_underwriting_deal(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        deal = await session.get(DealRow, deal_id)
        deal.deal_type = deal_type
        deal.name = f"Lund Pointe {deal_type.replace('_', ' ').title()}"
        await session.commit()

    stored = {}

    async def _store(**kwargs):
        stored.update(kwargs)
        return f"artifacts/test/{deal_type}.xlsx", f"https://signed/{deal_type}.xlsx"

    monkeypatch.setattr("cyrenza.vault.storage.store_artifact", _store)
    response = await test_client.post(
        f"/v1/deals/{deal_id}/underwriting/runs",
        headers=auth_headers(),
        json=request_body,
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["run"]["status"] == "completed"
    assert payload["run"]["readiness"]["engine"] == deal_type
    assert expected_metric in payload["run"]["metrics"]
    assert set(payload["run"]["source_snapshot"]) == {
        "rent_roll", "operating_statement",
    }
    assert {row["scenario_name"] for row in payload["scenarios"]} == {
        "base", "downside", "upside",
    }
    assert payload["artifact"]["metadata"]["engine"] == deal_type
    workbook = load_workbook(io.BytesIO(stored["content"]))
    assert workbook.sheetnames[:4] == [
        "Assumptions", "Scenario Summary", "Sources", "Review",
    ]
    expected_depth_sheet = {
        "refinance": "Lender Comparison",
        "debt_placement": "Lender Comparison",
        "disposition": "Bid Comparison",
        "asset_review": "Hold Cash Flow",
    }[deal_type]
    assert expected_depth_sheet in workbook.sheetnames

    schema = await test_client.get(
        f"/v1/deals/{deal_id}/underwriting/input-schema",
        headers=auth_headers(),
    )
    assert schema.status_code == 200, schema.text
    assert schema.json()["engine"] == deal_type
    required_fields = {
        row["name"] for row in schema.json()["fields"] if row["required"]
    }
    assert required_fields <= set(request_body)


@pytest.mark.asyncio
async def test_development_engine_uses_construction_budget_and_persists_model(
    test_client, monkeypatch,
) -> None:
    from cyrenza.models import DealDocumentRow, DealRow, VaultFileRow

    deal_id = await _seed_underwriting_deal(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        deal = await session.get(DealRow, deal_id)
        deal.deal_type = "development"
        deal.name = "Lund Pointe Development"
        budget_file = VaultFileRow(
            id="file-development-budget",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="development-budget.xlsx",
            document_type="xlsx",
            size_bytes=100,
            storage_path="test/development-budget.xlsx",
            status="ready",
            security_status="clean",
            owner_id="test-user-123",
        )
        budget_document = DealDocumentRow(
            id="document-development-budget",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal_id,
            vault_file_id=budget_file.id,
            document_kind="construction_budget",
            extraction_status="extracted",
            review_status="approved",
            is_primary=True,
            linked_by_user_id="test-user-123",
        )
        session.add_all([budget_file, budget_document])
        await session.commit()

    budget = await test_client.put(
        f"/v1/deals/{deal_id}/review-tables/development-budget",
        headers=auth_headers(),
        json={
            "deal_document_id": "document-development-budget",
            "rows": [
                    {
                        "record_key": "land",
                    "values": {
                        "category": "Land",
                        "line_item": "Land acquisition",
                            "revised_budget": 10_000_000,
                        },
                        "source_locator": {"sheet": "Budget", "row": 2},
                        "confidence": 0.99,
                    },
                {
                    "record_key": "hard-costs",
                    "values": {
                        "category": "Hard costs",
                        "line_item": "Building works",
                            "revised_budget": 50_000_000,
                        },
                        "source_locator": {"sheet": "Budget", "row": 3},
                        "confidence": 0.99,
                    },
                {
                    "record_key": "soft-costs",
                    "values": {
                        "category": "Soft costs",
                        "line_item": "Professional fees",
                            "revised_budget": 10_000_000,
                        },
                        "source_locator": {"sheet": "Budget", "row": 4},
                        "confidence": 0.99,
                    },
            ],
        },
    )
    assert budget.status_code == 200, budget.text
    reviewed = await test_client.post(
        f"/v1/deals/{deal_id}/review-tables/development-budget/review",
        headers=auth_headers(),
        json={
            "row_ids": [row["row_id"] for row in budget.json()["rows"]],
            "review_status": "approved",
        },
    )
    assert reviewed.status_code == 200, reviewed.text

    stored = {}

    async def _store(**kwargs):
        stored.update(kwargs)
        return "artifacts/test/development.xlsx", "https://signed/development.xlsx"

    monkeypatch.setattr("cyrenza.vault.storage.store_artifact", _store)
    response = await test_client.post(
        f"/v1/deals/{deal_id}/underwriting/runs",
        headers=auth_headers(),
        json={
            "land_cost": 10_000_000,
            "hard_costs": 50_000_000,
            "soft_costs": 10_000_000,
            "stabilized_noi": 8_000_000,
            "stabilized_cap_rate": "0.08",
            "total_area": 10_000,
        },
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert set(payload["run"]["source_snapshot"]) == {
        "construction_budget", "review_table:development-budget",
    }
    assert payload["run"]["metrics"]["capitalised_interest"] > 0
    assert payload["run"]["metrics"]["total_development_cost"] == pytest.approx(
        72_500_000 + payload["run"]["metrics"]["capitalised_interest"],
    )
    assert payload["run"]["metrics"]["yield_on_cost"] > 0
    assert payload["artifact"]["metadata"]["engine"] == "development"
    workbook = load_workbook(io.BytesIO(stored["content"]))
    assert workbook["Sources"]["A2"].value == "construction_budget"


@pytest.mark.asyncio
async def test_verified_deal_runs_scenarios_and_persists_live_model(
    test_client, monkeypatch,
) -> None:
    from cyrenza.models import (
        ArtifactRow,
        DealRow,
        DealUnderwritingRunRow,
        DealUnderwritingScenarioRow,
    )

    deal_id = await _seed_underwriting_deal(test_client)
    stored = {}

    async def _store(**kwargs):
        stored.update(kwargs)
        return "artifacts/test/model.xlsx", "https://signed/model.xlsx"

    monkeypatch.setattr("cyrenza.vault.storage.store_artifact", _store)
    response = await test_client.post(
        f"/v1/deals/{deal_id}/underwriting/runs",
        headers=auth_headers(),
        json={"cap_rate": "0.08", "annual_rate": "0.09"},
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["run"]["status"] == "completed"
    assert payload["run"]["source_snapshot"]["rent_roll"][
        "deal_document_id"
    ] == "document-underwriting-rent"
    scenarios = {row["scenario_name"]: row for row in payload["scenarios"]}
    assert set(scenarios) == {"base", "downside", "upside"}
    assert (
        scenarios["downside"]["metrics"]["net_operating_income"]
        < scenarios["base"]["metrics"]["net_operating_income"]
        < scenarios["upside"]["metrics"]["net_operating_income"]
    )
    assert scenarios["base"]["metrics"]["binding_constraint"] in {
        "LTV", "DSCR", "debt_yield",
    }
    assert payload["artifact"]["deal_id"] == deal_id
    assert payload["artifact"]["format"] == "xlsx"
    assert stored["filename"].endswith(".xlsx")
    workbook = load_workbook(io.BytesIO(stored["content"]))
    assert workbook["Model"]["B13"].value == "=MIN(LTVLoan,DSCRLoan,DYLoan)"
    assert workbook.sheetnames == [
        "Assumptions", "Model", "Sensitivity", "Lease Rollover",
        "Debt Schedule", "Cash Flow", "Scenario Summary",
        "Assumption Provenance", "Sources", "Review",
    ]
    assert workbook["Sources"]["B2"].value == "document-underwriting-rent"
    assert workbook["Scenario Summary"]["A2"].value == "base"
    assert workbook["Cash Flow"]["B3"].value == "=GPR_Annual"
    assert workbook["Cash Flow"]["R2"].value.startswith("=-(PurchasePrice")
    assert workbook["Debt Schedule"]["C2"].value == "=MaxLoan"
    assert workbook["Lease Rollover"]["A2"].value == 2
    assert workbook["Review"]["B3"].value == "pending"
    assert len(scenarios["base"]["metrics"]["cash_flow"]) == 5
    assert len(scenarios["base"]["metrics"]["debt_schedule"]) == 5
    assert (
        scenarios["downside"]["metrics"]["levered_irr"]
        < scenarios["base"]["metrics"]["levered_irr"]
        < scenarios["upside"]["metrics"]["levered_irr"]
    )

    run_id = payload["run"]["run_id"]
    detail = await test_client.get(
        f"/v1/deals/{deal_id}/underwriting/runs/{run_id}",
        headers=auth_headers(),
    )
    assert detail.status_code == 200
    assert len(detail.json()["scenarios"]) == 3
    artifact_id = payload["artifact"]["artifact_id"]
    artifact_response = await test_client.get(
        f"/v1/artifacts/{artifact_id}", headers=auth_headers(),
    )
    assert artifact_response.status_code == 200
    assert artifact_response.json()["workspace_id"] == "test-ws-001"
    assert artifact_response.json()["deal_id"] == deal_id
    workspace_artifacts = await test_client.get(
        "/v1/workspaces/test-ws-001/artifacts?artifact_type=underwriting_model",
        headers=auth_headers(),
    )
    assert workspace_artifacts.status_code == 200
    workspace_artifact_items = workspace_artifacts.json()["items"]
    assert workspace_artifact_items[0]["artifact_id"] == artifact_id
    assert workspace_artifact_items[0]["deal_id"] == deal_id
    provenance = await test_client.get(
        f"/v1/artifacts/{artifact_id}/provenance", headers=auth_headers(),
    )
    assert provenance.status_code == 200
    assert {row["detail"]["document_kind"] for row in provenance.json()} == {
        "rent_roll", "operating_statement",
    }
    assert all(row["resolution_status"] == "resolved" for row in provenance.json())

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        run = await session.get(DealUnderwritingRunRow, run_id)
        assert run.model_artifact_id == artifact_id
        assert await session.scalar(
            select(func.count()).select_from(DealUnderwritingScenarioRow)
            .where(DealUnderwritingScenarioRow.underwriting_run_id == run_id)
        ) == 3
        artifact = await session.get(ArtifactRow, artifact_id)
        assert artifact.conversation_id is None
        deal = await session.get(DealRow, deal_id)
        assert deal.stage == "underwriting"


@pytest.mark.asyncio
async def test_underwriting_readiness_failure_is_persisted(test_client) -> None:
    from cyrenza.models import DealRow, DealUnderwritingRunRow, PropertyRow

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        property_row = PropertyRow(
            id="property-not-ready",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Incomplete Property",
            asset_class="office",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        deal = DealRow(
            id="deal-not-ready",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=property_row.id,
            name="Incomplete Acquisition",
            deal_type="acquisition",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        session.add_all([property_row, deal])
        await session.commit()

    response = await test_client.post(
        "/v1/deals/deal-not-ready/underwriting/runs",
        headers=auth_headers(),
        json={"cap_rate": "0.08", "annual_rate": "0.09"},
    )
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "underwriting_not_ready"
    failed = {
        item["name"] for item in detail["readiness"]["checks"] if not item["passed"]
    }
    assert failed == {"rent_roll", "operating_statement", "purchase_price"}
    async with factory() as session:
        run = await session.get(DealUnderwritingRunRow, detail["run_id"])
        assert run.status == "blocked"
        assert run.completed_at is not None


@pytest.mark.asyncio
async def test_material_variance_requires_recorded_override(
    test_client, monkeypatch,
) -> None:
    deal_id = await _seed_underwriting_deal(test_client, material_variance=True)
    response = await test_client.post(
        f"/v1/deals/{deal_id}/underwriting/runs",
        headers=auth_headers(),
        json={"cap_rate": "0.08", "annual_rate": "0.09"},
    )
    assert response.status_code == 409
    readiness = response.json()["detail"]["readiness"]
    assert readiness["open_material_variance_count"] == 1

    monkeypatch.setattr(
        "cyrenza.vault.storage.store_artifact",
        AsyncMock(return_value=("artifacts/test/model.xlsx", "https://signed/model.xlsx")),
    )
    response = await test_client.post(
        f"/v1/deals/{deal_id}/underwriting/runs",
        headers=auth_headers(),
        json={
            "cap_rate": "0.08",
            "annual_rate": "0.09",
            "variance_override_reason": (
                "Investment director accepted the lease as controlling evidence."
            ),
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["run"]["readiness"]["open_material_variance_count"] == 1
    assert "Analyst override accepted" in " ".join(response.json()["run"]["warnings"])


@pytest.mark.asyncio
async def test_extracted_document_with_empty_table_is_not_ready(test_client) -> None:
    from cyrenza.models import RentRollEntryRow

    deal_id = await _seed_underwriting_deal(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        rows = list((await session.scalars(
            select(RentRollEntryRow).where(RentRollEntryRow.deal_id == deal_id)
        )).all())
        for row in rows:
            await session.delete(row)
        await session.commit()

    response = await test_client.post(
        f"/v1/deals/{deal_id}/underwriting/runs",
        headers=auth_headers(),
        json={"cap_rate": "0.08", "annual_rate": "0.09"},
    )
    assert response.status_code == 409
    failed = {
        item["name"]
        for item in response.json()["detail"]["readiness"]["checks"]
        if not item["passed"] and item["blocking"]
    }
    assert failed == {"rent_roll_rows"}


@pytest.mark.asyncio
async def test_system_invalid_normalized_rows_block_underwriting(test_client) -> None:
    from cyrenza.models import RentRollEntryRow

    deal_id = await _seed_underwriting_deal(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        row = await session.scalar(
            select(RentRollEntryRow).where(RentRollEntryRow.deal_id == deal_id)
        )
        row.review_status = "unreviewed"
        row.validation_status = "requires_review"
        row.validation_findings = [{
            "code": "source_location_missing",
            "severity": "blocking",
            "detail": "The normalized row is not connected to a source location.",
        }]
        await session.commit()

    response = await test_client.post(
        f"/v1/deals/{deal_id}/underwriting/runs",
        headers=auth_headers(),
        json={"cap_rate": "0.08", "annual_rate": "0.09"},
    )
    assert response.status_code == 409
    failed = {
        item["name"]
        for item in response.json()["detail"]["readiness"]["checks"]
        if not item["passed"] and item["blocking"]
    }
    assert failed == {"rent_roll_review"}


@pytest.mark.asyncio
async def test_system_validated_rows_do_not_require_manual_approval(
    test_client, monkeypatch,
) -> None:
    from cyrenza.models import (
        DealDocumentRow,
        OperatingStatementLineRow,
        RentRollEntryRow,
    )

    deal_id = await _seed_underwriting_deal(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        for model in (RentRollEntryRow, OperatingStatementLineRow):
            rows = list((await session.scalars(
                select(model).where(model.deal_id == deal_id)
            )).all())
            for row in rows:
                row.review_status = "unreviewed"
                row.validation_status = "passed"
                row.validation_findings = []
        documents = list((await session.scalars(
            select(DealDocumentRow).where(DealDocumentRow.deal_id == deal_id)
        )).all())
        for document in documents:
            document.review_status = "system_validated"
        await session.commit()

    monkeypatch.setattr(
        "cyrenza.vault.storage.store_artifact",
        AsyncMock(return_value=("artifacts/test/model.xlsx", "https://signed/model.xlsx")),
    )
    response = await test_client.post(
        f"/v1/deals/{deal_id}/underwriting/runs",
        headers=auth_headers(),
        json={"cap_rate": "0.08", "annual_rate": "0.09"},
    )
    assert response.status_code == 201, response.text
    readiness = response.json()["run"]["readiness"]
    review_checks = {
        check["name"]: check for check in readiness["checks"]
        if check["name"] in {"rent_roll_review", "operating_statement_review"}
    }
    assert set(review_checks) == {
        "rent_roll_review", "operating_statement_review",
    }
    assert all(check["passed"] for check in review_checks.values())


@pytest.mark.asyncio
async def test_human_rejection_overrides_system_validation(test_client) -> None:
    from cyrenza.models import RentRollEntryRow

    deal_id = await _seed_underwriting_deal(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        row = await session.scalar(
            select(RentRollEntryRow).where(RentRollEntryRow.deal_id == deal_id)
        )
        row.review_status = "rejected"
        row.validation_status = "passed"
        await session.commit()

    response = await test_client.post(
        f"/v1/deals/{deal_id}/underwriting/runs",
        headers=auth_headers(),
        json={"cap_rate": "0.08", "annual_rate": "0.09"},
    )
    assert response.status_code == 409, response.text
    failed = {
        check["name"] for check in response.json()["detail"]["readiness"]["checks"]
        if not check["passed"] and check["blocking"]
    }
    assert failed == {"rent_roll_review"}


@pytest.mark.asyncio
async def test_source_assumption_overrides_require_and_record_reason(
    test_client, monkeypatch,
) -> None:
    deal_id = await _seed_underwriting_deal(test_client)
    rejected = await test_client.post(
        f"/v1/deals/{deal_id}/underwriting/runs",
        headers=auth_headers(),
        json={
            "cap_rate": "0.08",
            "annual_rate": "0.09",
            "gpr_annual": "4000000",
        },
    )
    assert rejected.status_code == 422
    assert "assumption_override_reason" in rejected.text

    monkeypatch.setattr(
        "cyrenza.vault.storage.store_artifact",
        AsyncMock(return_value=("artifacts/test/model.xlsx", "https://signed/model.xlsx")),
    )
    response = await test_client.post(
        f"/v1/deals/{deal_id}/underwriting/runs",
        headers=auth_headers(),
        json={
            "cap_rate": "0.08",
            "annual_rate": "0.09",
            "gpr_annual": "4000000",
            "assumption_override_reason": (
                "Leasing team approved the signed forward rent schedule."
            ),
        },
    )
    assert response.status_code == 201, response.text
    readiness = response.json()["run"]["readiness"]
    assert readiness["assumption_overrides"] == {
        "fields": ["gpr_annual"],
        "reason": "Leasing team approved the signed forward rent schedule.",
    }
    assert readiness["assumption_sources"]["gpr_annual"] == {
        "source": "analyst",
        "source_deal_document_id": "document-underwriting-rent",
    }


@pytest.mark.asyncio
async def test_underwriting_models_costs_io_and_rate_stress_and_locks_review(
    test_client, monkeypatch,
) -> None:
    deal_id = await _seed_underwriting_deal(test_client)
    storage = AsyncMock(
        return_value=("artifacts/test/model.xlsx", "https://signed/model.xlsx"),
    )
    monkeypatch.setattr(
        "cyrenza.vault.storage.store_artifact",
        storage,
    )
    response = await test_client.post(
        f"/v1/deals/{deal_id}/underwriting/runs",
        headers=auth_headers(),
        json={
            "cap_rate": "0.08",
            "annual_rate": "0.09",
            "interest_only": True,
            "closing_costs": "600000",
            "upfront_capex": "900000",
            "financing_fees": "300000",
            "downside_rate_delta": "0.02",
            "upside_rate_delta": "0.01",
        },
    )
    assert response.status_code == 201, response.text
    payload = response.json()
    scenarios = {row["scenario_name"]: row for row in payload["scenarios"]}
    assert scenarios["base"]["assumptions"]["interest_only"] is True
    assert scenarios["base"]["metrics"]["total_cost_basis"] == 31800000
    assert scenarios["downside"]["assumptions"]["annual_rate"] == 0.11
    assert scenarios["upside"]["assumptions"]["annual_rate"] == 0.08
    assert (
        scenarios["base"]["metrics"]["equity_required"]
        == 31800000 - scenarios["base"]["metrics"]["max_loan"]
    )
    assert payload["run"]["review_status"] == "pending"
    professional_work_id = payload["run"]["professional_work_id"]
    assert professional_work_id
    work_before_review = await test_client.get(
        f"/v1/deals/{deal_id}/professional-work/{professional_work_id}",
        headers=auth_headers(),
    )
    assert work_before_review.status_code == 200, work_before_review.text
    assert work_before_review.json()["professional_work"]["status"] == "in_review"

    run_id = payload["run"]["run_id"]
    review = await test_client.post(
        f"/v1/deals/{deal_id}/underwriting/runs/{run_id}/review",
        headers=auth_headers(),
        json={"review_status": "approved", "note": "Approved for IC circulation."},
    )
    assert review.status_code == 200, review.text
    assert review.json()["run"]["review_status"] == "approved"
    assert review.json()["run"]["reviewed_by_user_id"] == "test-user-123"
    assert review.json()["run"]["professional_work_id"] == professional_work_id
    work_after_review = await test_client.get(
        f"/v1/deals/{deal_id}/professional-work/{professional_work_id}",
        headers=auth_headers(),
    )
    assert work_after_review.json()["professional_work"]["status"] == "completed"
    refreshed = load_workbook(io.BytesIO(storage.call_args.kwargs["content"]))
    assert refreshed["Review"]["B3"].value == "approved"
    repeated = await test_client.post(
        f"/v1/deals/{deal_id}/underwriting/runs/{run_id}/review",
        headers=auth_headers(),
        json={"review_status": "rejected", "note": "Changed after prior approval."},
    )
    assert repeated.status_code == 409


@pytest.mark.asyncio
async def test_signed_not_commenced_lease_requires_explicit_stabilized_treatment(
    test_client, monkeypatch,
) -> None:
    from cyrenza.models import RentRollEntryRow

    deal_id = await _seed_underwriting_deal(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        row = await session.scalar(select(RentRollEntryRow).where(
            RentRollEntryRow.deal_id == deal_id,
            RentRollEntryRow.record_key == "suite-101",
        ))
        row.occupancy_status = "signed_not_commenced"
        await session.commit()
    monkeypatch.setattr(
        "cyrenza.vault.storage.store_artifact",
        AsyncMock(return_value=("artifacts/test/model.xlsx", "https://signed/model.xlsx")),
    )
    current = await test_client.post(
        f"/v1/deals/{deal_id}/underwriting/runs",
        headers=auth_headers(),
        json={"cap_rate": "0.08", "annual_rate": "0.09"},
    )
    stabilized = await test_client.post(
        f"/v1/deals/{deal_id}/underwriting/runs",
        headers=auth_headers(),
        json={
            "cap_rate": "0.08",
            "annual_rate": "0.09",
            "include_signed_not_commenced": True,
        },
    )
    assert current.status_code == stabilized.status_code == 201
    assert current.json()["run"]["assumptions"]["vacancy_rate"] > stabilized.json()[
        "run"
    ]["assumptions"]["vacancy_rate"]
    assert current.json()["run"]["metrics"]["signed_not_commenced_count"] == 1
    assert "treated as vacant" in " ".join(current.json()["run"]["warnings"])
