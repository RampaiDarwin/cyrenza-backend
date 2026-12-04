"""Generated-document production journey: interpretation to effective terms,
durable Tabular execution, acceptance, document bytes, and measured proof.
These controlled documents are deliberately not counted as customer evidence.
"""

import copy
import hashlib
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select

from cyrenza.cre.document_interpretation import (
    decide_document_relationship,
    interpret_deal_document,
    review_candidate_fact,
)
from cyrenza.cre.tabular import build_tabular_output_context, execute_run
from cyrenza.cre.tabular_outputs import build_tabular_document
from cyrenza.models import (
    DealDocumentRelationshipRow,
    DealDocumentRow,
    DocumentCandidateFactRow,
    TabularCellRow,
    TabularColumnRow,
    TabularRunRow,
    TabularSubjectRow,
    TabularSubjectSourceRow,
    TabularTableRow,
    VaultFileRow,
)
from cyrenza.quality.tabular_run_evidence import measure_tabular_run
from tests.test_cre_document_intelligence import _seed_document


@pytest.mark.asyncio
async def test_generated_lease_and_rent_amendment_execute_to_document_and_measured_proof(test_client):
    deal_id, base_id = await _seed_document(test_client, suffix="terms-base", document_kind="lease",
                                          filename="base-lease.txt", document_type="txt")
    _, amendment_id = await _seed_document(test_client, suffix="terms-amend", document_kind="lease_amendment",
                                         filename="rent-amendment.txt", document_type="txt", deal_id=deal_id)
    factory = test_client._transport.app.state.session_factory_test
    texts = {base_id: "LEASE AGREEMENT\nTenant: North Quay Pharmacy\nBase rent: USD 5,000\nExpiration date: 30 June 2030",
             amendment_id: "LEASE AMENDMENT\nTenant: North Quay Pharmacy\nAmendment date: 1 August 2026\nRevised base rent: USD 5,500"}
    file_bytes = {}
    async with factory() as session:
        for identifier, text in texts.items():
            document = await session.get(DealDocumentRow, identifier)
            file = await session.get(VaultFileRow, document.vault_file_id)
            data = text.encode()
            file.content_hash = hashlib.sha256(data).hexdigest()
            file.size_bytes = len(data)
            file_bytes[file.id] = data
            document.effective_date = date(2026, 1, 1) if identifier == base_id else date(2026, 8, 1)
        await session.commit()
    for identifier, text in texts.items():
        await interpret_deal_document(identifier, session_factory=factory, allow_model=False, extraction={
            "text": text, "quality": {"method": "digital", "confidence": 1},
            "pages": [{"page_number": 1, "state": "native_text", "confidence": 1,
                       "layout_regions": [{"bbox": [10, 10, 500, 700], "text": text, "kind": "native_block"}]}],
        })
    async with factory() as session:
        relation = await session.scalar(select(DealDocumentRelationshipRow).where(
            DealDocumentRelationshipRow.from_document_id == amendment_id))
        assert relation is not None
        await decide_document_relationship(session, relationship=relation, decision="confirmed", user_id="test-user-123")
        rent = await session.scalar(select(DocumentCandidateFactRow).where(
            DocumentCandidateFactRow.deal_document_id == amendment_id,
            DocumentCandidateFactRow.canonical_key == "lease.base_rent"))
        assert rent is not None
        await review_candidate_fact(session, candidate=rent, decision="approved", user_id="test-user-123")
        common = {"tenant_id": "test-tenant-456", "workspace_id": "test-ws-001", "deal_id": deal_id}
        review = TabularTableRow(id="term-review", **common, title="Effective lease terms", row_subject_type="document_group",
                                      source_strategy="row_grouped", created_by_user_id="test-user-123", owner_user_id="test-user-123")
        row = TabularSubjectRow(id="lease-row", **common, tabular_id=review.id, record_key="north-quay-lease",
                                   label="North Quay Pharmacy", subject_type="document_group", created_by_user_id="test-user-123")
        from tests.production_ownership import own_production

        own_production(session, review)
        session.add_all([review, row])
        for index, (key, label, data_type) in enumerate([
            ("lease.base_rent", "Current base rent", "money"), ("lease.expiration_date", "Lease expiry", "date"),
        ]):
            session.add(TabularColumnRow(id=f"term-column-{index}", **common, tabular_id=review.id, key=key,
                                           label=label, data_type=data_type, mode="extraction", instruction=f"Establish {label}",
                                           position=index, is_required=True, created_by_user_id="test-user-123",
                                           format_config={"evidence_contract": {"canonical_key": key, "as_of": "2026-08-27"}}))
        for identifier in texts:
            document = await session.get(DealDocumentRow, identifier)
            file = await session.get(VaultFileRow, document.vault_file_id)
            session.add(TabularSubjectSourceRow(**common, tabular_id=review.id, row_id=row.id,
                                               deal_document_id=identifier, source_hash=file.content_hash))
        run = TabularRunRow(id="term-run", **common, tabular_id=review.id, idempotency_key="effective-terms",
                               created_by_user_id="test-user-123")
        session.add(run)
        await session.commit()
        result = await execute_run(session, run.id)
        assert result.status == "completed", result.error
        assert result.completed_cells == 2
        snapshot = await build_tabular_output_context(session, review)
        assert not snapshot["exceptions"], snapshot["exceptions"]
        values = snapshot["rows"][0]["values"]
        assert values == {"lease.base_rent": 5500.0, "lease.expiration_date": "2030-06-30"}
        sources = snapshot["rows"][0]["sources"]
        assert sources["lease.base_rent"][0]["deal_document_id"] == amendment_id
        assert sources["lease.expiration_date"][0]["deal_document_id"] == base_id
        truth = {
            "schema_version": "tabular-run-truth-v1", "source_kind": "generated",
            "sources": [{"vault_file_id": identifier, "sha256": hashlib.sha256(content).hexdigest()}
                        for identifier, content in file_bytes.items()],
            "cells": [
                {"record_key": "north-quay-lease", "column_key": "lease.base_rent", "value": 5500.0,
                 "sources": [{"vault_file_id": "file-intelligence-terms-amend", "quoted_text": "Revised base rent: USD 5,500",
                              "locator": {"page": 1}}]},
                {"record_key": "north-quay-lease", "column_key": "lease.expiration_date", "value": "2030-06-30",
                 "sources": [{"vault_file_id": "file-intelligence-terms-base", "quoted_text": "Expiration date: 30 June 2030",
                              "locator": {"page": 1}}]},
            ],
        }

        async def read_source(file):
            return file_bytes[file.id]

        measured = await measure_tabular_run(session, tenant_id=review.tenant_id, workspace_id=review.workspace_id,
                                            run_id=run.id, ground_truth=truth, read_source=read_source)
        assert measured["correct_cell_count"] == 2
        assert measured["silent_false_admission_count"] == 0
        assert not measured["production_ready"]
        wrong_truth = copy.deepcopy(truth)
        wrong_truth["cells"][0]["value"] = 5000.0
        incorrect = await measure_tabular_run(session, tenant_id=review.tenant_id, workspace_id=review.workspace_id,
                                             run_id=run.id, ground_truth=wrong_truth, read_source=read_source)
        assert incorrect["silent_false_admission_count"] == 1
        with pytest.raises(ValueError, match="workspace"):
            await measure_tabular_run(session, tenant_id=review.tenant_id, workspace_id="other-workspace",
                                      run_id=run.id, ground_truth=truth, read_source=read_source)
        # Reserved customer acceptance is not performed by the executor.
        assert review.status == "needs_review"
        review.status = "accepted"
        review.accepted_by_user_id = "test-user-123"
        review.accepted_at = datetime.now(UTC)
        inspected = await build_tabular_output_context(session, review)
        from cyrenza.cre.tabular import tabular_acceptance_basis
        review.acceptance_snapshot = {
            "tabular_version": review.version,
            "basis_fingerprint": inspected["basis_fingerprint"],
            "basis": tabular_acceptance_basis(inspected),
        }
        await session.commit()
        accepted = await build_tabular_output_context(session, review)
        document = build_tabular_document([accepted], title="Lease terms", options={"format": "docx"})
        assert document["manifest"]["claims"][0]["support"] == "admitted_field"
        assert document["manifest"]["claims"][0]["value"] == 5500.0
        assert "USD 5,500" in document["artifact"]["content"]
        relation.status = "rejected"
        await session.commit()
        revoked = await build_tabular_output_context(session, review)
        assert not revoked["production_ready"]
        assert any(item["type"] == "semantic_evidence_changed" for item in revoked["exceptions"])
        cell = await session.scalar(select(TabularCellRow).where(TabularCellRow.column_id == "term-column-0"))
        cell.value = 9999
        await session.commit()
        with pytest.raises(ValueError, match="changed since"):
            await measure_tabular_run(session, tenant_id=review.tenant_id, workspace_id=review.workspace_id,
                                      run_id=run.id, ground_truth=truth, read_source=read_source)
