"""A rejected Assistant revision leaves its evidence and result intact under RLS."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from cyrenza.auth.middleware import AuthContext
from cyrenza.cre.tabular_structure import bound_work_evidence_ids
from cyrenza.db import set_current_tenant
from cyrenza.models import (
    ProfessionalWorkEvidenceRow,
    ProfessionalWorkRow,
    TabularRunRow,
    TabularSubjectRow,
    TabularTableRow,
    VaultFileRow,
)
from cyrenza.security.tabular_access import require_tabular_access
from cyrenza.tools.base import ToolContext
from cyrenza.tools.review_tools import TabularAssistantTool
from tests.test_rls_production import TENANT_A, TENANT_B, real_db  # noqa: F401

pytestmark = pytest.mark.real_db


@pytest.mark.asyncio
@pytest.mark.parametrize("labels", [("Alpha",), ("Repairs", "Insurance", "Utilities", "Total expenses")])
async def test_revision_rollback_skipped_versions_retry_and_revocation(real_db, monkeypatch, labels):  # noqa: F811
    _, factory = real_db
    set_current_tenant(TENANT_A)
    scheduled = []
    monkeypatch.setattr("cyrenza.tools.tabular.schedule_tabular_run", lambda *args: scheduled.append(args))
    common = {"tenant_id": TENANT_A, "workspace_id": f"ws-{TENANT_A}", "owner_id": f"user-{TENANT_A}"}
    async with factory() as db:
        source = await db.get(VaultFileRow, f"vf-{TENANT_A}")
        source.security_status = "clean"
        source.content_hash = "a" * 64
        await db.commit()
        ctx = ToolContext(tenant_id=TENANT_A, workspace_id=common["workspace_id"], user_id=common["owner_id"],
            db=db, redis=AsyncMock(), message_id="pg-revision-instruction", enforce_authorization=True)
        created = await TabularAssistantTool().safe_execute({"instruction": "Compare this lender proposal." if len(labels) == 1 else "Reconcile current expenses against budget.",
            "subjects": [{"label": label, "source_file_ids": [source.id]} for label in labels],
            "questions": [{"label": "Principal", "instruction": "Establish the stated principal.", "answer_type": "money"}]}, ctx)
        assert not created.is_error, created.error_message
        table_id = created.data["tabular_id"]
        table = await db.get(TabularTableRow, table_id)
        work = await db.get(ProfessionalWorkRow, table.professional_work_id)
        row = await db.scalar(select(TabularSubjectRow).where(TabularSubjectRow.tabular_id == table_id))
        row_id, original_basis = row.id, bound_work_evidence_ids(row=row, review=table)
        original_subjects = {(item.id, item.label) for item in (await db.scalars(select(TabularSubjectRow).where(TabularSubjectRow.tabular_id == table_id))).all()}
        source.is_latest = False
        db.add(VaultFileRow(id="pg-source-v2", **common, filename=source.filename, document_type=source.document_type,
            storage_path=source.storage_path, size_bytes=source.size_bytes, content_hash="b" * 64,
            status="ready", security_status="clean", version=2, parent_file_id=source.id, is_latest=False))
        await db.flush()
        db.add(VaultFileRow(id="pg-source-v3", **common, filename=source.filename, document_type=source.document_type,
            storage_path=source.storage_path, size_bytes=source.size_bytes, content_hash="c" * 64,
            status="ready", security_status="clean", version=3, parent_file_id="pg-source-v2"))
        row.is_locked = True
        for run in (await db.scalars(select(TabularRunRow).where(TabularRunRow.tabular_id == table_id))).all():
            run.status = "completed"
        await db.commit()
        original_version, original_work_version = table.version, work.version
        request = {"instruction": "Update the comparison from the revised proposal.", "tabular_id": table_id,
                   "vault_file_ids": ["pg-source-v3"]}
        rejected = await TabularAssistantTool().safe_execute(request, ctx)
        assert rejected.is_error and "authorized correction" in rejected.error_message
    async with factory() as db:
        table = await db.get(TabularTableRow, table_id)
        work = await db.get(ProfessionalWorkRow, table.professional_work_id)
        row = await db.get(TabularSubjectRow, row_id)
        assert table.version == original_version and work.version == original_work_version
        assert bound_work_evidence_ids(row=row, review=table) == original_basis
        evidence = (await db.scalars(select(ProfessionalWorkEvidenceRow).where(
            ProfessionalWorkEvidenceRow.professional_work_id == work.id))).all()
        assert {item.vault_file_id for item in evidence} == {f"vf-{TENANT_A}"}
        row.is_locked = False
        intermediate = await db.get(VaultFileRow, "pg-source-v2")
        intermediate.version = 3
        await db.commit()
        ctx.db = db
        malformed = await TabularAssistantTool().safe_execute(request, ctx)
        assert malformed.is_error and "lineage" in malformed.error_message
    async with factory() as db:
        table = await db.get(TabularTableRow, table_id)
        work = await db.get(ProfessionalWorkRow, table.professional_work_id)
        row = await db.get(TabularSubjectRow, row_id)
        assert table.version == original_version and work.version == original_work_version
        assert bound_work_evidence_ids(row=row, review=table) == original_basis
        (await db.get(VaultFileRow, "pg-source-v2")).version = 2
        await db.commit()
        ctx.db = db
        revised = await TabularAssistantTool().safe_execute(request, ctx)
        assert not revised.is_error, revised.error_message
        assert {(item["row_id"], item["label"]) for item in revised.data["rows"]} == original_subjects
        evidence = (await db.scalars(select(ProfessionalWorkEvidenceRow).where(
            ProfessionalWorkEvidenceRow.professional_work_id == work.id,
            ProfessionalWorkEvidenceRow.vault_file_id == "pg-source-v3"))).one()
        assert bound_work_evidence_ids(row=row, review=table) == [evidence.id]
        assert all(bound_work_evidence_ids(row=item, review=table) == [evidence.id]
                   for item in (await db.scalars(select(TabularSubjectRow).where(TabularSubjectRow.tabular_id == table_id))).all())
        assert len(scheduled) == 2
        for run in (await db.scalars(select(TabularRunRow).where(TabularRunRow.tabular_id == table_id))).all():
            run.status = "completed"
        await db.commit()
        repeated = await TabularAssistantTool().safe_execute(request, ctx)
        assert not repeated.is_error, repeated.error_message
        assert len(scheduled) == 2
    set_current_tenant(TENANT_B)
    async with factory() as db:
        assert await db.get(TabularTableRow, table_id) is None
    set_current_tenant(TENANT_A)
    async with factory() as db:
        (await db.get(VaultFileRow, "pg-source-v3")).deleted_at = datetime.now(UTC)
        await db.commit()
    async with factory() as db:
        with pytest.raises(HTTPException):
            await require_tabular_access(tabular_id=table_id, session=db,
                auth=AuthContext(tenant_id=TENANT_A, user_id=common["owner_id"], role="user"))
