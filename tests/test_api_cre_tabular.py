"""Canonical Tabular HTTP boundary and Assistant-entry acceptance tests."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from cyrenza.tools.base import ToolContext
from cyrenza.tools.review_tools import TabularAssistantTool
from tests.conftest import auth_headers


async def _deal_with_documents(test_client) -> tuple[str, list[str]]:
    """Create a Deal with two authorized Vault documents for related tests."""

    from cyrenza.cre.document_structure import create_or_replace_structure
    from cyrenza.models import VaultFileRow

    prop = await test_client.post(
        "/v1/properties",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "name": "Atlantic Quarter",
            "asset_class": "retail",
        },
    )
    assert prop.status_code == 201, prop.text
    deal = await test_client.post(
        "/v1/deals",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "property_id": prop.json()["property"]["property_id"],
            "name": "Atlantic Quarter Acquisition",
            "deal_type": "acquisition",
            "currency": "ZAR",
        },
    )
    assert deal.status_code == 201, deal.text
    deal_id = deal.json()["deal"]["deal_id"]
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        files = []
        for file_id, filename in (
            ("tabular-base-lease", "Anchor Tenant Base Lease.pdf"),
            ("tabular-amendment", "Anchor Tenant Amendment 1.pdf"),
        ):
            file = VaultFileRow(
                id=file_id,
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                filename=filename,
                document_type="pdf",
                size_bytes=100,
                storage_path=f"test/{filename}",
                status="ready",
                security_status="clean",
                content_hash=f"{file_id}-v1",
                owner_id="test-user-123",
            )
            session.add(file)
            files.append(file)
        await session.flush()
        for file in files:
            source_text = f"Source document: {file.filename}."
            await create_or_replace_structure(
                session,
                file_row=file,
                extraction={
                    "text": source_text,
                    "pages": [{"page": 1, "text": source_text}],
                },
            )
        await session.commit()
    document_ids: list[str] = []
    for file_id, kind in (
        ("tabular-base-lease", "lease"),
        ("tabular-amendment", "lease_amendment"),
    ):
        response = await test_client.post(
            f"/v1/deals/{deal_id}/documents",
            headers=auth_headers(),
            json={"vault_file_id": file_id, "document_kind": kind},
        )
        assert response.status_code == 201, response.text
        document_ids.append(response.json()["document"]["document_id"])
    return deal_id, document_ids


async def _assistant_table(
    test_client,
    *,
    deal_id: str | None,
    title: str,
    row_subject_type: str,
) -> str:
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        result = await TabularAssistantTool().safe_execute(
            {
                "action": "create",
                "title": title,
                "purpose": f"Establish {title.lower()} from the supplied context.",
                "row_subject_type": row_subject_type,
                **(
                    {"source_strategy": "all_deal_documents"}
                    if deal_id and row_subject_type == "document"
                    else {}
                ),
                "columns": [
                    {
                        "key": "subject_name",
                        "label": "Subject",
                        "mode": "manual",
                        "data_type": "text",
                    }
                ],
            },
            ToolContext(
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                user_id="test-user-123",
                db=session,
                redis=AsyncMock(),
                tenant_role="admin",
                deal_id=deal_id,
                conversation_id="canonical-tabular-conversation",
                message_id="canonical-tabular-instruction",
            ),
        )
        assert result.is_error is False, result.error_message
        return str(result.data["tabular_id"])


@pytest.mark.asyncio
async def test_assistant_created_deal_table_has_one_public_identity(test_client) -> None:
    deal_id, document_ids = await _deal_with_documents(test_client)
    tabular_id = await _assistant_table(
        test_client,
        deal_id=deal_id,
        title="Document comparison",
        row_subject_type="document",
    )

    detail = await test_client.get(f"/v1/tabular/{tabular_id}", headers=auth_headers())
    assert detail.status_code == 200, detail.text
    assert detail.json()["id"] == tabular_id
    assert detail.json()["deal_id"] == deal_id
    assert "professional_work_id" not in detail.json()
    assert "table_kind" not in detail.json()
    assert "source_strategy" not in detail.json()

    grid = await test_client.get(
        f"/v1/tabular/{tabular_id}/grid",
        headers=auth_headers(),
    )
    assert grid.status_code == 200, grid.text
    assert grid.json()["tabular"]["id"] == tabular_id
    assert {row["subject_id"] for row in grid.json()["rows"]} == set(document_ids)
    assert {source["vault_file_id"] for source in grid.json()["row_sources"]} == {
        "tabular-base-lease",
        "tabular-amendment",
    }

    listed = await test_client.get(
        "/v1/tabular",
        headers=auth_headers(),
        params={"workspace_id": "test-ws-001", "deal_id": deal_id},
    )
    assert listed.status_code == 200, listed.text
    assert [item["id"] for item in listed.json()["items"]] == [tabular_id]
    assert (
        await test_client.get(
            f"/v1/deals/{deal_id}/tabular-reviews/{tabular_id}",
            headers=auth_headers(),
        )
    ).status_code == 404


@pytest.mark.asyncio
async def test_canonical_grid_mutation_query_and_view_persistence(test_client) -> None:
    tabular_id = await _assistant_table(
        test_client,
        deal_id=None,
        title="Lender comparison",
        row_subject_type="lender",
    )
    path = f"/v1/tabular/{tabular_id}"

    column = await test_client.post(
        path + "/columns",
        headers=auth_headers(),
        json={
            "key": "loan_amount",
            "label": "Loan amount",
            "data_type": "currency",
            "mode": "manual",
        },
    )
    assert column.status_code == 201, column.text
    column_id = column.json()["id"]

    row_ids: list[str] = []
    for key, label in (("atlas", "Atlas Bank"), ("meridian", "Meridian Capital")):
        response = await test_client.post(
            path + "/rows",
            headers=auth_headers(),
            json={"record_key": key, "label": label, "subject_type": "lender"},
        )
        assert response.status_code == 201, response.text
        row_ids.append(response.json()["id"])

    grid = await test_client.get(path + "/grid", headers=auth_headers())
    assert grid.status_code == 200, grid.text
    cells = {
        cell["row_id"]: cell
        for cell in grid.json()["cells"]
        if cell["column_id"] == column_id
    }
    for row_id, value in zip(row_ids, (35_000_000, 42_000_000), strict=True):
        corrected = await test_client.patch(
            path + f"/cells/{cells[row_id]['id']}",
            headers=auth_headers(),
            json={
                "value": value,
                "reason": "Record the supplied lender proposal amount.",
                "expected_revision": 0,
            },
        )
        assert corrected.status_code == 200, corrected.text

    queried = await test_client.post(
        path + "/grid/query",
        headers=auth_headers(),
        json={
            "filters": [
                {
                    "column_id": column_id,
                    "operator": "greater_than",
                    "value": 36_000_000,
                }
            ],
            "sorts": [{"column_id": column_id, "direction": "descending"}],
            "group_by_column_ids": [column_id],
        },
    )
    assert queried.status_code == 200, queried.text
    assert queried.json()["total_rows"] == 1
    assert queried.json()["rows"][0]["label"] == "Meridian Capital"

    current = await test_client.get(path, headers=auth_headers())
    saved = await test_client.patch(
        path,
        headers=auth_headers(),
        json={
            "expected_version": current.json()["version"],
            "view_config": {
                "frozen_column_ids": [column_id],
                "column_widths": {column_id: 180},
                "sorts": [{"column_id": column_id, "direction": "descending"}],
                "filters": [],
                "group_by_column_ids": [],
                "hidden_column_ids": [],
            },
        },
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["view_config"]["column_widths"] == {column_id: 180}
