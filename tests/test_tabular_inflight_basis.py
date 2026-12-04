"""Old provider output cannot overwrite evidence or a newer professional edit.

The provider/source parser is controlled; cell/run persistence and invalidation
are real. Separate database sessions commit changes during the provider await.
No new instruction, delivery, or Office host is involved.
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from cyrenza.cre.deal_documents import invalidate_replaced_vault_evidence
from cyrenza.cre.tabular import execute_run, mark_dependents_stale
from cyrenza.models import (
    TabularCellRevisionRow,
    TabularCellRow,
    TabularColumnRow,
    TabularRunEventRow,
    TabularRunRow,
    TabularSubjectRow,
    TabularTableRow,
    TenantRow,
    UserRow,
    VaultFileRow,
    WorkspaceRow,
)
from tests.production_ownership import own_production
from tests.test_native_context_postgres import native_database  # noqa: F401


async def _seed(factory):
    common = {"tenant_id": "test-tenant-456", "workspace_id": "test-ws-001"}
    user_id = "test-user-123"
    async with factory() as session:
        table = TabularTableRow(id="inflight-table", **common, title="Expense comparison",
            row_subject_type="expense", owner_user_id=user_id, created_by_user_id=user_id,
            context_sources=[{"source_type": "vault", "source_id": "inflight-source"}])
        own_production(session, table)
        source = VaultFileRow(id="inflight-source", **common, owner_id=user_id, filename="actual.txt",
            document_type="txt", storage_path="controlled-provider-source", size_bytes=20,
            content_hash="a" * 64, status="ready", security_status="clean", indexing_status="indexed")
        session.add_all([table, source])
        await session.flush()
        scope = {**common, "tabular_id": table.id}
        session.add_all([
            TabularSubjectRow(id="inflight-row", **scope, record_key="repairs", label="Repairs",
                subject_type="expense", created_by_user_id=user_id),
            TabularColumnRow(id="inflight-input", **scope, key="budget", label="Budget", mode="manual",
                data_type="money", created_by_user_id=user_id, position=0),
            TabularColumnRow(id="inflight-answer", **scope, key="actual", label="Actual", mode="extraction",
                instruction="Establish actual expense", data_type="money", created_by_user_id=user_id,
                dependency_column_ids=["inflight-input"], position=1),
        ])
        await session.flush()
        session.add_all([
            TabularCellRow(id="inflight-budget", **scope, row_id="inflight-row", column_id="inflight-input",
                value=100000, execution_status="completed"),
            TabularCellRow(id="inflight-cell", **scope, row_id="inflight-row", column_id="inflight-answer",
                value=120000, basis="Preserved previous result", execution_status="completed"),
            TabularRunRow(id="inflight-run", **scope, idempotency_key="inflight-run", created_by_user_id=user_id,
                target_column_ids=["inflight-answer"], target_row_ids=["inflight-row"]),
        ])
        await session.commit()


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["none", "source", "dependency", "correction", "definition"])
async def test_changed_basis_during_provider_does_not_resurrect_old_work(test_client, monkeypatch, change):
    factory = test_client._transport.app.state.session_factory_test
    await _exercise_inflight_change(factory, monkeypatch, change)


@pytest.mark.real_db
@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["none", "source", "dependency", "correction", "definition"])
async def test_non_bypass_worker_rechecks_committed_basis(native_database, monkeypatch, change):  # noqa: F811
    from cyrenza.db import _current_tenant_id

    async with native_database.administrator() as administrator:
        administrator.add(TenantRow(id="test-tenant-456", name="In-flight proof", slug="inflight-proof"))
        await administrator.flush()
        administrator.add(UserRow(id="test-user-123", tenant_id="test-tenant-456",
            email="inflight@example.test", role="user", status="active"))
        await administrator.flush()
        administrator.add(WorkspaceRow(id="test-ws-001", tenant_id="test-tenant-456",
            owner_id="test-user-123", name="Private", slug="private", is_personal=True))
        await administrator.commit()
    token = _current_tenant_id.set("test-tenant-456")
    try:
        await _exercise_inflight_change(native_database.factory, monkeypatch, change)
    finally:
        _current_tenant_id.reset(token)


async def _exercise_inflight_change(factory, monkeypatch, change):
    await _seed(factory)
    quote = "Annual actual expense: 125000."
    sources = [{"source_key": "vault:inflight-source", "source_type": "vault", "source_id": "inflight-source",
                "content": quote, "source_hash": "a" * 64,
                "source_locator": {"vault_file_id": "inflight-source", "vault_file_version": 1}}]
    monkeypatch.setattr("cyrenza.cre.tabular._source_payloads", AsyncMock(return_value=sources))
    calls = []

    async def provider(*_args):
        calls.append("executed once")
        if change != "none":
            async with factory() as writer:
                if change == "source":
                    old = await writer.get(VaultFileRow, "inflight-source")
                    old.is_latest = False
                    await invalidate_replaced_vault_evidence(writer, previous_file_id=old.id,
                        replacement_file_id="current-source", replacement_hash="b" * 64)
                elif change == "dependency":
                    cell = await writer.get(TabularCellRow, "inflight-budget")
                    cell.value, cell.revision_number = 90000, cell.revision_number + 1
                    await mark_dependents_stale(writer, tabular_id="inflight-table",
                        source_column_id="inflight-input", row_id="inflight-row")
                elif change == "correction":
                    cell = await writer.get(TabularCellRow, "inflight-cell")
                    cell.value, cell.revision_number = 115000, cell.revision_number + 1
                    cell.execution_status, cell.is_stale = "completed", False
                    cell.basis = "Professional correction: actual expense is 115000"
                    table = await writer.get(TabularTableRow, "inflight-table")
                    table.version, table.status = table.version + 1, "ready"
                else:
                    column = await writer.get(TabularColumnRow, "inflight-answer")
                    column.instruction = "Use only the revised reporting period"
                await writer.commit()
        return {"value": 125000, "sources": [{"source_key": sources[0]["source_key"], "quoted_text": quote}]}

    async with factory() as worker:
        run = await execute_run(worker, "inflight-run", executor=provider)
        assert calls == ["executed once"]
        cell = await worker.get(TabularCellRow, "inflight-cell", populate_existing=True)
        revisions = list((await worker.scalars(select(TabularCellRevisionRow).where(
            TabularCellRevisionRow.cell_id == cell.id))).all())
        if change == "none":
            assert run.status == "completed" and run.failed_cells == 0
            assert cell.value == 125000 and cell.execution_status == "completed" and not cell.is_stale
            assert len(revisions) == 1 and revisions[0].previous_value == 120000
        else:
            assert run.status == "partial" and run.failed_cells == 1 and run.completed_cells == 0
            assert not revisions  # The rejected provider answer has no accepted cell revision.
            failure = await worker.scalar(select(TabularRunEventRow).where(
                TabularRunEventRow.run_id == run.id, TabularRunEventRow.event_type == "cell_failed"))
            assert failure.payload["basis_changed"] is True
            if change == "correction":
                assert cell.value == 115000 and cell.revision_number == 1
                assert cell.execution_status == "completed" and not cell.is_stale
                assert cell.basis == "Professional correction: actual expense is 115000"
                assert cell.error is None
                table = await worker.get(TabularTableRow, "inflight-table", populate_existing=True)
                assert table.status == "ready"
            else:
                assert cell.value == 120000 and cell.basis == "Preserved previous result"
                assert cell.is_stale and cell.execution_status in {"failed", "stale"}
