"""CRE property, deal workspace and evidence-foundation API tests."""

from __future__ import annotations

from decimal import Decimal

import pytest

from tests.conftest import auth_headers


def _session_factory_from(test_client):
    return test_client._transport.app.state.session_factory_test


async def _create_property(test_client) -> dict:
    response = await test_client.post(
        "/v1/properties",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Harbour Exchange",
            "property_code": " hx-001 ",
            "asset_class": "office",
            "address_line_1": "1 Dock Road",
            "city": "Cape Town",
            "country_code": "za",
            "gross_leasable_area": "12500.50",
            "area_unit": "sqm",
            "currency": "zar",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["property"]


async def _create_deal(test_client, property_id: str) -> dict:
    response = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "property_id": property_id,
            "name": "Harbour Exchange Acquisition",
            "deal_code": " cape-hx-2026 ",
            "deal_type": "acquisition",
            "currency": "zar",
            "target_price": "385000000.00",
            "as_of_date": "2026-07-10",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["deal"]


@pytest.mark.asyncio
async def test_cre_deal_endpoints_require_auth(test_client) -> None:
    property_response = await test_client.get(
        "/v1/properties",
        params={"workspace_id": "test-ws-001"},
    )
    deal_response = await test_client.get(
        "/v1/deals",
        params={"workspace_id": "test-ws-001"},
    )
    assert property_response.status_code in (401, 403)
    assert deal_response.status_code in (401, 403)


@pytest.mark.asyncio
async def test_property_and_deal_workspace_lifecycle(test_client) -> None:
    property_row = await _create_property(test_client)
    assert property_row["property_code"] == "HX-001"
    assert property_row["address"]["country_code"] == "ZA"
    assert property_row["currency"] == "ZAR"

    duplicate = await test_client.post(
        "/v1/properties",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Duplicate",
            "property_code": "HX-001",
            "asset_class": "office",
        },
    )
    assert duplicate.status_code == 409

    deal = await _create_deal(test_client, property_row["property_id"])
    assert deal["deal_code"] == "CAPE-HX-2026"
    assert deal["stage"] == "screening"
    assert deal["currency"] == "ZAR"

    detail = await test_client.get(
        f"/v1/deals/{deal['deal_id']}",
        headers=auth_headers(),
    )
    assert detail.status_code == 200
    assert detail.json()["property"]["property_id"] == property_row["property_id"]
    assert set(detail.json()) == {
        "deal",
        "property",
        "properties",
        "capabilities",
    }
    capabilities = detail.json()["capabilities"]
    assert capabilities["workspace_role"] == "owner"
    assert capabilities["can_review_tables"] is True
    assert capabilities["can_finalize_decision"] is None

    updated = await test_client.patch(
        f"/v1/deals/{deal['deal_id']}",
        headers=auth_headers(),
        json={"stage": "underwriting", "metadata": {"source": "broker"}},
    )
    assert updated.status_code == 200
    assert updated.json()["deal"]["stage"] == "underwriting"
    assert updated.json()["deal"]["metadata"] == {"source": "broker"}

    listed = await test_client.get(
        "/v1/deals",
        params={"workspace_id": "test-ws-001", "stage": "underwriting"},
        headers=auth_headers(),
    )
    assert listed.status_code == 200
    assert listed.json()["count"] == 1
    assert listed.json()["deals"][0]["deal_id"] == deal["deal_id"]
    assert listed.json()["capabilities"]["can_create_deal"] is True


@pytest.mark.asyncio
async def test_deal_openapi_uses_named_response_contracts(test_client) -> None:
    schema = test_client._transport.app.openapi()

    detail_schema = schema["paths"]["/v1/deals/{deal_id}"]["get"]["responses"]["200"]["content"]["application/json"][
        "schema"
    ]
    list_schema = schema["paths"]["/v1/deals"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]

    assert detail_schema["$ref"].endswith("/DealDetailResponse")
    assert list_schema["$ref"].endswith("/DealListResponse")


@pytest.mark.asyncio
async def test_deal_contract_and_non_property_subject_creation(test_client) -> None:
    contract = await test_client.get(
        "/v1/deals/contract",
        params={"workspace_id": "test-ws-001"},
        headers=auth_headers(),
    )
    assert contract.status_code == 200, contract.text
    assert contract.json()["initial_stage_by_deal_type"] == {
        "acquisition": "screening",
        "refinance": "identified",
        "debt_placement": "mandate",
        "development": "opportunity",
        "lease_transaction": "requirement",
        "disposition": "hold_sell",
        "workout": "watchlist",
        "asset_review": "opened",
    }

    created = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Midtown Tenant Requirement",
            "deal_type": "lease_transaction",
            "subject_label": "Midtown office requirement",
        },
    )
    assert created.status_code == 201, created.text
    deal = created.json()["deal"]
    assert deal["property_id"] is None
    assert deal["subject_label"] == "Midtown office requirement"
    assert deal["stage"] == "requirement"
    assert deal["currency"] == "XXX"
    assert deal["assigned_user_id"] == "test-user-123"

    established_economics = await test_client.patch(
        f"/v1/deals/{deal['deal_id']}",
        headers=auth_headers(),
        json={
            "currency": "usd",
            "headline_amount_type": "annual_base_rent",
            "headline_amount": "720000",
        },
    )
    assert established_economics.status_code == 200, established_economics.text
    established_deal = established_economics.json()["deal"]
    assert established_deal["currency"] == "USD"
    assert established_deal["headline_amount_type"] == "annual_base_rent"
    assert Decimal(established_deal["headline_amount"]) == Decimal("720000")

    untyped_amount = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Untyped Asset Review",
            "deal_type": "asset_review",
            "subject_label": "Existing portfolio review",
            "currency": "USD",
            "headline_amount": "1000000",
        },
    )
    assert untyped_amount.status_code == 422

    lease_amount = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Midtown Lease Economics",
            "deal_type": "lease_transaction",
            "subject_label": "Midtown office requirement",
            "currency": "USD",
            "headline_amount_type": "occupancy_cost",
            "headline_amount": "950000",
        },
    )
    assert lease_amount.status_code == 201, lease_amount.text
    lease_deal = lease_amount.json()["deal"]
    assert lease_deal["headline_amount_type"] == "occupancy_cost"
    assert Decimal(lease_deal["headline_amount"]) == Decimal("950000")
    assert lease_deal["target_price"] is None

    invalid_legacy_patch = await test_client.patch(
        f"/v1/deals/{lease_deal['deal_id']}",
        headers=auth_headers(),
        json={"target_price": "1000000"},
    )
    assert invalid_legacy_patch.status_code == 422


@pytest.mark.asyncio
async def test_deal_record_lifecycle_preserves_commercial_state_and_activity(
    test_client,
) -> None:
    property_row = await _create_property(test_client)
    deal = await _create_deal(test_client, property_row["property_id"])
    deal_id = deal["deal_id"]

    completed = await test_client.patch(
        f"/v1/deals/{deal_id}",
        headers=auth_headers(),
        json={"stage": "closed"},
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["deal"]["stage"] == "closed"
    assert completed.json()["deal"]["status"] == "completed"

    archived = await test_client.patch(
        f"/v1/deals/{deal_id}",
        headers=auth_headers(),
        json={"status": "archived"},
    )
    assert archived.status_code == 200, archived.text
    assert archived.json()["deal"]["status"] == "archived"
    assert "_cyrenza_lifecycle" not in archived.json()["deal"]["metadata"]

    restored = await test_client.patch(
        f"/v1/deals/{deal_id}",
        headers=auth_headers(),
        json={"status": "active"},
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["deal"]["status"] == "completed"

    reopened = await test_client.patch(
        f"/v1/deals/{deal_id}",
        headers=auth_headers(),
        json={"stage": "underwriting"},
    )
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["deal"]["status"] == "active"

    held = await test_client.patch(
        f"/v1/deals/{deal_id}",
        headers=auth_headers(),
        json={"status": "on_hold"},
    )
    assert held.status_code == 200, held.text
    await test_client.patch(
        f"/v1/deals/{deal_id}",
        headers=auth_headers(),
        json={"status": "archived"},
    )
    restored_hold = await test_client.patch(
        f"/v1/deals/{deal_id}",
        headers=auth_headers(),
        json={"status": "active"},
    )
    assert restored_hold.status_code == 200, restored_hold.text
    assert restored_hold.json()["deal"]["status"] == "on_hold"

    activity = await test_client.get(
        f"/v1/deals/{deal_id}/activity",
        headers=auth_headers(),
    )
    assert activity.status_code == 200, activity.text
    event_types = {event["event_type"] for event in activity.json()["events"]}
    assert {
        "deal_created",
        "deal_stage_changed",
        "deal_archived",
        "deal_restored",
        "deal_status_changed",
    } <= event_types


@pytest.mark.asyncio
async def test_deal_commercial_context_can_mature_after_creation(test_client) -> None:
    created = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Northbank Debt Placement",
            "deal_type": "debt_placement",
            "subject_label": "Northbank financing requirement",
        },
    )
    assert created.status_code == 201, created.text
    deal_id = created.json()["deal"]["deal_id"]

    origin = await test_client.put(
        f"/v1/deals/{deal_id}/origin",
        headers=auth_headers(),
        json={
            "channel": "borrower_relationship",
            "relationship": "Northbank Holdings",
            "reference": "2026 refinancing instruction",
        },
    )
    assert origin.status_code == 200, origin.text
    assert origin.json()["commercial_context"]["origin"]["channel"] == "borrower_relationship"

    participant = await test_client.post(
        f"/v1/deals/{deal_id}/participants",
        headers=auth_headers(),
        json={"role": "borrower", "name": "Northbank Holdings"},
    )
    assert participant.status_code == 201, participant.text
    participant_row = participant.json()["commercial_context"]["participants"][0]

    updated_participant = await test_client.patch(
        f"/v1/deals/{deal_id}/participants/{participant_row['participant_id']}",
        headers=auth_headers(),
        json={"role": "sponsor", "name": "Northbank Capital"},
    )
    assert updated_participant.status_code == 200, updated_participant.text
    assert updated_participant.json()["commercial_context"]["participants"][0]["name"] == "Northbank Capital"

    deadline = await test_client.post(
        f"/v1/deals/{deal_id}/critical-dates",
        headers=auth_headers(),
        json={
            "date_type": "target_close",
            "date": "2026-11-30",
            "label": "Target funding",
        },
    )
    assert deadline.status_code == 201, deadline.text
    deadline_row = deadline.json()["commercial_context"]["critical_dates"][0]

    revised_deadline = await test_client.patch(
        f"/v1/deals/{deal_id}/critical-dates/{deadline_row['critical_date_id']}",
        headers=auth_headers(),
        json={"date": "2026-12-15", "label": "Revised funding"},
    )
    assert revised_deadline.status_code == 200, revised_deadline.text
    assert revised_deadline.json()["commercial_context"]["critical_dates"][0]["date"] == "2026-12-15"

    removed_participant = await test_client.delete(
        f"/v1/deals/{deal_id}/participants/{participant_row['participant_id']}",
        headers=auth_headers(),
    )
    assert removed_participant.status_code == 204
    removed_deadline = await test_client.delete(
        f"/v1/deals/{deal_id}/critical-dates/{deadline_row['critical_date_id']}",
        headers=auth_headers(),
    )
    assert removed_deadline.status_code == 204
    removed_origin = await test_client.delete(
        f"/v1/deals/{deal_id}/origin",
        headers=auth_headers(),
    )
    assert removed_origin.status_code == 204

    context = await test_client.get(
        f"/v1/deals/{deal_id}/commercial-context",
        headers=auth_headers(),
    )
    assert context.status_code == 200, context.text
    assert context.json()["commercial_context"]["origin"] is None
    assert context.json()["commercial_context"]["participants"] == []
    assert context.json()["commercial_context"]["critical_dates"] == []


@pytest.mark.asyncio
async def test_only_archived_empty_deals_can_be_permanently_deleted(test_client) -> None:
    empty = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Mistaken Duplicate",
            "deal_type": "asset_review",
            "subject_label": "Duplicate record",
        },
    )
    assert empty.status_code == 201, empty.text
    empty_id = empty.json()["deal"]["deal_id"]
    not_archived = await test_client.delete(
        f"/v1/deals/{empty_id}",
        headers=auth_headers(),
    )
    assert not_archived.status_code == 409
    await test_client.patch(
        f"/v1/deals/{empty_id}",
        headers=auth_headers(),
        json={"status": "archived"},
    )
    deleted = await test_client.delete(
        f"/v1/deals/{empty_id}",
        headers=auth_headers(),
    )
    assert deleted.status_code == 204, deleted.text
    missing = await test_client.get(
        f"/v1/deals/{empty_id}",
        headers=auth_headers(),
    )
    assert missing.status_code == 404

    governed = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Governed Deal",
            "deal_type": "acquisition",
            "subject_label": "Governed subject",
        },
    )
    assert governed.status_code == 201, governed.text
    governed_id = governed.json()["deal"]["deal_id"]
    assert "professional_work_id" not in governed.json()
    governed_work = await test_client.post(
        "/v1/professional-work",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "deal_context_id": governed_id,
            "assignment_type": "deal_screening",
            "title": "Initial screening",
            "purpose": "Determine whether the opportunity should advance",
            "expected_outputs": ["screening conclusion"],
            "subjects": [
                {"subject_type": "deal", "subject_id": governed_id, "role": "primary"},
            ],
            "responsibility_manifest": {
                "cyrenza_produces": ["source-connected screening"],
                "client_provides": ["complete Deal evidence"],
                "client_retains": ["professional judgment and final authority"],
            },
        },
    )
    assert governed_work.status_code == 201, governed_work.text
    assert governed_work.json()["professional_work"]["deal_context_id"] == governed_id
    await test_client.patch(
        f"/v1/deals/{governed_id}",
        headers=auth_headers(),
        json={"status": "archived"},
    )
    retained = await test_client.delete(
        f"/v1/deals/{governed_id}",
        headers=auth_headers(),
    )
    assert retained.status_code == 409, retained.text
    assert retained.json()["detail"]["blocking_records"] == {"professional_work": 1}


@pytest.mark.asyncio
async def test_deal_commercial_context_room_and_activity_are_composed_server_side(
    test_client,
) -> None:
    created = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Northbank Logistics Acquisition",
            "deal_type": "acquisition",
            "subject_label": "Northbank Logistics Centre",
            "currency": "USD",
            "origin": {
                "channel": "broker_email",
                "relationship": "JLL industrial team",
                "reference": "Northbank launch email",
            },
            "participants": [
                {"role": "broker", "name": "JLL"},
                {"role": "seller", "name": "Northbank Holdings"},
            ],
            "critical_dates": [
                {
                    "date_type": "bid_deadline",
                    "date": "2026-09-05",
                    "label": "First-round bid",
                }
            ],
        },
    )
    assert created.status_code == 201, created.text
    deal_id = created.json()["deal"]["deal_id"]

    context = await test_client.get(
        f"/v1/deals/{deal_id}/commercial-context",
        headers=auth_headers(),
    )
    assert context.status_code == 200, context.text
    commercial_context = context.json()["commercial_context"]
    assert {key: commercial_context["origin"][key] for key in ("channel", "relationship", "reference")} == {
        "channel": "broker_email",
        "relationship": "JLL industrial team",
        "reference": "Northbank launch email",
    }
    assert [{"role": row["role"], "name": row["name"]} for row in commercial_context["participants"]] == [
        {"role": "broker", "name": "JLL"},
        {"role": "seller", "name": "Northbank Holdings"},
    ]
    assert [
        {
            "date_type": row["date_type"],
            "date": row["date"],
            "label": row["label"],
        }
        for row in commercial_context["critical_dates"]
    ] == [
        {
            "date_type": "bid_deadline",
            "date": "2026-09-05",
            "label": "First-round bid",
        }
    ]
    assert commercial_context["attention"] == []

    filtered = await test_client.get(
        "/v1/deals",
        headers=auth_headers(),
        params={
            "workspace_id": "test-ws-001",
            "origin_channel": "broker_email",
            "counterparty": "Northbank",
            "critical_date_type": "bid_deadline",
        },
    )
    assert filtered.status_code == 200, filtered.text
    assert [row["deal_id"] for row in filtered.json()["deals"]] == [deal_id]
    assert filtered.json()["deals"][0]["critical_date"] == "2026-09-05"

    room = await test_client.get(
        f"/v1/deals/{deal_id}/deal-room",
        headers=auth_headers(),
    )
    assert room.status_code == 200, room.text
    assert room.json()["evidence"] == []
    assert room.json()["provenance"] == {
        "canonical_source": "vault",
        "deal_id": deal_id,
        "evidence_contract": "deal_room_v1",
    }

    activity = await test_client.get(
        f"/v1/deals/{deal_id}/activity",
        headers=auth_headers(),
    )
    assert activity.status_code == 200, activity.text
    assert activity.json()["events"][0]["event_type"] == "deal_created"
    assert activity.json()["events"][0]["object_type"] == "deal"


@pytest.mark.asyncio
async def test_deal_list_is_a_paginated_cre_read_model(test_client) -> None:
    from datetime import date

    from cyrenza.models import (
        DealDiligenceIssueRow,
        DealDocumentRow,
        DealRow,
        DealVarianceRow,
        VaultFileRow,
    )

    property_row = await _create_property(test_client)
    deal = await _create_deal(test_client, property_row["property_id"])
    factory = _session_factory_from(test_client)
    async with factory() as session:
        deal_row = await session.get(DealRow, deal["deal_id"])
        deal_row.assigned_user_id = "test-user-123"
        deal_row.target_close_date = date(2026, 9, 30)
        vault_file = VaultFileRow(
            id="deal-list-pending-file",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="Pending Environmental Report.pdf",
            document_type="pdf",
            size_bytes=100,
            storage_path="test/pending-environmental.pdf",
            status="ready",
            security_status="clean",
            owner_id="test-user-123",
        )
        document = DealDocumentRow(
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal_row.id,
            vault_file_id=vault_file.id,
            document_kind="environmental",
            extraction_status="pending",
            review_status="unreviewed",
            linked_by_user_id="test-user-123",
        )
        variance = DealVarianceRow(
            tenant_id="test-tenant-456",
            deal_id=deal_row.id,
            category="operating_statement",
            canonical_key="net_operating_income",
            left_label="Reported NOI",
            right_label="Rebuilt NOI",
            left_value={"value": 10_000_000},
            right_value={"value": 9_000_000},
            materiality="material",
            status="open",
        )
        issue = DealDiligenceIssueRow(
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            deal_id=deal_row.id,
            title="Environmental report remains outstanding",
            category="environmental",
            severity="high",
            status="open",
            description="The Phase I environmental report is not available.",
            due_date=date(2026, 8, 15),
        )
        from tests.production_ownership import own_production

        own_production(session, issue, user_id="test-user-123")
        session.add_all([vault_file, document, variance, issue])
        await session.commit()

    listed = await test_client.get(
        "/v1/deals",
        headers=auth_headers(),
        params={
            "workspace_id": "test-ws-001",
            "q": "Harbour Exchange",
            "deal_type": "acquisition",
            "asset_class": "office",
            "owner_user_id": "test-user-123",
            "attention_only": True,
            "critical_from": "2026-08-01",
            "critical_to": "2026-10-01",
            "offset": 0,
            "limit": 1,
        },
    )
    assert listed.status_code == 200, listed.text
    payload = listed.json()
    assert payload["count"] == 1
    assert payload["total"] == 1
    assert payload["offset"] == 0
    assert payload["limit"] == 1
    assert payload["has_more"] is False
    item = payload["deals"][0]
    assert item["property"] == {
        "property_id": property_row["property_id"],
        "name": "Harbour Exchange",
        "asset_class": "office",
        "city": "Cape Town",
        "region": None,
        "country_code": "ZA",
    }
    assert item["owner"]["name"] == "testuser"
    assert item["attention"] == {
        "total": 3,
        "material": 2,
        "open_material_variances": 1,
        "open_diligence_issues": 1,
        "open_blocking_issues": 1,
        "documents_needing_attention": 1,
    }
    assert item["critical_date"] == "2026-08-15"
    assert item["critical_date_kind"] == "diligence_due"
    assert item["latest_activity_at"]

    invalid_period = await test_client.get(
        "/v1/deals",
        headers=auth_headers(),
        params={
            "workspace_id": "test-ws-001",
            "critical_from": "2026-10-01",
            "critical_to": "2026-08-01",
        },
    )
    assert invalid_period.status_code == 422


@pytest.mark.asyncio
async def test_deal_intake_atomically_creates_property_and_deal(test_client) -> None:
    response = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Atlantic Quarter Acquisition",
            "deal_code": "AQ-2026",
            "deal_type": "acquisition",
            "currency": "zar",
            "target_price": "725000000",
            "property": {
                "name": "Atlantic Quarter",
                "property_code": "AQ-CPT",
                "asset_class": "mixed_use",
                "address_line_1": "1 Atlantic Avenue",
                "city": "Cape Town",
                "region": "Western Cape",
                "country_code": "za",
                "gross_leasable_area": "28400",
                "area_unit": "sqm",
            },
        },
    )

    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["deal"]["property_id"] == payload["property"]["property_id"]
    assert payload["property"]["property_code"] == "AQ-CPT"
    assert payload["property"]["currency"] == "ZAR"
    assert payload["property"]["address"]["country_code"] == "ZA"

    detail = await test_client.get(
        f"/v1/deals/{payload['deal']['deal_id']}",
        headers=auth_headers(),
    )
    assert detail.status_code == 200
    assert detail.json()["property"]["name"] == "Atlantic Quarter"
    assert "summary" not in detail.json()
    assert "brief" not in detail.json()


@pytest.mark.asyncio
async def test_deal_intake_rejects_ambiguous_property_source(test_client) -> None:
    property_row = await _create_property(test_client)
    response = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Ambiguous Acquisition",
            "deal_type": "acquisition",
            "property_id": property_row["property_id"],
            "property": {
                "name": "Another Property",
                "asset_class": "office",
            },
        },
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_failed_atomic_deal_intake_does_not_leave_orphan_property(test_client) -> None:
    property_row = await _create_property(test_client)
    await _create_deal(test_client, property_row["property_id"])

    response = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Duplicate Code Acquisition",
            "deal_code": "CAPE-HX-2026",
            "deal_type": "acquisition",
            "property": {
                "name": "Should Not Persist",
                "property_code": "NO-ORPHAN",
                "asset_class": "industrial",
            },
        },
    )
    assert response.status_code == 409

    properties = await test_client.get(
        "/v1/properties",
        params={"workspace_id": "test-ws-001"},
        headers=auth_headers(),
    )
    assert properties.status_code == 200
    assert all(row["property_code"] != "NO-ORPHAN" for row in properties.json()["properties"])


@pytest.mark.asyncio
async def test_deal_rejects_property_from_another_workspace(test_client) -> None:
    property_row = await _create_property(test_client)
    response = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "not-the-property-workspace",
            "property_id": property_row["property_id"],
            "name": "Invalid Deal",
            "deal_type": "acquisition",
        },
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_deal_document_and_evidence_chain(test_client) -> None:
    from cyrenza.models import (
        DealVarianceRow,
        ExtractedFieldRow,
        ExtractedFieldSourceRow,
        VaultFileRow,
    )

    property_row = await _create_property(test_client)
    deal = await _create_deal(test_client, property_row["property_id"])

    factory = _session_factory_from(test_client)
    async with factory() as session:
        session.add(
            VaultFileRow(
                id="vault-rent-roll-001",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                filename="harbour-exchange-rent-roll.xlsx",
                document_type="xlsx",
                size_bytes=4096,
                storage_path="test/harbour-exchange-rent-roll.xlsx",
                status="ready",
                owner_id="test-user-123",
                version=1,
                is_latest=True,
            )
        )
        await session.commit()

    linked = await test_client.post(
        f"/v1/deals/{deal['deal_id']}/documents",
        headers=auth_headers(),
        json={
            "vault_file_id": "vault-rent-roll-001",
            "document_kind": "rent_roll",
            "source_party": "Seller broker",
            "as_of_date": "2026-06-30",
            "is_primary": True,
        },
    )
    assert linked.status_code == 201, linked.text
    document = linked.json()["document"]
    assert document["document_kind"] == "rent_roll"
    assert document["filename"] == "harbour-exchange-rent-roll.xlsx"
    assert document["extraction_status"] == "pending"
    assert document["review_status"] == "unreviewed"

    duplicate = await test_client.post(
        f"/v1/deals/{deal['deal_id']}/documents",
        headers=auth_headers(),
        json={
            "vault_file_id": "vault-rent-roll-001",
            "document_kind": "rent_roll",
        },
    )
    assert duplicate.status_code == 409

    async with factory() as session:
        scheduled_rent = ExtractedFieldRow(
            tenant_id="test-tenant-456",
            deal_id=deal["deal_id"],
            canonical_key="rent_roll.total_scheduled_base_rent",
            value={"amount": "1250000.00"},
            display_value="R1,250,000",
            data_type="money",
            currency="ZAR",
            confidence=0.98,
        )
        collected_rent = ExtractedFieldRow(
            tenant_id="test-tenant-456",
            deal_id=deal["deal_id"],
            canonical_key="operating_statement.total_collected_base_rent",
            value={"amount": "1180000.00"},
            display_value="R1,180,000",
            data_type="money",
            currency="ZAR",
            confidence=0.97,
        )
        session.add_all([scheduled_rent, collected_rent])
        await session.flush()
        session.add(
            ExtractedFieldSourceRow(
                tenant_id="test-tenant-456",
                deal_id=deal["deal_id"],
                extracted_field_id=scheduled_rent.id,
                deal_document_id=document["document_id"],
                sheet_name="Rent Roll",
                cell_range="H2:H38",
                quoted_text="Total scheduled base rent",
            )
        )
        session.add(
            DealVarianceRow(
                tenant_id="test-tenant-456",
                deal_id=deal["deal_id"],
                category="rent_roll_vs_operating_statement",
                canonical_key="base_rent",
                left_field_id=scheduled_rent.id,
                right_field_id=collected_rent.id,
                left_label="Scheduled base rent",
                right_label="Collected base rent",
                left_value={"amount": "1250000.00"},
                right_value={"amount": "1180000.00"},
                difference_amount=Decimal("70000.00"),
                difference_percent=Decimal("5.932203"),
                financial_impact=Decimal("70000.00"),
                currency="ZAR",
                materiality="material",
                status="open",
            )
        )
        await session.commit()

    documents = await test_client.get(
        f"/v1/deals/{deal['deal_id']}/documents",
        headers=auth_headers(),
    )
    assert documents.status_code == 200
    assert documents.json()["count"] == 1

    detail = await test_client.get(
        f"/v1/deals/{deal['deal_id']}",
        headers=auth_headers(),
    )
    assert detail.status_code == 200
    assert "summary" not in detail.json()
    assert "brief" not in detail.json()


@pytest.mark.asyncio
async def test_deal_is_tenant_isolated(test_client) -> None:
    property_row = await _create_property(test_client)
    deal = await _create_deal(test_client, property_row["property_id"])
    response = await test_client.get(
        f"/v1/deals/{deal['deal_id']}",
        headers=auth_headers(tenant_id="different-tenant"),
    )
    assert response.status_code == 404
