"""A revised Vault source invalidates every dependent result."""

from __future__ import annotations

import pytest

from cyrenza.cre.deal_documents import invalidate_replaced_vault_evidence
from cyrenza.models import (
    ArtifactProvenanceRow,
    ArtifactRow,
    ConversationRow,
    DealDocumentRow,
    DealRow,
    ExtractedFieldRow,
    ExtractedFieldSourceRow,
    MessageRow,
    ProfessionalWorkRow,
    TabularCellRow,
    TabularCellSourceRow,
    TabularColumnRow,
    TabularSubjectRow,
    TabularSubjectSourceRow,
    TabularTableRow,
    VaultFileRow,
)


@pytest.mark.asyncio
@pytest.mark.parametrize('receipt', ['authorization', 'nested_claim'])
async def test_retained_source_receipt_invalidates_old_outputs_without_flattened_sidecar(test_client, receipt):
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        source = VaultFileRow(id='receipt-source',tenant_id='test-tenant-456',workspace_id='test-ws-001',
            owner_id='test-user-123',filename='proposal.txt',document_type='txt',storage_path='controlled',size_bytes=1,status='ready')
        basis = ({'_authorization_references':[['vault',source.id]]} if receipt == 'authorization' else
                 {'tabular_document':{'claims':[{'sources':[{'source_locator':{'vault_file_id':source.id}}]}]}})
        old = ArtifactRow(id='receipt-output',tenant_id=source.tenant_id,workspace_id=source.workspace_id,
            title='Original comparison',format='docx',storage_path='unchanged-original.docx',review_status='passed',metadata_=basis)
        unrelated = ArtifactRow(id='unrelated-output',tenant_id=source.tenant_id,workspace_id=source.workspace_id,
            title='Unrelated',format='docx',storage_path='other.docx',metadata_={'note':'receipt-source is mentioned in prose only'})
        db.add_all([source,old,unrelated])
        await db.flush()
        result = await invalidate_replaced_vault_evidence(db,previous_file_id=source.id,
            replacement_file_id='replacement',replacement_hash='changed')
        assert result['artifacts'] == 1
        assert old.metadata_['is_stale']
        assert old.review_status == 'passed' and old.storage_path == 'unchanged-original.docx'
        assert 'is_stale' not in unrelated.metadata_


@pytest.mark.asyncio
async def test_independent_source_revision_invalidates_answer_and_document_without_a_deal(test_client):
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        source = VaultFileRow(id="independent-source", tenant_id="test-tenant-456", workspace_id="test-ws-001", filename="terms.txt", document_type="txt", size_bytes=10, storage_path="controlled", owner_id="test-user-123", status="ready", version=1)
        conversation = ConversationRow(id="independent-source-conversation", tenant_id=source.tenant_id, workspace_id=source.workspace_id, user_id=source.owner_id, title="Terms")
        message = MessageRow(id="independent-source-answer", tenant_id=source.tenant_id, conversation_id=conversation.id, role="assistant", content="The rate is 6%.", sequence=1, metadata_={"context_receipt": {"items": [{"source_type": "rag", "source_id": "chunk-1", "document_id": source.id}]}})
        artifact = ArtifactRow(id="independent-source-output", tenant_id=source.tenant_id, workspace_id=source.workspace_id, title="Terms", format="docx", storage_path="controlled.docx")
        work = ProfessionalWorkRow(id="independent-source-work", tenant_id=source.tenant_id, workspace_id=source.workspace_id, title="Terms", purpose="Compare terms", assignment_type="lender_comparison", created_by_user_id=source.owner_id)
        table = TabularTableRow(id="independent-source-table", tenant_id=source.tenant_id, workspace_id=source.workspace_id, professional_work_id=work.id, title="Terms", row_subject_type="document", status="accepted", created_by_user_id=source.owner_id, owner_user_id=source.owner_id, context_sources=[{"source_type": "vault", "source_id": source.id + ":1", "row_id": "independent-source-row", "detail": {"file_id": source.id}}])
        row = TabularSubjectRow(id="independent-source-row", tenant_id=source.tenant_id, workspace_id=source.workspace_id, tabular_id=table.id, record_key="terms", label="Lender", subject_type="document", created_by_user_id=source.owner_id)
        column = TabularColumnRow(id="independent-source-column", tenant_id=source.tenant_id, workspace_id=source.workspace_id, tabular_id=table.id, key="rate", label="Rate", mode="extraction", data_type="percent", created_by_user_id=source.owner_id)
        cell = TabularCellRow(id="independent-source-cell", tenant_id=source.tenant_id, workspace_id=source.workspace_id, tabular_id=table.id, row_id=row.id, column_id=column.id, value=0.06, execution_status="completed", is_locked=True)
        db.add_all([source, conversation, message, artifact, work, table, row, column, cell])
        await db.flush()
        db.add(ArtifactProvenanceRow(tenant_id=source.tenant_id, artifact_id=artifact.id, marker_id="test", source_file_id=source.id, resolution_status="resolved"))
        await db.flush()
        result = await invalidate_replaced_vault_evidence(db, previous_file_id=source.id, replacement_file_id="replacement", replacement_hash="b" * 64)
        assert result["documents"] == 0
        assert result["artifacts"] == 1
        assert result["messages"] == 1
        assert result["cells"] == 1
        assert result["tables"] == 1
        assert cell.is_stale and cell.is_locked and cell.value == 0.06
        assert table.status == "needs_review"
        assert message.metadata_["stale"] is True
        assert message.content == "The rate is 6%."
        assert artifact.metadata_["is_stale"] is True


@pytest.mark.asyncio
async def test_revised_source_propagates_staleness_through_outputs(test_client):
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as session:
        deal = DealRow(
            id="source-change-deal",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            name="Source Change Matter",
            deal_type="acquisition",
            created_by_user_id="test-user-123",
        )
        old_file = VaultFileRow(
            id="source-change-v1",
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            filename="rent-roll.csv",
            document_type="csv",
            size_bytes=10,
            storage_path="old",
            storage_backend="local",
            content_hash="a" * 64,
            status="ready",
            security_status="clean",
            indexing_status="indexed",
            owner_id="test-user-123",
            version=1,
            is_latest=False,
        )
        new_file = VaultFileRow(
            id="source-change-v2",
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            filename="rent-roll.csv",
            document_type="csv",
            size_bytes=12,
            storage_path="new",
            storage_backend="local",
            content_hash="b" * 64,
            status="ready",
            security_status="clean",
            indexing_status="indexed",
            owner_id="test-user-123",
            version=2,
            parent_file_id=old_file.id,
            is_latest=True,
        )
        document = DealDocumentRow(
            id="source-change-document",
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            deal_id=deal.id,
            vault_file_id=old_file.id,
            document_kind="rent_roll",
            extraction_status="completed",
            review_status="accepted",
        )
        work = ProfessionalWorkRow(
            id="source-change-work",
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            deal_context_id=deal.id,
            assignment_type="rent_roll_reconciliation",
            title="Rent roll reconciliation",
            purpose="Establish current rent.",
            status="in_progress",
            owner_user_id="test-user-123",
            reviewer_user_id="test-user-123",
            created_by_user_id="test-user-123",
        )
        table = TabularTableRow(
            id="source-change-table",
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            professional_work_id=work.id,
            deal_id=deal.id,
            title="Current rents",
            row_subject_type="tenant",
            status="accepted",
            version=1,
            owner_user_id="test-user-123",
            accepted_by_user_id="test-user-123",
            created_by_user_id="test-user-123",
        )
        row = TabularSubjectRow(
            id="source-change-row",
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            deal_id=deal.id,
            tabular_id=table.id,
            record_key="tenant-1",
            label="Anchor Tenant",
            subject_type="tenant",
            created_by_user_id="test-user-123",
        )
        column = TabularColumnRow(
            id="source-change-column",
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            deal_id=deal.id,
            tabular_id=table.id,
            key="current_rent",
            label="Current rent",
            data_type="money",
            mode="extract",
            created_by_user_id="test-user-123",
        )
        cell = TabularCellRow(
            id="source-change-cell",
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            deal_id=deal.id,
            tabular_id=table.id,
            row_id=row.id,
            column_id=column.id,
            value=100,
            execution_status="completed",
            is_stale=False,
        )
        field = ExtractedFieldRow(
            id="source-change-field",
            tenant_id=deal.tenant_id,
            deal_id=deal.id,
            canonical_key="lease.base_rent_monthly",
            value=100,
            data_type="money",
            is_current=True,
        )
        artifact = ArtifactRow(
            id="source-change-artifact",
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            deal_id=deal.id,
            conversation_id=None,
            title="Recommendation",
            format="docx",
            storage_path="recommendation.docx",
            review_status="approved",
        )
        conversation = ConversationRow(
            id="source-change-conversation",
            tenant_id=deal.tenant_id,
            workspace_id=deal.workspace_id,
            user_id="test-user-123",
            deal_id=deal.id,
            title="Source-backed result",
        )
        message = MessageRow(
            id="source-change-message",
            conversation_id=conversation.id,
            tenant_id=deal.tenant_id,
            role="assistant",
            content="The current rent is 100.",
            sequence=1,
            metadata_={
                "context_receipt": {
                    "items": [{"source_id": old_file.id}],
                    "resolved_during_turn": [],
                },
            },
        )
        session.add_all([
            deal, old_file, new_file, document, work, table, row, column, cell,
            field, artifact, conversation, message,
        ])
        await session.flush()
        session.add_all([
            ExtractedFieldSourceRow(
                tenant_id=deal.tenant_id,
                deal_id=deal.id,
                extracted_field_id=field.id,
                deal_document_id=document.id,
                quoted_text="100",
                source_hash="a" * 64,
            ),
            TabularSubjectSourceRow(
                tenant_id=deal.tenant_id,
                workspace_id=deal.workspace_id,
                deal_id=deal.id,
                tabular_id=table.id,
                row_id=row.id,
                deal_document_id=document.id,
                source_hash="a" * 64,
            ),
            TabularCellSourceRow(
                tenant_id=deal.tenant_id,
                workspace_id=deal.workspace_id,
                deal_id=deal.id,
                tabular_id=table.id,
                cell_id=cell.id,
                deal_document_id=document.id,
                source_hash="a" * 64,
            ),
            ArtifactProvenanceRow(
                artifact_id=artifact.id,
                tenant_id=deal.tenant_id,
                marker_id="chunk:source:1",
                source_file_id=old_file.id,
                resolution_status="resolved",
            ),
        ])
        await session.flush()

        result = await invalidate_replaced_vault_evidence(
            session,
            previous_file_id=old_file.id,
            replacement_file_id=new_file.id,
            replacement_hash=new_file.content_hash,
        )

        assert result == {
            "documents": 1,
            "fields": 1,
            "cells": 1,
            "tables": 1,
            "artifacts": 1,
            "messages": 1,
        }
        assert document.review_status == "stale"
        assert field.is_current is False
        assert cell.is_stale is True
        assert cell.execution_status == "stale"
        assert table.status == "needs_review"
        assert table.version == 2
        assert table.accepted_by_user_id == "test-user-123"
        assert artifact.review_status == "approved"
        assert artifact.metadata_["is_stale"] is True
        assert message.metadata_["stale"] is True
