"""Deterministic Firm Policy lifecycle and Deal-evaluation tests."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from tests.conftest import auth_headers


async def _seed_policy_deal(test_client) -> tuple[str, str]:
    from cyrenza.models import (
        DealDocumentRow,
        DealRow,
        DealUnderwritingRunRow,
        DealUnderwritingScenarioRow,
        PropertyRow,
        VaultFileRow,
    )

    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        prop = PropertyRow(
            id="property-policy-api",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Canal Logistics Park",
            asset_class="industrial",
            city="Johannesburg",
            region="Gauteng",
            country_code="ZA",
            currency="ZAR",
            created_by_user_id="test-user-123",
        )
        deal = DealRow(
            id="deal-policy-api",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_id=prop.id,
            name="Canal Logistics Acquisition",
            deal_type="acquisition",
            stage="underwriting",
            currency="ZAR",
            target_price=250_000_000,
            created_by_user_id="test-user-123",
        )
        file = VaultFileRow(
            id="file-policy-rent-roll",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="Rent Roll.xlsx",
            document_type="xlsx",
            size_bytes=500,
            storage_path="vault/policy-rent-roll.xlsx",
            owner_id="test-user-123",
            status="ready",
            security_status="clean",
            indexing_status="indexed",
        )
        document = DealDocumentRow(
            id="document-policy-rent-roll",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            vault_file_id=file.id,
            document_kind="rent_roll",
            extraction_status="completed",
            review_status="approved",
            is_primary=True,
        )
        run = DealUnderwritingRunRow(
            id="run-policy-api",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal.id,
            status="completed",
            review_status="pending",
            source_snapshot={},
            assumptions={"minimum_dscr": 1.30},
            readiness={"ready": True},
            metrics={"dscr": 1.24, "net_operating_income": 20_000_000},
            warnings=[],
            completed_at=datetime.now(UTC),
            created_by_user_id="test-user-123",
        )
        from tests.production_ownership import own_production

        own_production(session, run)
        session.add_all([prop, deal, file, document, run])
        await session.flush()
        session.add_all(
            [
                DealUnderwritingScenarioRow(
                    tenant_id="test-tenant-456",
                    deal_id=deal.id,
                    underwriting_run_id=run.id,
                    scenario_name=name,
                    assumptions={},
                    metrics={"dscr": dscr},
                )
                for name, dscr in [("base", 1.24), ("downside", 1.10), ("upside", 1.40)]
            ]
        )
        await session.commit()
    return deal.id, run.id


@pytest.mark.asyncio
async def test_versioned_firm_policy_evaluation_and_exception(test_client):
    deal_id, run_id = await _seed_policy_deal(test_client)
    headers = auth_headers()

    policy_set = await test_client.post(
        "/v1/workspaces/test-ws-001/firm-policy-sets",
        headers=headers,
        json={
            "name": "South Africa Acquisition Policy",
            "description": "House evidence, leverage and approval standards.",
        },
    )
    assert policy_set.status_code == 201, policy_set.text
    policy_set_id = policy_set.json()["policy_set_id"]

    version = await test_client.post(
        f"/v1/workspaces/test-ws-001/firm-policy-sets/{policy_set_id}/versions",
        headers=headers,
        json={
            "scope": {
                "deal_types": ["acquisition"],
                "asset_classes": ["industrial"],
                "countries": ["ZA"],
                "min_transaction_size": 100_000_000,
            },
            "change_summary": "Initial controlled acquisition policy.",
        },
    )
    assert version.status_code == 201, version.text
    version_id = version.json()["policy_version_id"]

    versions = await test_client.get(
        f"/v1/workspaces/test-ws-001/firm-policy-sets/{policy_set_id}/versions",
        headers=headers,
    )
    assert versions.status_code == 200, versions.text
    assert [item["policy_version_id"] for item in versions.json()] == [version_id]
    assert versions.json()[0]["status"] == "draft"

    rules = [
        {
            "rule_code": "ACQ-EVID-001",
            "category": "evidence",
            "rule_type": "required_evidence",
            "severity": "blocking",
            "title": "Current rent roll required",
            "description": "Acquisition underwriting requires a rent roll.",
            "definition": {"document_kinds": ["rent_roll"], "minimum_each": 1},
            "failure_message": "Add and review the current rent roll.",
            "position": 1,
        },
        {
            "rule_code": "ACQ-DSCR-001",
            "category": "credit",
            "rule_type": "threshold",
            "severity": "blocking",
            "title": "Minimum base DSCR",
            "description": "Base-case DSCR must be at least 1.30x.",
            "definition": {
                "path": "analysis.metrics.dscr",
                "operator": "gte",
                "value": 1.30,
            },
            "failure_message": "Base DSCR is below the firm's 1.30x minimum.",
            "exception_permitted": True,
            "required_approval_role": "Head of Investments",
            "position": 2,
        },
        {
            "rule_code": "ACQ-SCEN-001",
            "category": "analysis",
            "rule_type": "required_scenario",
            "severity": "blocking",
            "title": "Downside scenario required",
            "description": "Every acquisition must include downside analysis.",
            "definition": {"scenario_names": ["base", "downside", "upside"]},
            "failure_message": "Complete the required three-scenario analysis.",
            "position": 3,
        },
    ]
    rule_ids = {}
    for rule in rules:
        response = await test_client.post(
            f"/v1/workspaces/test-ws-001/firm-policy-sets/{policy_set_id}/versions/{version_id}/rules",
            headers=headers,
            json=rule,
        )
        assert response.status_code == 201, response.text
        rule_ids[rule["rule_code"]] = response.json()["policy_rule_id"]

    activated = await test_client.post(
        f"/v1/workspaces/test-ws-001/firm-policy-sets/{policy_set_id}/versions/{version_id}/activate",
        headers=headers,
        json={},
    )
    assert activated.status_code == 200, activated.text
    assert activated.json()["version"]["status"] == "active"
    assert len(activated.json()["rules"]) == 3

    retired_generic_records = await test_client.get(
        "/v1/firm-intelligence/records",
        headers=headers,
        params={"record_type": "criteria"},
    )
    assert retired_generic_records.status_code == 404

    standards = await test_client.get(
        "/v1/firm-intelligence/standards",
        headers=headers,
        params={
            "deal_type": "acquisition",
            "asset_class": "industrial",
            "country_code": "za",
        },
    )
    assert standards.status_code == 200, standards.text
    assert standards.json()["total"] == 1
    standard = standards.json()["standards"][0]
    assert standard["policy_version_id"] == version_id
    assert standard["name"] == "South Africa Acquisition Policy"
    assert standard["rule_count"] == 3
    assert standard["authority_rule_count"] == 0

    standard_detail = await test_client.get(
        f"/v1/firm-intelligence/standards/{version_id}",
        headers=headers,
    )
    assert standard_detail.status_code == 200, standard_detail.text
    assert len(standard_detail.json()["rules"]) == 3
    publication = standard_detail.json()["publication"]
    assert publication["title"] == "South Africa Acquisition Policy"
    assert publication["applicability"]["deal_types"] == ["acquisition"]
    assert len(publication["expectations"]) == 3
    assert all(item["how_cyrenza_applies"] for item in publication["expectations"])
    assert "professional judgment" in publication["application_note"]

    immutable = await test_client.post(
        f"/v1/workspaces/test-ws-001/firm-policy-sets/{policy_set_id}/versions/{version_id}/rules",
        headers=headers,
        json={**rules[0], "rule_code": "LATE-RULE"},
    )
    assert immutable.status_code == 409

    evaluated = await test_client.post(
        f"/v1/deals/{deal_id}/policy-evaluations",
        headers=headers,
        json={"underwriting_run_id": run_id},
    )
    assert evaluated.status_code == 201, evaluated.text
    assert len(evaluated.json()) == 1
    evaluation = evaluated.json()[0]
    evaluation_id = evaluation["policy_evaluation_id"]
    assert evaluation["policy_version_id"] == version_id
    assert evaluation["status"] == "failed"
    statuses = {row["rule_code"]: row["status"] for row in evaluation["results"]}
    assert statuses == {
        "ACQ-EVID-001": "passed",
        "ACQ-DSCR-001": "failed",
        "ACQ-SCEN-001": "passed",
    }

    requested = await test_client.post(
        f"/v1/deals/{deal_id}/policy-evaluations/{evaluation_id}/exceptions",
        headers=headers,
        json={
            "policy_rule_id": rule_ids["ACQ-DSCR-001"],
            "rationale": "The acquisition is all-equity at close and the DSCR applies only after refinancing.",
        },
    )
    assert requested.status_code == 201, requested.text
    exception_id = requested.json()["policy_exception_id"]

    exceptions = await test_client.get(
        f"/v1/deals/{deal_id}/policy-evaluations/{evaluation_id}/exceptions",
        headers=headers,
    )
    assert exceptions.status_code == 200, exceptions.text
    assert exceptions.json()[0]["policy_exception_id"] == exception_id
    assert exceptions.json()[0]["status"] == "pending"

    decided = await test_client.post(
        f"/v1/deals/{deal_id}/policy-evaluations/{evaluation_id}/exceptions/{exception_id}/decision",
        headers=headers,
        json={
            "decision": "approved",
            "note": "Approved only for the all-equity acquisition structure.",
        },
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["status"] == "approved"

    listed = await test_client.get(
        f"/v1/deals/{deal_id}/policy-evaluations?underwriting_run_id={run_id}",
        headers=headers,
    )
    assert listed.status_code == 200, listed.text
    updated = listed.json()[0]
    assert updated["status"] == "passed"
    dscr_result = next(row for row in updated["results"] if row["rule_code"] == "ACQ-DSCR-001")
    assert dscr_result["status"] == "passed_by_exception"
    assert dscr_result["exception"]["status"] == "approved"
