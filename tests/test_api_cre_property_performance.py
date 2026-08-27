"""Persistent Property performance and surveillance lifecycle tests."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from tests.conftest import auth_headers


async def _seed_closed_property_deal(
    test_client,
) -> tuple[str, str, str, str, dict[str, str]]:
    from cyrenza.models import (
        DealDocumentRow,
        DealProfessionalWorkRow,
        DealRow,
        DealUnderwritingRunRow,
        ExtractedFieldRow,
        ExtractedFieldSourceRow,
        PropertyRow,
        VaultFileRow,
    )

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        prop = PropertyRow(
            id="property-surveillance-api",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Riverview Office Park",
            asset_class="office",
            city="Johannesburg",
            country_code="ZA",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        deal = DealRow(
            id="deal-surveillance-baseline",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=prop.id,
            name="Riverview 2025 Acquisition",
            deal_type="acquisition",
            stage="closed",
            status="completed",
            currency="ZAR",
            target_price=300_000_000,
            created_by_user_id="test-user-123",
        )
        run = DealUnderwritingRunRow(
            id="run-surveillance-baseline",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            status="completed",
            review_status="approved",
            reviewed_by_user_id="test-user-123",
            reviewed_at=datetime.now(UTC),
            source_snapshot={},
            assumptions={},
            readiness={"ready": True},
            metrics={
                "net_operating_income": 24_000_000,
                "occupancy": 0.92,
                "dscr": 1.35,
                "operating_expenses": 12_000_000,
            },
            warnings=[],
            completed_at=datetime.now(UTC),
            created_by_user_id="test-user-123",
        )
        work = DealProfessionalWorkRow(
            id="work-surveillance-period",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            assignment_type="asset_strategy_review",
            subject_type="property",
            title="Riverview quarterly asset review",
            purpose="Compare admitted quarterly performance with the approved baseline.",
            status="in_progress",
            scope={"period_end": "2026-06-30"},
            exclusions=[],
            expected_outputs=["property surveillance review"],
            owner_user_id="test-user-123",
            created_by_user_id="test-user-123",
        )
        vault_file = VaultFileRow(
            id="file-surveillance-actuals",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="Riverview Q2 Actuals.xlsx",
            document_type="xlsx",
            size_bytes=2048,
            storage_path="vault/riverview-q2-actuals.xlsx",
            owner_id="test-user-123",
            status="ready",
            security_status="clean",
            indexing_status="indexed",
        )
        document = DealDocumentRow(
            id="document-surveillance-actuals",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            vault_file_id=vault_file.id,
            document_kind="operating_metrics",
            extraction_status="completed",
            review_status="approved",
            is_primary=True,
        )
        values = {
            "actual_metrics.net_operating_income": 18_000_000,
            "actual_metrics.occupancy": 0.79,
            "actual_metrics.dscr": 1.08,
            "actual_metrics.operating_expenses": 14_500_000,
            "budget_metrics.net_operating_income": 23_000_000,
            "budget_metrics.occupancy": 0.90,
            "budget_metrics.dscr": 1.30,
            "budget_metrics.operating_expenses": 12_500_000,
            "business_plan_metrics.net_operating_income": 24_500_000,
            "business_plan_metrics.occupancy": 0.93,
            "operating_statement.period_noi": 18_000_000,
            "rent_roll_summary.occupancy": 0.79,
            "rent_roll_summary.wale_years": 2.1,
            "debt_snapshot.balance": 180_000_000,
            "debt_snapshot.annual_debt_service": 16_666_667,
        }
        fields = []
        sources = []
        metric_bindings: dict[str, str] = {}
        for index, (path, value) in enumerate(values.items(), start=1):
            field_id = f"surveillance-field-{index}"
            metric_bindings[path] = field_id
            fields.append(ExtractedFieldRow(
                id=field_id,
                tenant_id="test-tenant-456",
                deal_id=deal.id,
                canonical_key=path,
                scope_type="property",
                scope_id=prop.id,
                value=value,
                data_type="number",
                review_status="approved",
                is_current=True,
                reviewed_by_user_id="test-user-123",
                reviewed_at=datetime.now(UTC),
            ))
            sources.append(ExtractedFieldSourceRow(
                id=f"surveillance-source-{index}",
                tenant_id="test-tenant-456",
                deal_id=deal.id,
                extracted_field_id=field_id,
                deal_document_id=document.id,
                sheet_name="Q2 Actuals",
                cell_range=f"B{index}",
                source_hash="a" * 64,
            ))
        session.add_all([prop, deal, run, work, vault_file, document, *fields, *sources])
        await session.commit()
    return prop.id, deal.id, run.id, work.id, metric_bindings


@pytest.mark.asyncio
async def test_property_performance_surveillance_and_linked_workout(test_client):
    (
        property_id,
        baseline_deal_id,
        baseline_run_id,
        professional_work_id,
        metric_bindings,
    ) = await _seed_closed_property_deal(test_client)
    headers = auth_headers()

    covenant = await test_client.post(
        f"/v1/properties/{property_id}/covenants",
        headers=headers,
        json={
            "name": "Minimum DSCR",
            "covenant_type": "dscr",
            "metric_path": "actual_metrics.dscr",
            "operator": "gte",
            "threshold": "1.20",
            "unit": "x",
            "effective_from": "2025-01-01",
            "cure_terms": {"equity_cure_days": 30},
            "source_links": {"loan_agreement_vault_file_id": "loan-doc-1"},
        },
    )
    assert covenant.status_code == 201, covenant.text

    period = await test_client.post(
        f"/v1/properties/{property_id}/performance-periods",
        headers=headers,
        json={
            "professional_work_id": professional_work_id,
            "period_start": "2026-04-01",
            "period_end": "2026-06-30",
            "period_type": "quarterly",
            "metric_bindings": metric_bindings,
        },
    )
    assert period.status_code == 201, period.text
    period_id = period.json()["performance_period_id"]
    assert period.json()["status"] == "draft"
    assert period.json()["professional_work_id"] == professional_work_id
    assert period.json()["source_links"]["actual_metrics.dscr"]["field_id"] == (
        metric_bindings["actual_metrics.dscr"]
    )

    premature = await test_client.post(
        f"/v1/properties/{property_id}/surveillance-reviews",
        headers=headers,
        json={
            "performance_period_id": period_id,
            "baseline_deal_id": baseline_deal_id,
            "baseline_underwriting_run_id": baseline_run_id,
        },
    )
    assert premature.status_code == 409

    approved = await test_client.post(
        f"/v1/properties/{property_id}/performance-periods/{period_id}/approve",
        headers=headers,
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"

    covenant_test = await test_client.post(
        f"/v1/properties/{property_id}/performance-periods/{period_id}/covenant-tests",
        headers=headers,
    )
    assert covenant_test.status_code == 200, covenant_test.text
    assert covenant_test.json()[0]["status"] == "breached"
    assert covenant_test.json()[0]["headroom"] == "-0.12000000"

    event = await test_client.post(
        f"/v1/properties/{property_id}/asset-events",
        headers=headers,
        json={
            "event_type": "tenant",
            "effective_date": "2026-05-15",
            "title": "Second-largest tenant vacated",
            "description": "The tenant vacated 8,200 sqm at lease expiry.",
            "economic_impact": {"annual_base_rent_lost": 5_400_000, "currency": "ZAR"},
            "source_links": {"lease_id": "tenant-lease-2"},
        },
    )
    assert event.status_code == 201, event.text

    milestone = await test_client.post(
        f"/v1/properties/{property_id}/business-plan-milestones",
        headers=headers,
        json={
            "originating_deal_id": baseline_deal_id,
            "name": "Reach 93% occupancy",
            "category": "leasing",
            "target_date": "2026-06-30",
            "target": {"occupancy": 0.93},
            "source_links": {"decision_package_id": "baseline-ic"},
        },
    )
    assert milestone.status_code == 201, milestone.text
    missed = await test_client.patch(
        f"/v1/properties/{property_id}/business-plan-milestones/{milestone.json()['milestone_id']}",
        headers=headers,
        json={
            "status": "missed",
            "actual": {"occupancy": 0.79},
            "source_links": {"rent_roll_vault_file_id": "rent-roll-q2"},
        },
    )
    assert missed.status_code == 200, missed.text

    surveillance = await test_client.post(
        f"/v1/properties/{property_id}/surveillance-reviews",
        headers=headers,
        json={
            "performance_period_id": period_id,
            "baseline_deal_id": baseline_deal_id,
            "baseline_underwriting_run_id": baseline_run_id,
            "materiality_thresholds": {
                "net_operating_income": 0.10,
                "occupancy": 0.05,
                "operating_expenses": 0.10,
            },
        },
    )
    assert surveillance.status_code == 201, surveillance.text
    review = surveillance.json()
    review_id = review["surveillance_review_id"]
    assert review["requires_reunderwriting"] is True
    assert review["recommended_deal_type"] == "workout"
    assert review["production_deliverable_id"]
    assert review["production_version_id"]
    assert any(item["type"] == "covenant_breach" for item in review["exceptions"])
    assert review["comparison"]["metrics"]["net_operating_income"]["underwriting"]["material"] is True

    triggered = await test_client.post(
        f"/v1/properties/{property_id}/surveillance-reviews/{review_id}/lifecycle-deal",
        headers=headers,
        json={
            "deal_type": "workout",
            "reason": "The DSCR covenant is breached and NOI is materially below underwriting.",
        },
    )
    assert triggered.status_code == 201, triggered.text
    lifecycle = triggered.json()
    assert lifecycle["deal_type"] == "workout"
    assert lifecycle["property_id"] == property_id
    assert lifecycle["deal_id"] != baseline_deal_id

    repeated = await test_client.post(
        f"/v1/properties/{property_id}/surveillance-reviews/{review_id}/lifecycle-deal",
        headers=headers,
        json={
            "deal_type": "workout",
            "reason": "The same approved surveillance trigger remains authoritative.",
        },
    )
    assert repeated.status_code == 201, repeated.text
    assert repeated.json()["deal_id"] == lifecycle["deal_id"]

    performance = await test_client.get(
        "/v1/firm-intelligence/performance",
        headers=headers,
        params={
            "workspace_id": "test-ws-001",
            "asset_class": "office",
            "variance_direction": "adverse",
        },
    )
    assert performance.status_code == 200, performance.text
    assert performance.json()["total"] == 1
    assert performance.json()["performance"][0]["performance_id"] == period_id
    performance_detail = await test_client.get(
        f"/v1/firm-intelligence/performance/{period_id}", headers=headers,
    )
    assert performance_detail.status_code == 200, performance_detail.text
    assert performance_detail.json()["property_id"] == property_id
    assert performance_detail.json()["provenance"]["surveillance_review_id"] == review_id
    assert performance_detail.json()["subsequent_action"]["deal_id"] == lifecycle[
        "deal_id"
    ]

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        from cyrenza.models import DealRow

        original = await session.get(DealRow, baseline_deal_id)
        new_deal = await session.get(DealRow, lifecycle["deal_id"])
        assert original.stage == "closed"
        assert original.status == "completed"
        assert new_deal.metadata_["lifecycle_origin"]["baseline_deal_id"] == baseline_deal_id


@pytest.mark.asyncio
async def test_surveillance_rejects_semantically_wrong_metric_binding(test_client):
    (
        property_id,
        _baseline_deal_id,
        _baseline_run_id,
        professional_work_id,
        metric_bindings,
    ) = await _seed_closed_property_deal(test_client)
    wrong_bindings = dict(metric_bindings)
    wrong_bindings["actual_metrics.occupancy"] = metric_bindings[
        "actual_metrics.net_operating_income"
    ]

    response = await test_client.post(
        f"/v1/properties/{property_id}/performance-periods",
        headers=auth_headers(),
        json={
            "professional_work_id": professional_work_id,
            "period_start": "2026-07-01",
            "period_end": "2026-09-30",
            "period_type": "quarterly",
            "metric_bindings": wrong_bindings,
        },
    )

    assert response.status_code == 422
    assert "does not match metric actual_metrics.occupancy" in response.text
