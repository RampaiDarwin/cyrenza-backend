"""Public Assistant subject mapping retains one row across new evidence.

These are isolated controlled tool-contract tests, not extraction/model or
professional acceptance. The real evidence admission and source-binding
services run; background calculation dispatch is recorded, not executed.
"""

from __future__ import annotations

import hashlib
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from sqlalchemy import select

from cyrenza.config import get_settings
from cyrenza.cre.tabular_structure import bound_work_evidence_ids
from cyrenza.models import (
    ProfessionalWorkEvidenceRow,
    ProfessionalWorkRow,
    TabularRunRow,
    TabularSubjectRow,
    TabularTableRow,
    VaultFileRow,
)
from cyrenza.tools.base import ToolContext
from cyrenza.tools.review_tools import TabularAssistantTool
from cyrenza.vault.storage import store_artifact

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def named_comparison(test_client, tmp_path, monkeypatch):
    # Reuse the same test_client/actor and real public tool path as
    # test_assistant_tabular_instruction, without modifying its frozen tests.
    monkeypatch.setattr(get_settings(), "storage_backend", "local")
    monkeypatch.setattr(get_settings(), "local_storage_path", str(tmp_path))
    scheduled = []
    monkeypatch.setattr("cyrenza.tools.tabular.schedule_tabular_run", lambda *args: scheduled.append(args))
    factory = test_client._transport.app.state.session_factory_test
    common = {"tenant_id": "test-tenant-456", "workspace_id": "test-ws-001", "owner_id": "test-user-123"}

    def context(db, message_id):
        return ToolContext(tenant_id=common["tenant_id"], workspace_id=common["workspace_id"],
            user_id=common["owner_id"], tenant_role="user", db=db,
            redis=AsyncMock(), message_id=message_id)

    async def source(db, identifier, label, *, parent=None, version=1, latest=True):
        content = f"Lender: {label}\nPrincipal: USD 1,000,000\nControlled source: {identifier}".encode()
        path, _ = await store_artifact(identifier, identifier + ".txt", content, common["tenant_id"])
        db.add(VaultFileRow(id=identifier, **common, filename=identifier + ".txt", document_type="txt",
            storage_path=path, storage_backend="local", size_bytes=len(content),
            content_hash=hashlib.sha256(content).hexdigest(), status="ready", security_status="clean",
            version=version, parent_file_id=parent, is_latest=latest))
        await db.flush()

    async with factory() as db:
        await source(db, "subject-alpha", "Alpha Bank")
        await source(db, "subject-beta", "Beta Bank")
        await db.commit()
        created = await TabularAssistantTool().safe_execute({"instruction": "Compare these lender proposals.",
            "subjects": [{"label": label, "source_file_ids": [identifier]}
                for label, identifier in (("Alpha Bank", "subject-alpha"), ("Beta Bank", "subject-beta"))],
            "questions": [{"label": "Principal", "instruction": "Establish the supplied principal.",
                "answer_type": "money", "currency": "USD"}]}, context(db, "initial-named-subjects"))
        assert not created.is_error, created.error_message
        table_id = created.data["tabular_id"]
        rows = (await db.scalars(select(TabularSubjectRow).where(TabularSubjectRow.tabular_id == table_id))).all()
        original_ids = {row.label: row.id for row in rows}
        for run in (await db.scalars(select(TabularRunRow))).all():
            run.status = "completed"
        await db.commit()
    yield SimpleNamespace(factory=factory, common=common, context=context, source=source,
        table_id=table_id, original_ids=original_ids, scheduled=scheduled)


async def test_existing_named_subject_uses_independent_source_lineage_without_another_row(named_comparison):
    case = named_comparison
    async with case.factory() as db:
        # The new source has its own persisted version ancestry; it is not a
        # replacement version of either proposal already supporting the table.
        await case.source(db, "independent-snapshot-v1", "Beta Bank", latest=False)
        await case.source(db, "independent-snapshot-v2", "Beta Bank",
            parent="independent-snapshot-v1", version=2)
        await db.commit()
        request = {"instruction": "Use this additional current evidence for the existing Beta Bank subject.",
            "tabular_id": case.table_id,
            "subjects": [{"label": "Beta Bank", "source_file_ids": ["independent-snapshot-v2"]}]}
        changed = await TabularAssistantTool().safe_execute(request, case.context(db, "mapped-existing-subject"))
        assert not changed.is_error, changed.error_message
        assert {row["label"]: row["row_id"] for row in changed.data["rows"]} == case.original_ids
        assert len(case.scheduled) == 2
        for run in (await db.scalars(select(TabularRunRow))).all():
            run.status = "completed"
        await db.commit()

    async with case.factory() as db:
        table = await db.get(TabularTableRow, case.table_id)
        evidence = dict((await db.execute(select(ProfessionalWorkEvidenceRow.id,
            ProfessionalWorkEvidenceRow.vault_file_id).where(
                ProfessionalWorkEvidenceRow.professional_work_id == table.professional_work_id))).all())
        rows = (await db.scalars(select(TabularSubjectRow).where(TabularSubjectRow.tabular_id == table.id))).all()
        assert {row.label: row.id for row in rows} == case.original_ids
        by_subject = {row.label: {evidence[identifier] for identifier in bound_work_evidence_ids(row=row, review=table)}
            for row in rows}
        assert by_subject == {"Alpha Bank": {"subject-alpha"},
            "Beta Bank": {"subject-beta", "independent-snapshot-v2"}}
        assert set(evidence.values()) == {"subject-alpha", "subject-beta", "independent-snapshot-v2"}
        links = list(table.context_sources)
        repeated = await TabularAssistantTool().safe_execute(request, case.context(db, "mapped-existing-subject-repeat"))
        assert not repeated.is_error, repeated.error_message
        assert len(case.scheduled) == 2
        assert table.context_sources == links
        assert {row["label"]: row["row_id"] for row in repeated.data["rows"]} == case.original_ids


async def test_named_locked_subject_replacement_rejects_without_admission_or_binding(named_comparison):
    case = named_comparison
    async with case.factory() as db:
        table = await db.get(TabularTableRow, case.table_id)
        work = await db.get(ProfessionalWorkRow, table.professional_work_id)
        beta = await db.get(TabularSubjectRow, case.original_ids["Beta Bank"])
        beta.is_locked = True
        (await db.get(VaultFileRow, "subject-beta")).is_latest = False
        await case.source(db, "subject-beta-v2", "Beta Bank", parent="subject-beta", version=2)
        await db.commit()
        before = {"table_version": table.version, "work_version": work.version,
            "sources": list(table.context_sources)}
        rejected = await TabularAssistantTool().safe_execute({
            "instruction": "Replace the existing Beta Bank proposal with its current source version.",
            "tabular_id": case.table_id,
            "subjects": [{"label": "Beta Bank", "source_file_ids": ["subject-beta-v2"]}]},
            case.context(db, "locked-existing-subject"))
        assert rejected.is_error and "authorized correction" in rejected.error_message

    async with case.factory() as db:
        table = await db.get(TabularTableRow, case.table_id)
        work = await db.get(ProfessionalWorkRow, table.professional_work_id)
        assert table.version == before["table_version"] and work.version == before["work_version"]
        assert table.context_sources == before["sources"]
        evidence = list((await db.scalars(select(ProfessionalWorkEvidenceRow).where(
            ProfessionalWorkEvidenceRow.professional_work_id == work.id))).all())
        assert {item.vault_file_id for item in evidence} == {"subject-alpha", "subject-beta"}
        rows = (await db.scalars(select(TabularSubjectRow).where(TabularSubjectRow.tabular_id == table.id))).all()
        assert {row.label: row.id for row in rows} == case.original_ids
        assert (await db.get(TabularSubjectRow, case.original_ids["Beta Bank"])).is_locked
        assert len(case.scheduled) == 1
