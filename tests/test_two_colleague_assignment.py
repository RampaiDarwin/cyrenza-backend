"""Characterize collaboration before committing to a Shared Spaces product.

Controlled source facts, not model-quality evidence. These isolated fixtures
do not change development workspaces or implement a sharing/UI product. Exact
review-basis tests protect the existing internal acceptance boundary.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import func, select

from cyrenza.cre.document_structure import create_or_replace_structure
from cyrenza.cre.tabular import execute_run
from cyrenza.models import (
    ConversationRow,
    DealRow,
    MessageRow,
    ProfessionalWorkRow,
    TabularTableRow,
    UserRow,
    VaultFileRow,
    WorkspaceMemberRow,
    WorkspaceRow,
)
from cyrenza.tools.base import ToolContext
from cyrenza.tools.review_tools import TabularAssistantTool, TabularOperationsTool
from tests.conftest import auth_headers

TENANT = "test-tenant-456"
PREPARER = "test-user-123"
REVIEWER = "colleague-reviewer"
TEAM = "colleague-team"
PRIVATE = "test-ws-001"
TERMS = {
    "lender-alpha": (10_000_000, 1),
    "lender-beta": (10_250_000, 0.75),
    "lender-gamma": (9_800_000, 0.5),
}


async def request(client, method, path, *, user=PREPARER, expected=200, **kwargs):
    response = await client.request(method, "/v1" + path, headers=auth_headers(user_id=user), **kwargs)
    assert response.status_code == expected, (path, response.status_code, response.text)
    return response.json() if response.content else None


async def historical_membership(factory, *, role):
    """Test-only historical grants; the product no longer exposes these mutations."""
    async with factory() as db:
        member = await db.scalar(select(WorkspaceMemberRow).where(
            WorkspaceMemberRow.workspace_id == TEAM, WorkspaceMemberRow.user_id == REVIEWER,
        ))
        if role is None:
            if member is not None:
                await db.delete(member)
        elif member is None:
            db.add(WorkspaceMemberRow(tenant_id=TENANT, workspace_id=TEAM, user_id=REVIEWER, role=role))
        else:
            member.role = role
        await db.commit()


async def fixture(client=None, *, shared=True, factory=None):
    if factory is None:
        factory = client._transport.app.state.session_factory_test
    workspace = TEAM if shared else PRIVATE
    async with factory() as db:
        db.add(
            UserRow(
                id=REVIEWER,
                tenant_id=TENANT,
                username="Reviewer",
                email="reviewer@example.test",
                role="user",
                status="active",
                email_verified=True,
            )
        )
        db.add(
            WorkspaceRow(
                id="reviewer-personal",
                tenant_id=TENANT,
                name="Reviewer",
                slug="reviewer",
                owner_id=REVIEWER,
                is_personal=True,
            )
        )
        if shared:
            db.add(
                WorkspaceRow(
                    id=TEAM,
                    tenant_id=TENANT,
                    name="Existing team boundary",
                    slug=TEAM,
                    owner_id=PREPARER,
                    is_personal=False,
                )
            )
            await db.flush()
            db.add_all(
                [
                    WorkspaceMemberRow(tenant_id=TENANT, workspace_id=TEAM, user_id=PREPARER, role="owner"),
                    WorkspaceMemberRow(tenant_id=TENANT, workspace_id=TEAM, user_id=REVIEWER, role="editor"),
                ]
            )
        for identifier, (amount, fee) in TERMS.items():
            content = f"Loan amount: {amount}\nOrigination fee: {fee}%\n"
            file = VaultFileRow(
                id=identifier,
                tenant_id=TENANT,
                workspace_id=workspace,
                owner_id=PREPARER,
                filename=identifier + ".txt",
                document_type="txt",
                storage_path="controlled",
                size_bytes=len(content),
                status="ready",
                security_status="clean",
                content_hash=identifier + "-v1",
            )
            db.add(file)
            await db.flush()
            await create_or_replace_structure(
                db, file_row=file, extraction={"text": content, "pages": [{"page": 1, "text": content}]}
            )
        # Demonstrate what a workspace-level reviewer can see beyond the task.
        db.add(
            VaultFileRow(
                id="unrelated-matter",
                tenant_id=TENANT,
                workspace_id=workspace,
                owner_id=PREPARER,
                filename="Unrelated client financing.txt",
                document_type="txt",
                storage_path="controlled",
                size_bytes=10,
                status="ready",
                security_status="clean",
            )
        )
        for person in (PREPARER, REVIEWER):
            db.add(
                ConversationRow(
                    id="private-chat-" + person,
                    tenant_id=TENANT,
                    workspace_id=workspace,
                    user_id=person,
                    title="Private drafting conversation",
                )
            )
            db.add(
                MessageRow(
                    tenant_id=TENANT,
                    conversation_id="private-chat-" + person,
                    role="user",
                    content="Private draft discussion",
                    sequence=1,
                )
            )
        await db.commit()
        ctx = ToolContext(
            tenant_id=TENANT,
            workspace_id=workspace,
            user_id=PREPARER,
            tenant_role="user",
            db=db,
            redis=AsyncMock(),
            vault_file_ids=tuple(TERMS),
            conversation_id="private-chat-" + PREPARER,
            message_id="create-comparison",
            enforce_authorization=True,
        )
        # Construct the exact task fixture through the existing Assistant
        # implementation. Do not pretend this is an autonomous planner eval.
        created = await TabularOperationsTool().safe_execute(
            {
                "action": "create",
                "title": "Three lender proposal comparison",
                "purpose": "Compare proposed proceeds and upfront fees",
                "row_subject_type": "document",
                "columns": [
                    {
                        "key": "loan_amount",
                        "label": "Loan amount",
                        "mode": "extraction",
                        "data_type": "money",
                        "instruction": "Read the offered loan amount",
                        "is_required": True,
                    },
                    {
                        "key": "fee",
                        "label": "Origination fee",
                        "mode": "extraction",
                        "data_type": "percent",
                        "instruction": "Read the origination fee",
                        "is_required": True,
                    },
                    {
                        "key": "upfront_fee",
                        "label": "Upfront fee",
                        "mode": "deterministic_calculation",
                        "data_type": "money",
                        "dependency_column_keys": ["loan_amount", "fee"],
                        "calculation": {
                            "operation": "multiply",
                            "operands": [{"column_key": "loan_amount"}, {"column_key": "fee"}],
                        },
                        "is_required": True,
                    },
                ],
            },
            ctx,
        )
        assert not created.is_error, created.error_message
        table_id = created.data["tabular_id"]
        with patch("cyrenza.tools.tabular.schedule_tabular_run", lambda *args: None):
            run = await TabularOperationsTool().safe_execute(
                {"action": "run", "tabular_id": table_id, "idempotency_key": "colleague-fixture"}, ctx
            )
        assert not run.is_error, run.error_message

        async def executor(column, row, sources, dependencies):
            prefix = "Loan amount: " if column.key == "loan_amount" else "Origination fee: "
            source = next(source for source in sources if prefix in source.get("content", ""))
            quote = next(line for line in source["content"].splitlines() if line.startswith(prefix))
            value = float(quote.removeprefix(prefix).removesuffix("%"))
            if column.key == "fee":
                value /= 100
            return {
                "value": value,
                "display_value": str(value),
                "sources": [{"source_key": source["source_key"], "quoted_text": quote}],
            }

        completed = await execute_run(db, run.data["run_id"], executor=executor)
        assert completed.failed_cells == 0
        await db.commit()
    return table_id, factory


@pytest.mark.asyncio
async def test_historical_shared_result_keeps_correction_and_revocation_safety(test_client):
    table_id, factory = await fixture(test_client)
    path = "/tabular/" + table_id
    first = await request(test_client, "GET", path + "/grid")
    second = await request(test_client, "GET", path + "/grid", user=REVIEWER)
    assert [cell["id"] for cell in first["cells"]] == [cell["id"] for cell in second["cells"]]
    assert first["subject_evidence"] == second["subject_evidence"]
    calc = next(column["id"] for column in first["columns"] if column["key"] == "upfront_fee")
    assert sorted(float(cell["value"]) for cell in first["cells"] if cell["column_id"] == calc) == [
        49_000,
        76_875,
        100_000,
    ]
    async with factory() as db:
        result = await TabularAssistantTool().safe_execute(
            {"instruction": "Explain the existing lender comparison", "tabular_id": table_id},
            ToolContext(
                tenant_id=TENANT,
                workspace_id=TEAM,
                user_id=REVIEWER,
                tenant_role="user",
                db=db,
                redis=AsyncMock(),
                conversation_id="private-chat-" + REVIEWER,
                enforce_authorization=True,
            ),
        )
        assert not result.is_error, result.error_message
        assert result.data["tabular_id"] == table_id
    # Review and correction below use existing INTERNAL HTTP routes. These
    # are not yet exposed as the simple Assistant handoff requested by users.
    comment = await request(
        test_client,
        "POST",
        path + "/comments",
        user=REVIEWER,
        expected=201,
        json={"body": "Clarify that the fees exclude legal and valuation costs."},
    )
    seen = await request(test_client, "GET", path + "/comments")
    assert comment["id"] in str(seen)
    returned_basis = await request(test_client, "GET", path + "/position", user=REVIEWER)
    await request(
        test_client,
        "POST",
        path + "/acceptance",
        user=REVIEWER,
        json={"decision": "returned", "note": "Please explain the fee basis before accepting the comparison.",
              "expected_basis": returned_basis["basis_fingerprint"]},
    )
    cell = next(cell for cell in first["cells"] if cell["column_id"] == calc)
    correction = await request(
        test_client,
        "PATCH",
        path + "/cells/" + cell["id"],
        json={
            "expected_revision": cell["revision_number"],
            "display_value": "USD " + str(cell["value"]) + " — origination only",
            "reason": "Clarify display: excludes legal and valuation costs.",
        },
    )
    assert correction["id"] == cell["id"] and correction["value"] == cell["value"]
    await request(
        test_client,
        "PATCH",
        path + "/cells/" + cell["id"],
        user=REVIEWER,
        expected=409,
        json={
            "expected_revision": cell["revision_number"],
            "display_value": "Stale reviewer overwrite",
            "reason": "Using an old open view.",
        },
    )
    revisions = await request(test_client, "GET", path + "/cells/" + cell["id"] + "/revisions", user=REVIEWER)
    assert revisions[-1]["changed_by_user_id"] == PREPARER
    await request(test_client, "POST", path + "/comments/" + comment["id"] + "/resolve", user=REVIEWER)
    accepted_basis = await request(test_client, "GET", path + "/position", user=REVIEWER)
    accepted = await request(
        test_client,
        "POST",
        path + "/acceptance",
        user=REVIEWER,
        json={
            "decision": "accepted",
            "expected_basis": accepted_basis["basis_fingerprint"],
            "note": "Reviewed the compared terms and clarified fee basis. No lender selection authorized.",
        },
    )
    assert accepted["accepted_by_user_id"] == REVIEWER
    assert (await request(test_client, "GET", path))["accepted_by_user_id"] == REVIEWER
    await historical_membership(factory, role=None)
    await request(test_client, "GET", path + "/grid", user=REVIEWER, expected=403)
    assert (await request(test_client, "GET", path))["accepted_by_user_id"] == REVIEWER
    await historical_membership(factory, role="editor")
    assert (await request(test_client, "GET", path, user=REVIEWER))["accepted_by_user_id"] == REVIEWER
    await request(test_client, "GET", "/conversations/private-chat-" + PREPARER, user=REVIEWER, expected=404)
    await request(test_client, "GET", "/conversations/private-chat-" + REVIEWER, expected=404)
    async with factory() as db:
        assert (
            await db.scalar(
                select(func.count()).select_from(TabularTableRow).where(TabularTableRow.workspace_id == TEAM)
            )
            == 1
        )
        assert (
            await db.scalar(select(func.count()).select_from(VaultFileRow).where(VaultFileRow.workspace_id == TEAM))
            == 4
        )
        assert await db.scalar(select(func.count()).select_from(DealRow).where(DealRow.workspace_id == TEAM)) == 0
        assert (
            await db.scalar(
                select(func.count()).select_from(ProfessionalWorkRow).where(ProfessionalWorkRow.workspace_id == TEAM)
            )
            == 1
        )


@pytest.mark.asyncio
async def test_personal_result_has_no_existing_targeted_colleague_grant(test_client):
    table_id, factory = await fixture(test_client, shared=False)
    async with factory() as db:
        table = await db.get(TabularTableRow, table_id)
        work = await db.get(ProfessionalWorkRow, table.professional_work_id)
        work.reviewer_user_id = REVIEWER
        await db.commit()
    # Naming a reviewer is not a permission grant. Never use assignment
    # metadata as an excuse to open someone's whole personal workspace.
    await request(test_client, "GET", "/tabular/" + table_id + "/grid", user=REVIEWER, expected=403)
    # Being in the same firm alone grants neither the private table nor file.
    await request(test_client, "GET", "/vault/files/lender-alpha", user=REVIEWER, expected=404)


@pytest.mark.asyncio
async def test_current_review_access_is_workspace_wide_not_assignment_scoped(test_client):
    table_id, factory = await fixture(test_client)
    await historical_membership(factory, role="viewer")
    grid = await request(test_client, "GET", "/tabular/" + table_id + "/grid", user=REVIEWER)
    await request(
        test_client,
        "POST",
        "/tabular/" + table_id + "/comments",
        user=REVIEWER,
        expected=403,
        json={"body": "Please check the fee."},
    )
    await request(
        test_client,
        "POST",
        "/tabular/" + table_id + "/acceptance",
        user=REVIEWER,
        expected=403,
        json={"decision": "accepted", "note": "Reviewed this comparison.", "expected_basis": "0" * 64},
    )
    await request(
        test_client,
        "POST",
        "/chat/completions",
        user=REVIEWER,
        expected=403,
        json={
            "workspace_id": TEAM,
            "message": "Explain the fee basis in this comparison.",
            "tabular_context": {"tabular_id": table_id},
            "stream": False,
        },
    )
    await historical_membership(factory, role="editor")
    # Characterization, not desired policy: the same grant exposes unrelated
    # workspace material. It is not a review-only grant to this result.
    unrelated = await request(test_client, "GET", "/vault/files/unrelated-matter", user=REVIEWER)
    assert unrelated["filename"] == "Unrelated client financing.txt"
    assert grid["tabular"]["id"] == table_id


@pytest.mark.asyncio
async def test_reviewer_cannot_accept_a_result_changed_since_their_review(test_client):
    table_id, _ = await fixture(test_client)
    old = await request(test_client, "GET", "/tabular/" + table_id + "/grid", user=REVIEWER)
    basis = await request(test_client, "GET", f"/tabular/{table_id}/position", user=REVIEWER)
    leaf_column = next(column["id"] for column in old["columns"] if column["key"] == "upfront_fee")
    cell = next(cell for cell in old["cells"] if cell["column_id"] == leaf_column)
    await request(
        test_client,
        "PATCH",
        f"/tabular/{table_id}/cells/{cell['id']}",
        json={
            "expected_revision": cell["revision_number"],
            "display_value": "Changed after the reviewer opened the result",
            "reason": "Another professional revised the presentation.",
        },
    )
    await request(
        test_client,
        "POST",
        f"/tabular/{table_id}/acceptance",
        user=REVIEWER,
        expected=409,
        json={"decision": "accepted", "note": "Accepting the version previously inspected.",
              "expected_basis": basis["basis_fingerprint"]},
    )


@pytest.mark.asyncio
async def test_acceptance_requires_a_basis_and_preserves_it_after_correction(test_client):
    table_id, factory = await fixture(test_client)
    path = f"/tabular/{table_id}"
    await request(test_client, "POST", path + "/acceptance", expected=422,
                  json={"decision": "accepted", "note": "No inspected basis provided."})
    position = await request(test_client, "GET", path + "/position", user=REVIEWER)
    await request(test_client, "POST", path + "/acceptance", user=REVIEWER,
                  json={"decision": "accepted", "note": "Reviewed the exact fee comparison.",
                        "expected_basis": position["basis_fingerprint"]})
    async with factory() as db:
        table = await db.get(TabularTableRow, table_id)
        original_snapshot = dict(table.acceptance_snapshot)
        assert original_snapshot["basis_fingerprint"] == position["basis_fingerprint"]
        assert len(original_snapshot["basis"]["rows"]) == 3
    grid = await request(test_client, "GET", path + "/grid")
    column = next(c["id"] for c in grid["columns"] if c["key"] == "upfront_fee")
    cell = next(c for c in grid["cells"] if c["column_id"] == column)
    await request(test_client, "PATCH", path + "/cells/" + cell["id"],
                  json={"expected_revision": cell["revision_number"],
                        "display_value": "Corrected presentation", "reason": "Clarify included fees."})
    output = await request(test_client, "GET", path + "/output-context")
    assert output["production_ready"] is False
    assert output["acceptance"]["is_current"] is False
    async with factory() as db:
        from cyrenza.models import TabularActivityRow
        history = await db.scalar(select(TabularActivityRow).where(
            TabularActivityRow.tabular_id == table_id,
            TabularActivityRow.activity_type == "schedule_accepted"))
        assert history.metadata_["basis"] == original_snapshot["basis"]


@pytest.mark.asyncio
async def test_review_routes_are_internal_not_a_finished_assistant_handoff(test_client):
    paths = test_client._transport.app.openapi()["paths"]
    for suffix in ("acceptance", "comments", "cells/{cell_id}/revisions"):
        assert "/v1/tabular/{tabular_id}/" + suffix not in paths
    properties = TabularAssistantTool().parameters["properties"]
    assert "reviewer_user_id" not in properties
    assert "decision" not in properties
