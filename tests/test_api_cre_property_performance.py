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
        DealRow,
        DealUnderwritingRunRow,
        ProfessionalWorkEvidenceRow,
        ProfessionalWorkFactRow,
        ProfessionalWorkFactSourceRow,
        ProfessionalWorkRow,
        ProfessionalWorkSubjectRow,
        PropertyRow,
        VaultFileRow,
        WorkspaceRow,
    )

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        workspace = await session.get(WorkspaceRow, "test-ws-001")
        workspace.is_personal = False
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
        work = ProfessionalWorkRow(
            id="work-surveillance-period",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_context_id=deal.id,
            assignment_type="asset_strategy_review",
            title="Riverview quarterly asset review",
            purpose="Compare admitted quarterly performance with the approved baseline.",
            status="in_progress",
            scope={"period_end": "2026-06-30"},
            exclusions=[],
            expected_outputs=["property surveillance review"],
            owner_user_id="test-user-123",
            responsibility_manifest={
                "cyrenza_produces": ["evidence-bound performance review"],
                "client_provides": ["approved reporting evidence"],
                "client_retains": ["asset-management and credit authority"],
            },
            created_by_user_id="test-user-123",
        )
        work_subject = ProfessionalWorkSubjectRow(
            id="work-surveillance-property-subject",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            professional_work_id=work.id,
            subject_type="property",
            property_id=prop.id,
            role="primary",
            position=0,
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
            content_hash="a" * 64,
            version=1,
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
        work_evidence = ProfessionalWorkEvidenceRow(
            id="work-surveillance-evidence",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            professional_work_id=work.id,
            vault_file_id=vault_file.id,
            vault_file_version=1,
            content_hash=vault_file.content_hash,
            role="primary",
            declared_document_kind="operating_metrics",
            admitted_by_user_id="test-user-123",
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
            fields.append(ProfessionalWorkFactRow(
                id=field_id,
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                professional_work_id=work.id,
                canonical_key=path,
                scope_type="property",
                scope_id=prop.id,
                value=value,
                data_type="number",
                review_status="approved",
                extraction_method="deterministic",
                is_current=True,
            ))
            sources.append(ProfessionalWorkFactSourceRow(
                id=f"surveillance-source-{index}",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                professional_work_fact_id=field_id,
                work_evidence_id=work_evidence.id,
                vault_file_id=vault_file.id,
                vault_file_version=1,
                source_locator={"sheet_name": "Q2 Actuals", "cell_range": f"B{index}"},
                quoted_text=str(value),
                source_hash="a" * 64,
            ))
        from tests.production_ownership import own_production

        own_production(session, run)
        session.add_all([
            prop, deal, run, work, work_subject,
            vault_file, document, work_evidence, *fields, *sources,
        ])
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
    assert period.json()["source_links"]["actual_metrics.dscr"]["professional_work_fact_id"] == (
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

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        from cyrenza.models import ProfessionalWorkRow, PropertySurveillanceReviewRow

        accepted_work = await session.get(ProfessionalWorkRow, professional_work_id)
        accepted_work.status = "accepted"
        accepted_work.accepted_at = datetime.now(UTC)
        completed_review = await session.get(PropertySurveillanceReviewRow, review_id)
        completed_review.reviewed_by_user_id = "test-user-123"
        completed_review.reviewed_at = datetime.now(UTC)
        await session.commit()

    published = await test_client.post(
        f"/v1/firm-intelligence/performance/{period_id}/publish",
        headers=auth_headers(role="admin"),
        json={
            "publication_workspace_id": "test-ws-001",
            "title": "Riverview Q2 performance learning",
            "summary": "Riverview underperformed its approved baseline and breached its minimum DSCR covenant.",
            "include_fields": [
                "property_name",
                "location",
                "largest_material_variance",
                "actual_metrics",
                "comparison",
                "material_drivers",
            ],
        },
    )
    assert published.status_code == 201, published.text
    publication_id = published.json()["publication_id"]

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
    assert performance.json()["performance"][0]["performance_id"] == publication_id
    performance_detail = await test_client.get(
        f"/v1/firm-intelligence/performance/{publication_id}", headers=headers,
    )
    assert performance_detail.status_code == 200, performance_detail.text
    assert performance_detail.json()["snapshot"]["property_name"] == "Riverview Office Park"
    assert performance_detail.json()["source"]["source_surveillance_review_id"] == review_id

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


@pytest.mark.asyncio
async def test_property_reporting_and_covenant_work_complete_without_a_deal(test_client):
    """An operating period is Property Work; it must not fabricate a transaction."""

    from sqlalchemy import func, select

    from cyrenza.models import (
        DealRow,
        ProfessionalWorkEvidenceRow,
        ProfessionalWorkFactRow,
        ProfessionalWorkFactSourceRow,
        PropertyRow,
        VaultFileRow,
    )

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        prop = PropertyRow(
            id="property-independent-reporting",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Northbank Logistics Centre",
            asset_class="industrial",
            country_code="GB",
            currency="GBP",
            created_by_user_id="test-user-123",
        )
        source_file = VaultFileRow(
            id="file-independent-reporting",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="Northbank Q2 Compliance.xlsx",
            document_type="xlsx",
            size_bytes=4096,
            storage_path="vault/northbank-q2-compliance.xlsx",
            content_hash="c" * 64,
            version=1,
            owner_id="test-user-123",
            status="ready",
            security_status="clean",
            indexing_status="indexed",
        )
        session.add_all([prop, source_file])
        await session.commit()
        deals_before = int(await session.scalar(select(func.count()).select_from(DealRow)) or 0)

    headers = auth_headers()
    created = await test_client.post(
        "/v1/professional-work",
        headers=headers,
        json={
            "workspace_id": "test-ws-001",
            "assignment_type": "asset_strategy_review",
            "title": "Northbank Q2 covenant review",
            "purpose": "Establish actual Property performance and covenant compliance.",
            "subjects": [{
                "subject_type": "property",
                "subject_id": prop.id,
                "role": "primary",
            }],
            "evidence": [{
                "vault_file_id": source_file.id,
                "role": "primary",
                "declared_document_kind": "covenant_compliance",
            }],
            "expected_outputs": ["quarterly covenant review"],
            "responsibility_manifest": {
                "cyrenza_produces": ["source-connected covenant testing"],
                "client_provides": ["complete reporting evidence"],
                "client_retains": ["credit and asset-management authority"],
            },
        },
    )
    assert created.status_code == 201, created.text
    work_id = created.json()["professional_work"]["professional_work_id"]
    assert created.json()["professional_work"]["deal_context_id"] is None

    started = await test_client.patch(
        f"/v1/professional-work/{work_id}",
        headers=headers,
        json={
            "expected_version": 1,
            "change_summary": "Begin Q2 reporting production.",
            "status": "in_progress",
        },
    )
    assert started.status_code == 200, started.text

    async with factory() as session:
        evidence = await session.scalar(select(ProfessionalWorkEvidenceRow).where(
            ProfessionalWorkEvidenceRow.professional_work_id == work_id,
        ))
        facts = {
            "actual_metrics.net_operating_income": ("work-fact-independent-noi", 2_400_000),
            "actual_metrics.dscr": ("work-fact-independent-dscr", 1.18),
        }
        rows = []
        for position, (path, (fact_id, value)) in enumerate(facts.items(), start=1):
            rows.extend([
                ProfessionalWorkFactRow(
                    id=fact_id,
                    tenant_id="test-tenant-456",
                    workspace_id="test-ws-001",
                    professional_work_id=work_id,
                    canonical_key=path,
                    scope_type="property",
                    scope_id=prop.id,
                    value=value,
                    data_type="number",
                    extraction_method="deterministic",
                    review_status="approved",
                    is_current=True,
                ),
                ProfessionalWorkFactSourceRow(
                    id=f"work-source-independent-{position}",
                    tenant_id="test-tenant-456",
                    workspace_id="test-ws-001",
                    professional_work_fact_id=fact_id,
                    work_evidence_id=evidence.id,
                    vault_file_id=source_file.id,
                    vault_file_version=1,
                    source_locator={
                        "sheet_name": "Compliance",
                        "cell_range": f"B{position}",
                    },
                    quoted_text=str(value),
                    source_hash=(str(position) * 64)[:64],
                ),
            ])
        session.add_all(rows)
        await session.commit()

    covenant = await test_client.post(
        f"/v1/properties/{prop.id}/covenants",
        headers=headers,
        json={
            "name": "Minimum DSCR",
            "covenant_type": "dscr",
            "metric_path": "actual_metrics.dscr",
            "operator": "gte",
            "threshold": "1.20",
            "unit": "x",
            "effective_from": "2026-01-01",
            "source_links": {"vault_file_id": source_file.id, "version": 1},
        },
    )
    assert covenant.status_code == 201, covenant.text

    period = await test_client.post(
        f"/v1/properties/{prop.id}/performance-periods",
        headers=headers,
        json={
            "professional_work_id": work_id,
            "period_start": "2026-04-01",
            "period_end": "2026-06-30",
            "period_type": "quarterly",
            "metric_bindings": {
                path: fact_id for path, (fact_id, _value) in facts.items()
            },
        },
    )
    assert period.status_code == 201, period.text
    period_id = period.json()["performance_period_id"]
    approved = await test_client.post(
        f"/v1/properties/{prop.id}/performance-periods/{period_id}/approve",
        headers=headers,
    )
    assert approved.status_code == 200, approved.text
    tested = await test_client.post(
        f"/v1/properties/{prop.id}/performance-periods/{period_id}/covenant-tests",
        headers=headers,
    )
    assert tested.status_code == 200, tested.text
    assert tested.json()[0]["status"] == "breached"

    submitted = await test_client.post(
        f"/v1/professional-work/{work_id}/submit",
        headers=headers,
        json={"expected_version": 2, "note": "Q2 covenant work is ready for review."},
    )
    assert submitted.status_code == 200, submitted.text
    accepted = await test_client.post(
        f"/v1/professional-work/{work_id}/acceptances",
        headers=headers,
        json={
            "expected_version": 3,
            "decision": "accepted",
            "note": "Accepted as the Q2 reporting position.",
            "unresolved_material_matters": [{"covenant": "Minimum DSCR", "status": "breached"}],
            "reviewer_role": "Asset manager",
            "authority_source": "Workspace role",
        },
    )
    assert accepted.status_code == 201, accepted.text

    performance = await test_client.get(
        f"/v1/firm-intelligence/performance/{period_id}", headers=headers,
    )
    # Accepted Property work remains private until a separate, completed
    # surveillance review is deliberately published to a shared firm book.
    assert performance.status_code == 404, performance.text

    async with factory() as session:
        deals_after = int(await session.scalar(select(func.count()).select_from(DealRow)) or 0)
    assert deals_after == deals_before
