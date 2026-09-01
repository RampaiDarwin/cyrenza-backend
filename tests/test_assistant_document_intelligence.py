"""Document interpretation is narrow, durable and bound to professional work."""

import pytest
from sqlalchemy import select

from cyrenza.models import (
    DealDocumentRelationshipRow,
    DealDocumentRow,
    DealProductionExceptionRow,
    DealRow,
    ProfessionalWorkComponentRow,
    ProfessionalWorkRow,
    VaultFileRow,
    WorkspaceRow,
)
from cyrenza.tools.base import ToolContext
from cyrenza.tools.document_intelligence import DocumentIntelligenceTool


@pytest.mark.asyncio
async def test_interpretation_run_binds_to_professional_assignment(
    db_session, mock_redis, monkeypatch,
) -> None:
    deal = DealRow(
        id="document-tool-deal",
        tenant_id="document-tool-tenant",
        workspace_id="document-tool-workspace",
        name="Document Tool Deal",
        deal_type="acquisition",
        stage="diligence",
        currency="USD",
        created_by_user_id="document-tool-user",
    )
    workspace = WorkspaceRow(
        id=deal.workspace_id,
        tenant_id=deal.tenant_id,
        name="Document tool workspace",
        slug="document-tool-workspace",
        owner_id="document-tool-user",
        is_personal=True,
        is_active=True,
    )
    authority_work = ProfessionalWorkRow(
        id="document-tool-authority-work",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_context_id=deal.id,
        assignment_type="structured_evidence_review",
        title="Interpret acquisition evidence",
        purpose="Admit contract-conforming evidence and surface exceptions.",
        status="scoped",
        scope={}, exclusions=[], expected_outputs=["document interpretation"],
        responsibility_manifest={
            "cyrenza_produces": ["source-connected evidence review"],
            "client_provides": ["complete evidence"],
            "client_retains": ["professional judgment and authority"],
        },
        owner_user_id="document-tool-user",
        created_by_user_id="document-tool-user",
    )
    file_row = VaultFileRow(
        id="document-tool-file",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        filename="Rent Roll.xlsx",
        document_type="xlsx",
        size_bytes=1024,
        storage_path="vault/document-tool.xlsx",
        owner_id="document-tool-user",
        status="ready",
        security_status="clean",
        indexing_status="indexed",
    )
    document = DealDocumentRow(
        id="document-tool-document",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        vault_file_id=file_row.id,
        document_kind="rent_roll",
        extraction_status="pending",
        review_status="pending",
        is_primary=True,
    )
    db_session.add_all([workspace, deal, authority_work, file_row, document])
    await db_session.commit()

    def _capture_spawn(_name, coroutine):
        coroutine.close()

    monkeypatch.setattr("cyrenza.observability.task_manager.spawn", _capture_spawn)
    ctx = ToolContext(
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        user_id="document-tool-user",
        db=db_session,
        redis=mock_redis,
        deal_id=deal.id,
        professional_work_id=authority_work.id,
        enforce_authorization=False,
    )
    result = await DocumentIntelligenceTool().safe_execute({
        "action": "interpret",
        "document_id": document.id,
    }, ctx)
    assert result.is_error is False, result.error_message
    assert "professional_work_id" not in result.data

    component = await db_session.scalar(select(ProfessionalWorkComponentRow).where(
        ProfessionalWorkComponentRow.professional_work_id == authority_work.id,
        ProfessionalWorkComponentRow.document_interpretation_run_id
        == result.data["interpretation_run_id"],
    ))
    assert component is not None
    await db_session.refresh(authority_work)
    assert authority_work.status == "in_progress"


@pytest.mark.asyncio
async def test_interpretation_establishes_internal_authority_automatically(
    db_session, mock_redis, monkeypatch,
) -> None:
    deal = DealRow(
        id="unbound-document-deal",
        tenant_id="unbound-document-tenant",
        workspace_id="unbound-document-workspace",
        name="Unbound Document Deal",
        deal_type="acquisition",
        stage="diligence",
        currency="USD",
        created_by_user_id="unbound-document-user",
    )
    workspace = WorkspaceRow(
        id=deal.workspace_id,
        tenant_id=deal.tenant_id,
        name="Unbound document workspace",
        slug="unbound-document-workspace",
        owner_id="unbound-document-user",
        is_personal=True,
        is_active=True,
    )
    file_row = VaultFileRow(
        id="unbound-document-file",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        filename="T12.xlsx",
        document_type="xlsx",
        size_bytes=1024,
        storage_path="vault/unbound-document.xlsx",
        owner_id="unbound-document-user",
        status="ready",
        security_status="clean",
        indexing_status="indexed",
    )
    document = DealDocumentRow(
        id="unbound-document",
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        vault_file_id=file_row.id,
        document_kind="operating_statement",
        extraction_status="pending",
        review_status="pending",
        is_primary=True,
    )
    db_session.add_all([workspace, deal, file_row, document])
    await db_session.commit()

    def _capture_spawn(_name, coroutine):
        coroutine.close()

    monkeypatch.setattr("cyrenza.observability.task_manager.spawn", _capture_spawn)
    ctx = ToolContext(
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        user_id="unbound-document-user",
        db=db_session,
        redis=mock_redis,
        deal_id=deal.id,
        enforce_authorization=False,
    )
    result = await DocumentIntelligenceTool().safe_execute({
        "action": "interpret", "document_id": document.id,
    }, ctx)
    assert result.is_error is False, result.error_message
    assert "professional_work_id" not in result.data
    created = list((await db_session.scalars(select(ProfessionalWorkRow))).all())
    assert len(created) == 1
    assert created[0].deal_context_id == deal.id


@pytest.mark.asyncio
async def test_exception_and_relationship_queries_remain_narrow(
    db_session, mock_redis,
) -> None:
    deal = DealRow(
        id="document-query-deal",
        tenant_id="document-query-tenant",
        workspace_id="document-query-workspace",
        name="Document Query Deal",
        deal_type="acquisition",
        stage="diligence",
        created_by_user_id="document-query-user",
    )
    files = [
        VaultFileRow(
            id=f"document-query-file-{index}",
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            filename=f"Document {index}.pdf",
            document_type="pdf",
            size_bytes=1024,
            storage_path=f"vault/document-query-{index}.pdf",
            owner_id="document-query-user",
            status="ready",
            security_status="clean",
        )
        for index in range(1, 4)
    ]
    documents = [
        DealDocumentRow(
            id=f"document-query-document-{index}",
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            deal_id=deal.id,
            vault_file_id=file_row.id,
            document_kind="lease" if index == 1 else "lease_amendment",
            extraction_status="pending",
            review_status="pending",
        )
        for index, file_row in enumerate(files, start=1)
    ]
    exceptions = [
        DealProductionExceptionRow(
            id=f"document-query-exception-{index}",
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            deal_id=deal.id,
            deal_document_id=documents[0].id,
            exception_key=f"interpretation:test-{index}",
            table_name="document_interpretation",
            category="candidate_review",
            route="professional_judgment",
            severity="medium",
            title=f"Exception {index}",
            detail="A bounded interpretation exception.",
            context={"interpretation_run_id": f"run-{index}"},
        )
        for index in range(1, 3)
    ]
    relationships = [
        DealDocumentRelationshipRow(
            id="document-query-relationship-1",
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            deal_id=deal.id,
            from_document_id=documents[0].id,
            to_document_id=documents[1].id,
            relationship_type="amends",
        ),
        DealDocumentRelationshipRow(
            id="document-query-relationship-2",
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            deal_id=deal.id,
            from_document_id=documents[1].id,
            to_document_id=documents[2].id,
            relationship_type="amends",
        ),
    ]
    db_session.add_all([deal, *files, *documents, *exceptions, *relationships])
    await db_session.commit()
    ctx = ToolContext(
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        user_id="document-query-user",
        db=db_session,
        redis=mock_redis,
        deal_id=deal.id,
        enforce_authorization=False,
    )
    tool = DocumentIntelligenceTool()

    exception_result = await tool.safe_execute({
        "action": "exceptions",
        "interpretation_run_id": "run-1",
    }, ctx)
    assert exception_result.is_error is False, exception_result.error_message
    assert [row["exception_id"] for row in exception_result.data["exceptions"]] == [
        exceptions[0].id,
    ]

    relationship_result = await tool.safe_execute({
        "action": "relationships",
        "document_id": documents[0].id,
    }, ctx)
    assert relationship_result.is_error is False, relationship_result.error_message
    assert [
        row["relationship_id"]
        for row in relationship_result.data["relationships"]
    ] == [relationships[0].id]
