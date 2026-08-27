"""First-class Tabular Review contract and professional-governance tests."""
from __future__ import annotations

import asyncio
import io

import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from tests.conftest import auth_headers


async def _deal_with_documents(test_client) -> tuple[str, list[str]]:
    from cyrenza.models import VaultFileRow

    prop = await test_client.post(
        "/v1/properties", headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001", "name": "Atlantic Quarter",
            "asset_class": "retail",
        },
    )
    assert prop.status_code == 201, prop.text
    deal = await test_client.post(
        "/v1/deals", headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "property_id": prop.json()["property"]["property_id"],
            "name": "Atlantic Quarter Acquisition", "deal_type": "acquisition",
            "currency": "ZAR",
        },
    )
    assert deal.status_code == 201, deal.text
    deal_id = deal.json()["deal"]["deal_id"]
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        for file_id, filename in (
            ("tabular-base-lease", "Anchor Tenant Base Lease.pdf"),
            ("tabular-amendment", "Anchor Tenant Amendment 1.pdf"),
        ):
            session.add(VaultFileRow(
                id=file_id, tenant_id="test-tenant-456",
                workspace_id="test-ws-001", filename=filename,
                document_type="pdf", size_bytes=100,
                storage_path=f"test/{filename}", status="ready",
                owner_id="test-user-123",
            ))
        await session.commit()
    document_ids = []
    for file_id, kind in (
        ("tabular-base-lease", "lease"),
        ("tabular-amendment", "lease_amendment"),
    ):
        response = await test_client.post(
            f"/v1/deals/{deal_id}/documents", headers=auth_headers(),
            json={"vault_file_id": file_id, "document_kind": kind},
        )
        assert response.status_code == 201, response.text
        document_ids.append(response.json()["document"]["document_id"])
    return deal_id, document_ids


async def _wait_for_run(test_client, deal_id: str, review_id: str, run_id: str):
    for _ in range(100):
        response = await test_client.get(
            f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/runs/{run_id}",
            headers=auth_headers(),
        )
        assert response.status_code == 200, response.text
        if response.json()["status"] in {"completed", "partial", "failed", "cancelled"}:
            return response.json()
        await asyncio.sleep(0.02)
    raise AssertionError("Tabular run did not finish")


@pytest.mark.asyncio
async def test_tabular_composes_deal_documents_without_manual_rows(test_client) -> None:
    deal_id, document_ids = await _deal_with_documents(test_client)
    created = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "title": "Document comparison",
            "row_subject_type": "document",
            "source_strategy": "all_deal_documents",
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["row_count"] == 2
    review_id = created.json()["id"]
    grid = await test_client.get(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/grid",
        headers=auth_headers(),
    )
    assert grid.status_code == 200, grid.text
    assert {row["subject_id"] for row in grid.json()["rows"]} == set(document_ids)
    assert len(grid.json()["row_sources"]) == 2

    recomposed = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/compose",
        headers=auth_headers(),
        json={},
    )
    assert recomposed.status_code == 200, recomposed.text
    assert recomposed.json()["created_rows"] == 0


@pytest.mark.asyncio
async def test_complete_tabular_review_governance_promotion_and_export(test_client) -> None:
    from cyrenza.models import (
        ExtractedFieldRow,
        UserRow,
        WorkspaceMemberRow,
        WorkspaceRow,
    )

    deal_id, document_ids = await _deal_with_documents(test_client)
    created = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews", headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "title": "Lease Review – Acquisition Diligence",
            "purpose": "Determine current-effective anchor lease economics",
            "row_subject_type": "document_group",
            "instructions": "Read the base lease with every amendment as one legal chain.",
            "source_strategy": "selected",
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["owner_user_id"] == "test-user-123"
    review_id = created.json()["id"]
    second_review = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews", headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "title": "Lease Review – Renewal Options",
            "row_subject_type": "lease",
        },
    )
    assert second_review.status_code == 201, second_review.text
    reviews = await test_client.get(
        f"/v1/deals/{deal_id}/tabular-reviews", headers=auth_headers(),
    )
    assert {item["id"] for item in reviews.json()["items"]} == {
        review_id, second_review.json()["id"],
    }

    async def add_column(payload):
        response = await test_client.post(
            f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/columns",
            headers=auth_headers(), json=payload,
        )
        assert response.status_code == 201, response.text
        return response.json()

    noi = await add_column({
        "key": "rebuilt_noi", "label": "Rebuilt NOI",
        "data_type": "money", "mode": "manual",
    })
    price = await add_column({
        "key": "purchase_price", "label": "Purchase price",
        "data_type": "money", "mode": "manual",
    })
    cap_rate = await add_column({
        "key": "going_in_cap_rate", "label": "Going-in cap rate",
        "data_type": "cap_rate", "mode": "deterministic_calculation",
        "dependency_column_ids": [noi["id"], price["id"]],
        "calculation": {
            "operation": "cap_rate",
            "operands": [
                {"column_id": noi["id"]}, {"column_id": price["id"]},
            ],
        },
    })
    row = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/rows",
        headers=auth_headers(),
        json={
            "record_key": "anchor-tenant", "label": "Anchor Tenant",
            "subject_type": "document_group",
            "source_document_ids": document_ids,
        },
    )
    assert row.status_code == 201, row.text
    assert row.json()["source_count"] == 2

    grid = await test_client.get(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/grid",
        headers=auth_headers(),
    )
    assert grid.status_code == 200, grid.text
    assert len(grid.json()["cells"]) == 3
    assert len(grid.json()["row_sources"]) == 2
    cells = {cell["column_id"]: cell for cell in grid.json()["cells"]}

    for column, value, display in (
        (noi, 42_000_000, "R42.0m"),
        (price, 480_000_000, "R480.0m"),
    ):
        response = await test_client.patch(
            f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/cells/"
            f"{cells[column['id']]['id']}",
            headers=auth_headers(),
            json={
                "value": value, "display_value": display,
                "reason": "Professional manual input",
                "expected_revision": 0,
            },
        )
        assert response.status_code == 200, response.text

    run = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/runs",
        headers=auth_headers(),
        json={
            "idempotency_key": "cap-rate-run-0001",
            "column_ids": [cap_rate["id"]],
        },
    )
    assert run.status_code == 202, run.text
    completed = await _wait_for_run(
        test_client, deal_id, review_id, run.json()["id"],
    )
    assert completed["status"] == "completed"
    assert completed["completed_cells"] == 1

    grid = (await test_client.get(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/grid",
        headers=auth_headers(),
    )).json()
    cap_cell = next(cell for cell in grid["cells"] if cell["column_id"] == cap_rate["id"])
    assert cap_cell["value"] == pytest.approx(0.0875)
    assert cap_cell["basis"] == "Deterministic CRE calculation"
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        unapproved = list((await session.scalars(select(ExtractedFieldRow).where(
            ExtractedFieldRow.deal_id == deal_id,
        ))).all())
        assert unapproved == []

    reviewed = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/review",
        headers=auth_headers(),
        json={"action": "review", "cell_ids": [cap_cell["id"]]},
    )
    assert reviewed.status_code == 200, reviewed.text

    async with factory() as session:
        workspace = await session.get(WorkspaceRow, "test-ws-001")
        workspace.is_personal = False
        session.add(UserRow(
            id="tabular-reviewer", tenant_id="test-tenant-456",
            email="reviewer@cyrenza.com", role="user", status="active",
            email_verified=True,
        ))
        session.add(WorkspaceMemberRow(
            tenant_id="test-tenant-456", workspace_id="test-ws-001",
            user_id="tabular-reviewer", role="editor",
        ))
        await session.commit()
    reviewer_headers = auth_headers(user_id="tabular-reviewer", role="user")
    verified = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/review",
        headers=reviewer_headers,
        json={"action": "verify", "cell_ids": [cap_cell["id"]]},
    )
    assert verified.status_code == 200, verified.text
    locked = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/review",
        headers=reviewer_headers,
        json={"action": "lock", "cell_ids": [cap_cell["id"]]},
    )
    assert locked.status_code == 200, locked.text

    position = await test_client.get(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/position",
        headers=reviewer_headers,
    )
    assert position.status_code == 200, position.text
    assert position.json()["can_accept"] is True
    assert position.json()["blocking_exception_count"] == 0
    accepted = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/acceptance",
        headers=reviewer_headers,
        json={
            "decision": "accepted",
            "note": "The completed schedule has no unresolved material exceptions.",
        },
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "accepted"
    assert accepted.json()["accepted_by_user_id"] == "tabular-reviewer"

    output_context = await test_client.get(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/output-context",
        headers=reviewer_headers,
    )
    assert output_context.status_code == 200, output_context.text
    assert output_context.json()["production_ready"] is True
    assert output_context.json()["rows"][0]["values"] == {
        "rebuilt_noi": 42_000_000,
        "purchase_price": 480_000_000,
        "going_in_cap_rate": pytest.approx(0.0875),
    }
    assert output_context.json()["exceptions"] == []

    promoted = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/promote",
        headers=reviewer_headers,
        json={
            "cell_id": cap_cell["id"], "canonical_key": "deal.going_in_cap_rate",
            "scope_type": "deal", "data_type": "number",
        },
    )
    assert promoted.status_code == 200, promoted.text
    async with factory() as session:
        fields = list((await session.scalars(select(ExtractedFieldRow).where(
            ExtractedFieldRow.deal_id == deal_id,
        ))).all())
        assert [field.canonical_key for field in fields] == ["deal.going_in_cap_rate"]

    second_run = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/runs",
        headers=auth_headers(),
        json={"idempotency_key": "cap-rate-run-0002", "column_ids": [cap_rate["id"]]},
    )
    second_result = await _wait_for_run(
        test_client, deal_id, review_id, second_run.json()["id"],
    )
    assert second_result["completed_cells"] == 0
    assert second_result["skipped_cells"] == 1

    price_cell = cells[price["id"]]
    concurrent = await asyncio.gather(
        test_client.patch(
            f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/cells/{price_cell['id']}",
            headers=auth_headers(),
            json={
                "value": 481_000_000, "display_value": "R481.0m",
                "reason": "Concurrent preparer correction", "expected_revision": 1,
            },
        ),
        test_client.patch(
            f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/cells/{price_cell['id']}",
            headers=reviewer_headers,
            json={
                "value": 482_000_000, "display_value": "R482.0m",
                "reason": "Concurrent reviewer correction", "expected_revision": 1,
            },
        ),
    )
    assert sorted(response.status_code for response in concurrent) == [200, 409]

    comment = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/comments",
        headers=auth_headers(),
        json={"cell_id": cap_cell["id"], "body": "Confirm committee-approved basis."},
    )
    assert comment.status_code == 201, comment.text
    resolved = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/comments/"
        f"{comment.json()['id']}/resolve",
        headers=reviewer_headers,
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"

    exported = await test_client.get(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/export",
        headers=auth_headers(),
    )
    assert exported.status_code == 200
    assert exported.content[:2] == b"PK"
    assert "attachment" in exported.headers["content-disposition"]
    workbook = load_workbook(io.BytesIO(exported.content), read_only=True)
    assert {
        "Review", "Evidence", "Comments", "Revisions", "Activity", "Review metadata",
    }.issubset(workbook.sheetnames)
    activity = await test_client.get(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/activity",
        headers=auth_headers(),
    )
    assert activity.status_code == 200, activity.text
    activity_types = {item["activity_type"] for item in activity.json()["items"]}
    assert {
        "review_created", "column_added", "row_added", "cell_updated",
        "cells_review", "cells_verify", "cells_lock", "cell_promoted",
    }.issubset(activity_types)


@pytest.mark.asyncio
async def test_template_reuses_column_keys_not_foreign_review_ids(test_client) -> None:
    deal_id, _ = await _deal_with_documents(test_client)
    template = await test_client.post(
        "/v1/tabular-templates", headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001", "name": "Firm Acquisition Returns",
            "row_subject_type": "custom", "source_strategy": "selected",
            "columns": [
                {"key": "noi", "label": "NOI", "data_type": "money", "mode": "manual"},
                {"key": "value", "label": "Value", "data_type": "money", "mode": "manual"},
                {
                    "key": "cap_rate", "label": "Cap rate", "data_type": "cap_rate",
                    "mode": "deterministic_calculation",
                    "dependency_column_keys": ["noi", "value"],
                    "calculation": {
                        "operation": "cap_rate",
                        "operands": [{"column_key": "noi"}, {"column_key": "value"}],
                    },
                },
            ],
        },
    )
    assert template.status_code == 201, template.text
    review = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews", headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001", "title": "Returns Review",
            "row_subject_type": "custom", "template_id": template.json()["id"],
        },
    )
    assert review.status_code == 201, review.text
    grid = await test_client.get(
        f"/v1/deals/{deal_id}/tabular-reviews/{review.json()['id']}/grid",
        headers=auth_headers(),
    )
    assert grid.status_code == 200, grid.text
    columns = {column["key"]: column for column in grid.json()["columns"]}
    assert columns["cap_rate"]["dependency_column_ids"] == [
        columns["noi"]["id"], columns["value"]["id"],
    ]
    assert columns["cap_rate"]["calculation"]["operands"] == [
        {"column_id": columns["noi"]["id"]},
        {"column_id": columns["value"]["id"]},
    ]

    cyclic = await test_client.post(
        "/v1/tabular-templates", headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001", "name": "Invalid Cycle",
            "row_subject_type": "custom",
            "columns": [
                {
                    "key": "first", "label": "First", "data_type": "number",
                    "mode": "deterministic_calculation",
                    "dependency_column_keys": ["second"],
                    "calculation": {
                        "operation": "add", "operands": [{"column_key": "second"}],
                    },
                },
                {
                    "key": "second", "label": "Second", "data_type": "number",
                    "mode": "deterministic_calculation",
                    "dependency_column_keys": ["first"],
                    "calculation": {
                        "operation": "add", "operands": [{"column_key": "first"}],
                    },
                },
            ],
        },
    )
    assert cyclic.status_code == 422


@pytest.mark.asyncio
async def test_failed_tabular_cell_can_be_corrected_and_retried(test_client) -> None:
    deal_id, _ = await _deal_with_documents(test_client)
    review = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews", headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001", "title": "Debt Yield Check",
            "row_subject_type": "custom",
        },
    )
    review_id = review.json()["id"]

    async def add_column(payload):
        response = await test_client.post(
            f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/columns",
            headers=auth_headers(), json=payload,
        )
        assert response.status_code == 201, response.text
        return response.json()

    numerator = await add_column({
        "key": "noi", "label": "NOI", "data_type": "money", "mode": "manual",
    })
    denominator = await add_column({
        "key": "loan_amount", "label": "Loan amount",
        "data_type": "money", "mode": "manual",
    })
    result_column = await add_column({
        "key": "debt_yield", "label": "Debt yield",
        "data_type": "debt_yield", "mode": "deterministic_calculation",
        "dependency_column_ids": [numerator["id"], denominator["id"]],
        "calculation": {
            "operation": "debt_yield",
            "operands": [
                {"column_id": numerator["id"]},
                {"column_id": denominator["id"]},
            ],
        },
    })
    row = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/rows",
        headers=auth_headers(),
        json={"record_key": "base", "label": "Base", "subject_type": "custom"},
    )
    row_id = row.json()["id"]
    grid = (await test_client.get(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/grid",
        headers=auth_headers(),
    )).json()
    cells = {cell["column_id"]: cell for cell in grid["cells"]}
    for column, value in ((numerator, 10), (denominator, 0)):
        saved = await test_client.patch(
            f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/cells/"
            f"{cells[column['id']]['id']}",
            headers=auth_headers(),
            json={"value": value, "reason": "Test input", "expected_revision": 0},
        )
        assert saved.status_code == 200, saved.text
    failed_run = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/runs",
        headers=auth_headers(),
        json={
            "idempotency_key": "debt-yield-failed",
            "column_ids": [result_column["id"]], "row_ids": [row_id],
        },
    )
    failed = await _wait_for_run(
        test_client, deal_id, review_id, failed_run.json()["id"],
    )
    assert failed["status"] == "partial"
    assert failed["failed_cells"] == 1

    corrected = await test_client.patch(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/cells/"
        f"{cells[denominator['id']]['id']}",
        headers=auth_headers(),
        json={"value": 100, "reason": "Correct zero denominator", "expected_revision": 1},
    )
    assert corrected.status_code == 200, corrected.text
    retry_run = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/runs",
        headers=auth_headers(),
        json={
            "idempotency_key": "debt-yield-retry",
            "column_ids": [result_column["id"]], "row_ids": [row_id],
        },
    )
    retried = await _wait_for_run(
        test_client, deal_id, review_id, retry_run.json()["id"],
    )
    assert retried["status"] == "completed"
    retried_grid = (await test_client.get(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/grid",
        headers=auth_headers(),
    )).json()
    result_cell = next(
        cell for cell in retried_grid["cells"]
        if cell["column_id"] == result_column["id"]
    )
    assert result_cell["value"] == pytest.approx(0.1)


@pytest.mark.asyncio
async def test_stale_sources_idempotency_pagination_and_permissions(test_client) -> None:
    from cyrenza.models import (
        DealDocumentRow,
        DealTabularRunEventRow,
        DealTabularRunRow,
        UserRow,
        VaultFileRow,
        WorkspaceMemberRow,
        WorkspaceRow,
    )

    deal_id, document_ids = await _deal_with_documents(test_client)
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        document = await session.get(DealDocumentRow, document_ids[0])
        file = await session.get(VaultFileRow, document.vault_file_id)
        file.content_hash = "current-version"
        workspace = await session.get(WorkspaceRow, "test-ws-001")
        workspace.is_personal = False
        session.add(UserRow(
            id="tabular-viewer", tenant_id="test-tenant-456",
            email="viewer@cyrenza.com", role="user", status="active",
            email_verified=True,
        ))
        session.add(WorkspaceMemberRow(
            tenant_id="test-tenant-456", workspace_id="test-ws-001",
            user_id="tabular-viewer", role="viewer",
        ))
        await session.commit()

    review = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews", headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001", "title": "Stale Lease Review",
            "row_subject_type": "document", "source_strategy": "selected",
        },
    )
    review_id = review.json()["id"]
    column = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/columns",
        headers=auth_headers(),
        json={
            "key": "expiry", "label": "Expiry", "data_type": "date",
            "mode": "extraction", "instruction": "Extract lease expiry.",
        },
    )
    assert column.status_code == 201, column.text
    row_ids = []
    for index in range(3):
        row = await test_client.post(
            f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/rows",
            headers=auth_headers(),
            json={
                "record_key": f"lease-{index}", "label": f"Lease {index}",
                "subject_type": "document",
            },
        )
        assert row.status_code == 201, row.text
        row_ids.append(row.json()["id"])
    async with factory() as session:
        session.add(DealTabularRunRow(
            id="queued-cancel-run", tenant_id="test-tenant-456",
            workspace_id="test-ws-001", deal_id=deal_id, review_id=review_id,
            idempotency_key="queued-cancel-run-key",
            target_column_ids=[column.json()["id"]], target_row_ids=[row_ids[0]],
            total_cells=1, created_by_user_id="test-user-123",
        ))
        await session.commit()
    cancelled = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/runs/queued-cancel-run/cancel",
        headers=auth_headers(),
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    async with factory() as session:
        cancellation_events = list((await session.scalars(
            select(DealTabularRunEventRow).where(
                DealTabularRunEventRow.run_id == "queued-cancel-run",
            )
        )).all())
        assert [event.event_type for event in cancellation_events] == ["run_cancelled"]
    source = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/rows/{row_ids[0]}/sources",
        headers=auth_headers(),
        json={
            "deal_document_id": document_ids[0], "source_role": "primary",
            "source_hash": "superseded-version",
        },
    )
    assert source.status_code == 201, source.text
    page = await test_client.get(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/grid?offset=1&limit=1",
        headers=auth_headers(),
    )
    assert page.status_code == 200
    assert page.json()["total_rows"] == 3
    assert [row["label"] for row in page.json()["rows"]] == ["Lease 1"]

    payload = {
        "idempotency_key": "stale-source-run",
        "column_ids": [column.json()["id"]], "row_ids": [row_ids[0]],
    }
    first = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/runs",
        headers=auth_headers(), json=payload,
    )
    duplicate = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/runs",
        headers=auth_headers(), json=payload,
    )
    assert duplicate.json()["id"] == first.json()["id"]
    failed = await _wait_for_run(test_client, deal_id, review_id, first.json()["id"])
    assert failed["status"] == "partial"
    assert failed["failed_cells"] == 1
    grid = (await test_client.get(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/grid",
        headers=auth_headers(),
    )).json()
    failed_cell = next(cell for cell in grid["cells"] if cell["row_id"] == row_ids[0])
    assert "Source version changed" in failed_cell["error"]

    removed = await test_client.delete(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/rows/{row_ids[0]}"
        f"/sources/{source.json()['id']}",
        headers=auth_headers(),
    )
    assert removed.status_code == 204
    grid = (await test_client.get(
        f"/v1/deals/{deal_id}/tabular-reviews/{review_id}/grid",
        headers=auth_headers(),
    )).json()
    stale_cell = next(cell for cell in grid["cells"] if cell["id"] == failed_cell["id"])
    assert stale_cell["is_stale"] is True

    viewer_headers = auth_headers(user_id="tabular-viewer", role="user")
    listed = await test_client.get(
        f"/v1/deals/{deal_id}/tabular-reviews", headers=viewer_headers,
    )
    assert listed.status_code == 200
    assert listed.json()["items"][0]["capabilities"]["can_edit"] is False
    denied = await test_client.post(
        f"/v1/deals/{deal_id}/tabular-reviews", headers=viewer_headers,
        json={
            "workspace_id": "test-ws-001", "title": "Not allowed",
            "row_subject_type": "document",
        },
    )
    assert denied.status_code == 403
    hidden = await test_client.get(
        f"/v1/deals/{deal_id}/tabular-reviews",
        headers=auth_headers(tenant_id="other-tenant"),
    )
    assert hidden.status_code == 404


@pytest.mark.asyncio
async def test_tabular_service_streams_sources_and_marks_dependents_stale(db_session) -> None:
    """The executor contract is tested without calling a live provider."""
    from cyrenza.cre.tabular import execute_run
    from cyrenza.models import (
        DealDocumentRow,
        DealRow,
        DealTabularCellRow,
        DealTabularCellSourceRow,
        DealTabularColumnRow,
        DealTabularReviewRow,
        DealTabularRowSourceRow,
        DealTabularRunEventRow,
        DealTabularRunRow,
        DealTabularSubjectRow,
        TenantRow,
        UserRow,
        VaultFileRow,
        WorkspaceRow,
    )

    tenant = TenantRow(id="t", name="T", slug="t")
    user = UserRow(id="u", tenant_id="t", email="u@example.com")
    workspace = WorkspaceRow(id="w", tenant_id="t", name="W", slug="w", owner_id="u")
    deal = DealRow(id="d", tenant_id="t", workspace_id="w", name="D", deal_type="acquisition")
    file = VaultFileRow(
        id="f", tenant_id="t", workspace_id="w", filename="lease.pdf",
        document_type="pdf", size_bytes=10, storage_path="ignored",
        status="ready", owner_id="u",
    )
    document = DealDocumentRow(
        id="doc", tenant_id="t", workspace_id="w", deal_id="d",
        vault_file_id="f", document_kind="lease",
    )
    review = DealTabularReviewRow(
        id="r", tenant_id="t", workspace_id="w", deal_id="d",
        title="Lease Options", row_subject_type="document_group",
        owner_user_id="u", created_by_user_id="u",
    )
    first = DealTabularColumnRow(
        id="c1", tenant_id="t", workspace_id="w", deal_id="d", review_id="r",
        key="expiry", label="Expiry", instruction="Extract expiry",
        data_type="date", mode="extraction", position=0, created_by_user_id="u",
    )
    dependent = DealTabularColumnRow(
        id="c2", tenant_id="t", workspace_id="w", deal_id="d", review_id="r",
        key="notice", label="Notice", instruction="Explain notice",
        data_type="text", mode="analysis", position=1,
        dependency_column_ids=["c1"], created_by_user_id="u",
    )
    conditional = DealTabularColumnRow(
        id="c3", tenant_id="t", workspace_id="w", deal_id="d", review_id="r",
        key="renewal_notice", label="Renewal notice",
        instruction="Extract the renewal notice when the expiry matches.",
        data_type="text", mode="conditional", position=2,
        dependency_column_ids=["c1"],
        conditions=[{"column_id": "c1", "operator": "equals", "value": "2032-03-31"}],
        created_by_user_id="u",
    )
    transitive = DealTabularColumnRow(
        id="c4", tenant_id="t", workspace_id="w", deal_id="d", review_id="r",
        key="notice_risk", label="Notice risk", instruction="Assess notice risk",
        data_type="text", mode="analysis", position=3,
        dependency_column_ids=["c2"], created_by_user_id="u",
    )
    subject = DealTabularSubjectRow(
        id="row", tenant_id="t", workspace_id="w", deal_id="d", review_id="r",
        record_key="anchor", label="Anchor", subject_type="document_group",
        created_by_user_id="u",
    )
    source = DealTabularRowSourceRow(
        tenant_id="t", workspace_id="w", deal_id="d", review_id="r",
        row_id="row", deal_document_id="doc",
    )
    run = DealTabularRunRow(
        id="run", tenant_id="t", workspace_id="w", deal_id="d", review_id="r",
        idempotency_key="run-12345678", target_column_ids=["c1"], target_row_ids=["row"],
        total_cells=1, created_by_user_id="u",
    )
    direct_dependent_cell = DealTabularCellRow(
        id="dependent-cell", tenant_id="t", workspace_id="w", deal_id="d",
        review_id="r", row_id="row", column_id="c2", value="12 months",
        execution_status="completed",
    )
    transitive_dependent_cell = DealTabularCellRow(
        id="transitive-cell", tenant_id="t", workspace_id="w", deal_id="d",
        review_id="r", row_id="row", column_id="c4", value="Low",
        execution_status="completed",
    )
    db_session.add_all([
        tenant, user, workspace, deal, file, document, review,
        first, dependent, conditional, transitive, subject, source, run,
        direct_dependent_cell, transitive_dependent_cell,
    ])
    await db_session.commit()

    async def executor(column, row, sources, dependency_values):
        assert sources[0]["deal_document_id"] == "doc"
        return {
            "value": "2032-03-31", "display_value": "31 March 2032",
            "confidence": 0.97, "basis": "Current-effective lease term",
            "sources": [{
                "deal_document_id": "doc", "page_number": 14,
                "quoted_text": "expires on 31 March 2032",
            }, {
                "deal_document_id": "doc", "page_number": 15,
                "quoted_text": "renewal option notice is 12 months",
            }],
        }

    async def fake_source_payloads(session, row_id, column):
        return [{
            "source_key": "deal_document:doc",
            "source_type": "deal_document",
            "source_id": "doc",
            "deal_document_id": "doc",
            "filename": "lease.pdf",
            "content": (
                "The term expires on 31 March 2032. "
                "The renewal option notice is 12 months."
            ),
            "source_hash": "lease-v1",
            "citation_marker": None,
        }]

    from unittest.mock import patch
    with patch("cyrenza.cre.tabular._source_payloads", fake_source_payloads):
        streamed_events = []

        async def collect_event(event_type, payload):
            streamed_events.append((event_type, payload))

        result = await execute_run(
            db_session, "run", executor=executor, event_callback=collect_event,
        )
    assert result.status == "completed"
    assert [event_type for event_type, _ in streamed_events] == [
        "run_started", "cell_completed", "run_completed",
    ]
    cell = await db_session.scalar(select(DealTabularCellRow).where(
        DealTabularCellRow.row_id == "row", DealTabularCellRow.column_id == "c1",
    ))
    assert cell.value == "2032-03-31"
    evidence = list((await db_session.scalars(select(DealTabularCellSourceRow).where(
        DealTabularCellSourceRow.cell_id == cell.id,
    ).order_by(DealTabularCellSourceRow.page_number))).all())
    assert [item.page_number for item in evidence] == [14, 15]
    assert evidence[0].quoted_text == "expires on 31 March 2032"
    await db_session.refresh(direct_dependent_cell)
    await db_session.refresh(transitive_dependent_cell)
    assert direct_dependent_cell.execution_status == "stale"
    assert transitive_dependent_cell.execution_status == "stale"
    events = list((await db_session.scalars(select(DealTabularRunEventRow).where(
        DealTabularRunEventRow.run_id == "run",
    ).order_by(DealTabularRunEventRow.sequence))).all())
    assert [event.event_type for event in events] == [
        "run_started", "cell_completed", "run_completed",
    ]

    conditional_run = DealTabularRunRow(
        id="conditional-run", tenant_id="t", workspace_id="w",
        deal_id="d", review_id="r", idempotency_key="conditional-run-12345678",
        target_column_ids=["c3"], target_row_ids=["row"],
        total_cells=1, created_by_user_id="u",
    )
    db_session.add(conditional_run)
    await db_session.commit()

    async def conditional_executor(column, row, sources, dependency_values):
        assert dependency_values == {"c1": "2032-03-31"}
        return {
            "value": "12 months", "display_value": "12 months",
            "confidence": 0.94, "basis": "Renewal option clause",
            "sources": [{
                "deal_document_id": "doc", "page_number": 15,
                "quoted_text": "renewal option notice is 12 months",
            }],
        }

    with patch("cyrenza.cre.tabular._source_payloads", fake_source_payloads):
        conditional_result = await execute_run(
            db_session, "conditional-run", executor=conditional_executor,
        )
    assert conditional_result.status == "completed"
    conditional_cell = await db_session.scalar(select(DealTabularCellRow).where(
        DealTabularCellRow.row_id == "row",
        DealTabularCellRow.column_id == "c3",
    ))
    assert conditional_cell.value == "12 months"

    conflict_column = DealTabularColumnRow(
        id="c5", tenant_id="t", workspace_id="w", deal_id="d", review_id="r",
        key="current_rent", label="Current rent", instruction="Establish current rent",
        data_type="money", mode="extraction", position=4,
        format_config={"reconciliation": {"materiality": "material"}},
        created_by_user_id="u",
    )
    conflict_run = DealTabularRunRow(
        id="conflict-run", tenant_id="t", workspace_id="w",
        deal_id="d", review_id="r", idempotency_key="conflict-run-12345678",
        target_column_ids=["c5"], target_row_ids=["row"],
        total_cells=1, created_by_user_id="u",
    )
    db_session.add_all([conflict_column, conflict_run])
    await db_session.commit()

    from cyrenza.cre.tabular import TabularConflictError

    async def conflicting_executor(column, row, sources, dependency_values):
        raise TabularConflictError(
            {
                "value": 100,
                "sources": [{
                    "source_key": "deal_document:doc",
                    "quoted_text": "Current rent is 100",
                }],
            },
            {
                "value": 120,
                "sources": [{
                    "source_key": "deal_document:doc",
                    "quoted_text": "Current rent is 120",
                }],
            },
        )

    with patch("cyrenza.cre.tabular._source_payloads", fake_source_payloads):
        conflict_result = await execute_run(
            db_session, "conflict-run", executor=conflicting_executor,
        )
    assert conflict_result.status == "partial"
    from cyrenza.models import DealDiligenceIssueRow, DealVarianceRow

    variance = await db_session.scalar(select(DealVarianceRow).where(
        DealVarianceRow.deal_id == "d",
        DealVarianceRow.category == "tabular_reconciliation",
    ))
    assert variance is not None
    assert variance.left_value["value"] == 100
    assert variance.right_value["value"] == 120
    assert variance.materiality == "material"
    issue = await db_session.scalar(select(DealDiligenceIssueRow).where(
        DealDiligenceIssueRow.source_variance_id == variance.id,
    ))
    assert issue is not None
