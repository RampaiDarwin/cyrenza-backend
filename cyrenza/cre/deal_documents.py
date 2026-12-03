"""Deal-document validation and Vault-linking services."""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import delete, select, update

from cyrenza.cre.native_review_tables import has_native_table_for_document
from cyrenza.cre.queries import clear_primary_document, find_deal_document
from cyrenza.cre.review_validation import (
    HUMAN_ACCEPTED_REVIEW_STATUSES,
    SYSTEM_VALIDATION_PASSED,
)
from cyrenza.cre.source_tables import SUPPORTED_CRE_TABLE_TYPES
from cyrenza.cre.taxonomy import DOCUMENT_KINDS
from cyrenza.models import (
    ArtifactProvenanceRow,
    ArtifactRow,
    ConversationRow,
    DealDiligenceIssueRow,
    DealDocumentRelationshipRow,
    DealDocumentRow,
    DealProductionExceptionRow,
    DealReviewTableRow,
    DealRow,
    DealVarianceRow,
    DocumentCandidateFactRow,
    ExtractedFieldRow,
    ExtractedFieldSourceRow,
    LeaseRecordRow,
    MessageRow,
    OperatingStatementLineRow,
    RentRollEntryRow,
    TabularCellRow,
    TabularCellSourceRow,
    TabularSubjectSourceRow,
    TabularTableRow,
    VaultFileRow,
)

VALID_DOCUMENT_KINDS = frozenset(DOCUMENT_KINDS)
CORE_REVIEW_DOCUMENT_KINDS = frozenset({
    "rent_roll", "operating_statement", "lease", "lease_amendment",
})


class DealDocumentTargetNotFoundError(LookupError):
    pass


class DealDocumentConflictError(ValueError):
    pass


async def invalidate_replaced_vault_evidence(
    session,
    *,
    previous_file_id: str,
    replacement_file_id: str,
    replacement_hash: str | None,
) -> dict[str, int]:
    """Mark every derived result that depended on a replaced file as stale.

    Accepted work is never rewritten. The immutable historical result remains,
    while its currentness is revoked and downstream calculations are made
    ineligible for acceptance until rerun against the replacement evidence.
    """
    documents = list((await session.scalars(
        select(DealDocumentRow).where(
            DealDocumentRow.vault_file_id == previous_file_id,
        )
    )).all())
    source_file = await session.get(VaultFileRow, previous_file_id)
    if not documents and source_file is None:
        return {
            "documents": 0,
            "fields": 0,
            "cells": 0,
            "tables": 0,
            "artifacts": 0,
            "messages": 0,
        }
    document_ids = [row.id for row in documents]
    for document in documents:
        metadata = dict(document.metadata_ or {})
        metadata["source_replaced"] = {
            "replacement_file_id": replacement_file_id,
            "replacement_hash": replacement_hash,
            "invalidated_at": datetime.now(UTC).isoformat(),
        }
        document.metadata_ = metadata
        document.review_status = "stale"

    field_ids = list((await session.scalars(
        select(ExtractedFieldSourceRow.extracted_field_id).where(
            ExtractedFieldSourceRow.deal_document_id.in_(document_ids),
        )
    )).all())
    field_count = 0
    if field_ids:
        result = await session.execute(
            update(ExtractedFieldRow)
            .where(
                ExtractedFieldRow.id.in_(field_ids),
                ExtractedFieldRow.is_current.is_(True),
            )
            .values(is_current=False)
        )
        field_count = int(getattr(result, "rowcount", 0) or 0)
    await session.execute(
        update(DocumentCandidateFactRow)
        .where(
            DocumentCandidateFactRow.deal_document_id.in_(document_ids),
            DocumentCandidateFactRow.admission_status != "rejected",
        )
        .values(admission_status="stale")
    )

    direct_cells = list((await session.scalars(
        select(TabularCellRow)
        .join(TabularCellSourceRow, TabularCellSourceRow.cell_id == TabularCellRow.id)
        .where(TabularCellSourceRow.deal_document_id.in_(document_ids))
    )).all())
    row_sources = list((await session.scalars(
        select(TabularSubjectSourceRow).where(
            TabularSubjectSourceRow.deal_document_id.in_(document_ids),
        )
    )).all())
    affected_rows = {(source.tabular_id, source.row_id) for source in row_sources}
    if source_file is not None:
        from cyrenza.security.derived_access import evidence_references

        candidates = (await session.scalars(select(TabularTableRow).where(
            TabularTableRow.tenant_id == source_file.tenant_id,
            TabularTableRow.workspace_id == source_file.workspace_id,
        ))).all()
        for table in candidates:
            for source in table.context_sources or []:
                if ("vault", previous_file_id) in set(evidence_references(source)):
                    affected_rows.add((table.id, source.get("row_id")))
    row_cells: list[TabularCellRow] = []
    for tabular_id, row_id in affected_rows:
        row_cells.extend(list((await session.scalars(
            select(TabularCellRow).where(
                TabularCellRow.tabular_id == tabular_id,
                *([TabularCellRow.row_id == row_id] if row_id else []),
            )
        )).all()))
    cells_by_id = {row.id: row for row in [*direct_cells, *row_cells]}
    for cell in cells_by_id.values():
        cell.is_stale = True
        cell.execution_status = "stale"

    from cyrenza.cre.tabular import mark_dependents_stale

    for cell in cells_by_id.values():
        await mark_dependents_stale(
            session,
            tabular_id=cell.tabular_id,
            source_column_id=cell.column_id,
            row_id=cell.row_id,
        )

    table_ids = {cell.tabular_id for cell in cells_by_id.values()}
    tables = list((await session.scalars(
        select(TabularTableRow).where(TabularTableRow.id.in_(table_ids))
    )).all()) if table_ids else []
    for table in tables:
        if table.status == "accepted":
            table.status = "needs_review"
        # Preserve who accepted which prior basis and when. Currentness is
        # revoked by the table/cell stale state; historical acceptance is not
        # silently rewritten.
        table.version += 1
        table.updated_at = datetime.now(UTC)

    artifact_ids = list((await session.scalars(
        select(ArtifactProvenanceRow.artifact_id).where(
            ArtifactProvenanceRow.source_file_id == previous_file_id,
        )
    )).all())
    # Older outputs can retain an exact source/table receipt without the
    # flattened provenance source_file_id. Currentness must follow that
    # retained basis too, not only the presence of a sidecar field.
    from cyrenza.security.derived_access import evidence_references

    cursor = ""
    tenant_id = source_file.tenant_id if source_file else documents[0].tenant_id
    while True:
        candidates = list((await session.scalars(select(ArtifactRow).where(
            ArtifactRow.tenant_id == tenant_id, ArtifactRow.id > cursor,
        ).order_by(ArtifactRow.id).limit(100))).all())
        if not candidates:
            break
        for candidate in candidates:
            references = set(evidence_references(candidate.metadata_ or {}))
            if ("vault", previous_file_id) in references or any(("tabular", identifier) in references for identifier in table_ids):
                artifact_ids.append(candidate.id)
        cursor = candidates[-1].id
    artifacts = list((await session.scalars(
        select(ArtifactRow).where(ArtifactRow.id.in_(set(artifact_ids)))
    )).all()) if artifact_ids else []
    for artifact in artifacts:
        metadata = dict(artifact.metadata_ or {})
        stale_sources = list(metadata.get("stale_sources") or [])
        stale_sources.append({
            "source_file_id": previous_file_id,
            "replacement_file_id": replacement_file_id,
            "replacement_hash": replacement_hash,
            "invalidated_at": datetime.now(UTC).isoformat(),
        })
        metadata["stale_sources"] = stale_sources[-100:]
        metadata["is_stale"] = True
        artifact.metadata_ = metadata
        # The prior review remains an immutable historical fact. Consumers
        # must inspect is_stale before presenting the artifact as current.

    messages = list((await session.scalars(
        select(MessageRow)
        .join(ConversationRow, ConversationRow.id == MessageRow.conversation_id)
        .where(
            MessageRow.tenant_id == (source_file.tenant_id if source_file else documents[0].tenant_id),
            ConversationRow.workspace_id == (source_file.workspace_id if source_file else documents[0].workspace_id),
        )
    )).all())
    invalidated_messages = 0
    for message in messages:
        metadata = dict(message.metadata_ or {})
        receipt = metadata.get("context_receipt")
        if not isinstance(receipt, dict):
            continue
        source_items = [
            *(receipt.get("items") or []),
            *(receipt.get("resolved_during_turn") or []),
        ]
        direct_source_changed = any(
            isinstance(item, dict)
            and previous_file_id in {
                str(item.get("source_id") or ""),
                str(item.get("source_file_id") or ""),
                str(item.get("document_id") or ""),
            }
            for item in source_items
        )
        from cyrenza.security.derived_access import evidence_references

        derived_table_changed = any(
            kind == "tabular" and identifier in table_ids
            for kind, identifier in evidence_references([receipt, message.tool_calls])
        )
        if not direct_source_changed and not derived_table_changed:
            continue
        metadata["stale"] = True
        metadata["stale_reason"] = (
            "A source used for this result has a newer version."
        )
        metadata["source_replacement"] = {
            "previous_file_id": previous_file_id,
            "replacement_file_id": replacement_file_id,
            "replacement_hash": replacement_hash,
        }
        message.metadata_ = metadata
        invalidated_messages += 1

    await session.flush()
    return {
        "documents": len(documents),
        "fields": field_count,
        "cells": len(cells_by_id),
        "tables": len(tables),
        "artifacts": len(artifacts),
        "messages": invalidated_messages,
    }


async def validate_deal_document_target(
    session,
    *,
    tenant_id: str,
    workspace_id: str,
    deal_id: str,
    document_kind: str,
) -> DealRow:
    if document_kind not in VALID_DOCUMENT_KINDS:
        raise ValueError(f"Unsupported CRE document kind: {document_kind}")
    deal = await session.get(DealRow, deal_id)
    if (
        deal is None
        or deal.tenant_id != tenant_id
        or deal.workspace_id != workspace_id
        or deal.status == "archived"
    ):
        raise DealDocumentTargetNotFoundError("Deal workspace not found")
    return deal


async def link_vault_file_to_deal(
    session,
    *,
    deal: DealRow,
    vault_file_id: str,
    document_kind: str,
    linked_by_user_id: str,
    linked_by_tenant_role: str | None = None,
    source_party: str | None = None,
    as_of_date=None,
    effective_date=None,
    is_primary: bool = False,
    metadata: dict | None = None,
    allow_quarantined: bool = False,
) -> tuple[DealDocumentRow, VaultFileRow]:
    if document_kind not in VALID_DOCUMENT_KINDS:
        raise ValueError(f"Unsupported CRE document kind: {document_kind}")
    # The caller's knowledge of a Vault UUID is never authority to admit that
    # evidence into a Deal. Re-evaluate workspace membership, file ACL and
    # every relationship-aware ethical wall immediately before creating the
    # authoritative link. ``allow_quarantined`` is reserved for a file the
    # same request just uploaded; the explicit status check below still
    # refuses failed/pending objects.
    from cyrenza.vault.acl import authorized_vault_file

    vault_file = await authorized_vault_file(
        tenant_id=deal.tenant_id,
        user_id=linked_by_user_id,
        file_id=vault_file_id,
        db=session,
        latest_only=False,
        include_pending=allow_quarantined,
        tenant_role=linked_by_tenant_role,
    )
    if (
        vault_file is None
        or vault_file.tenant_id != deal.tenant_id
        or vault_file.workspace_id != deal.workspace_id
        or vault_file.deleted_at is not None
        or vault_file.status not in (
            {"ready", "quarantined"} if allow_quarantined else {"ready"}
        )
    ):
        raise DealDocumentTargetNotFoundError("Vault file not found")

    existing = await find_deal_document(
        session, deal_id=deal.id, vault_file_id=vault_file.id,
    )
    if existing is not None:
        raise DealDocumentConflictError("Vault file is already linked to this deal")

    if is_primary:
        await clear_primary_document(
            session,
            tenant_id=deal.tenant_id,
            deal_id=deal.id,
            document_kind=document_kind,
        )

    row = DealDocumentRow(
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        vault_file_id=vault_file.id,
        document_kind=document_kind,
        source_party=source_party,
        as_of_date=as_of_date,
        effective_date=effective_date,
        is_primary=is_primary,
        metadata_=metadata or {},
        linked_by_user_id=linked_by_user_id,
    )
    from cyrenza.cre.document_structure import INTERPRETABLE_DOCUMENT_TYPES
    if (
        document_kind not in CORE_REVIEW_DOCUMENT_KINDS
        and not has_native_table_for_document(document_kind)
        and vault_file.document_type not in INTERPRETABLE_DOCUMENT_TYPES
    ):
        row.extraction_status = "not_applicable"
    if vault_file.status == "quarantined":
        row.extraction_status = "quarantined"
    if vault_file.document_type not in INTERPRETABLE_DOCUMENT_TYPES:
        row.extraction_status = "requires_advanced"
    session.add(row)
    await session.flush()
    await sync_vault_file_deal_scope(
        session,
        vault_file=vault_file,
    )
    return row, vault_file


async def sync_vault_file_deal_scope(
    session,
    *,
    vault_file: VaultFileRow,
) -> None:
    """Keep the legacy scalar scope truthful without losing many-Deal links.

    ``DealDocumentRow`` is the authority relationship. The Vault scalar is
    retained only as a single-Deal query optimization and compatibility
    projection. Multi-Deal evidence is deliberately left unscoped here and is
    authorized from all relationship rows in ``vault.acl``.
    """
    deal_ids = {
        str(value)
        for value in (
            await session.scalars(
                select(DealDocumentRow.deal_id).where(
                    DealDocumentRow.tenant_id == vault_file.tenant_id,
                    DealDocumentRow.workspace_id == vault_file.workspace_id,
                    DealDocumentRow.vault_file_id == vault_file.id,
                )
            )
        ).all()
    }
    if len(deal_ids) == 1:
        vault_file.entity_type = "deal"
        vault_file.entity_id = next(iter(deal_ids))
    elif len(deal_ids) > 1:
        vault_file.entity_type = None
        vault_file.entity_id = None
    elif vault_file.entity_type == "deal":
        vault_file.entity_type = None
        vault_file.entity_id = None
    await session.flush()


async def clear_deal_document_extraction(
    session, *, document_id: str,
) -> None:
    """Remove source-derived rows before a document is reclassified."""
    for model in (
        RentRollEntryRow,
        OperatingStatementLineRow,
        LeaseRecordRow,
        DealReviewTableRow,
    ):
        await session.execute(
            delete(model).where(model.deal_document_id == document_id)
        )
    variance_ids = select(DealVarianceRow.id).where(
        DealVarianceRow.source_document_id == document_id,
    )
    await session.execute(
        delete(DealDiligenceIssueRow).where(
            DealDiligenceIssueRow.source_variance_id.in_(variance_ids),
        )
    )
    await session.execute(
        delete(DealVarianceRow).where(
            DealVarianceRow.source_document_id == document_id,
        )
    )
    await session.execute(
        update(DealProductionExceptionRow).where(
            DealProductionExceptionRow.deal_document_id == document_id,
            DealProductionExceptionRow.status == "open",
        ).values(
            status="resolved",
            resolution="Automatically resolved because the document was reclassified.",
            resolved_at=datetime.now(UTC),
        )
    )
    admitted_field_ids = select(ExtractedFieldSourceRow.extracted_field_id).where(
        ExtractedFieldSourceRow.deal_document_id == document_id,
    )
    await session.execute(
        update(ExtractedFieldRow).where(
            ExtractedFieldRow.id.in_(admitted_field_ids),
            ExtractedFieldRow.is_current.is_(True),
        ).values(is_current=False)
    )
    await session.execute(
        update(DocumentCandidateFactRow).where(
            DocumentCandidateFactRow.deal_document_id == document_id,
            DocumentCandidateFactRow.admission_status != "rejected",
        ).values(admission_status="stale")
    )
    await session.execute(
        update(DealDocumentRelationshipRow).where(
            (
                (DealDocumentRelationshipRow.from_document_id == document_id)
                | (DealDocumentRelationshipRow.to_document_id == document_id)
            ),
            DealDocumentRelationshipRow.status != "rejected",
        ).values(
            status="rejected",
            rationale="Invalidated because the document was reclassified.",
        )
    )


async def sync_deal_document_review_status(
    session, *, tenant_id: str, deal_document_id: str,
) -> str:
    """Aggregate every core and native Review row backed by one source."""
    document = await session.get(DealDocumentRow, deal_document_id)
    if document is None or document.tenant_id != tenant_id:
        raise DealDocumentTargetNotFoundError("CRE source document not found")
    positions: list[tuple[str, str]] = []
    for model in (
        RentRollEntryRow,
        OperatingStatementLineRow,
        LeaseRecordRow,
        DealReviewTableRow,
    ):
        positions.extend((await session.execute(
            select(model.review_status, model.validation_status).where(
                model.tenant_id == tenant_id,
                model.deal_document_id == deal_document_id,
            )
        )).all())
    review_statuses = [review for review, _validation in positions]
    inadmissible = [
        (review, validation) for review, validation in positions
        if review == "rejected" or validation != SYSTEM_VALIDATION_PASSED
    ]
    system_admitted = [
        (review, validation) for review, validation in positions
        if review not in HUMAN_ACCEPTED_REVIEW_STATUSES
        and validation == SYSTEM_VALIDATION_PASSED
    ]
    if "rejected" in review_statuses:
        status = "rejected"
    elif not positions or inadmissible:
        status = "unreviewed"
    elif system_admitted:
        status = "system_validated"
    elif "corrected" in review_statuses:
        status = "corrected"
    else:
        status = "approved"
    document.review_status = status
    return status


def schedule_deal_document_ingestion(
    document: DealDocumentRow,
    vault_file: VaultFileRow,
    *,
    run_id: str | None = None,
) -> None:
    """Schedule a committed durable document-processing run.

    Production callers create the run in their own transaction and pass its
    id.  The fallback enqueue exists for compatibility with internal callers;
    it persists the row before any extraction begins.
    """
    from cyrenza.cre.document_structure import INTERPRETABLE_DOCUMENT_TYPES
    if (
        vault_file.document_type not in SUPPORTED_CRE_TABLE_TYPES
        and vault_file.document_type not in INTERPRETABLE_DOCUMENT_TYPES
    ):
        return
    from cyrenza.cre.document_processing import (
        schedule_deal_document_processing,
    )
    if run_id is not None:
        schedule_deal_document_processing(run_id)
        return
    from cyrenza.observability.task_manager import spawn

    spawn(
        f"cre_document_enqueue:{document.id}",
        _enqueue_legacy_document_processing(document.id),
    )


async def _enqueue_legacy_document_processing(document_id: str) -> None:
    from cyrenza.cre.document_processing import (
        enqueue_deal_document_processing,
        process_deal_document_run,
    )
    from cyrenza.db import get_worker_session_factory

    session_factory = get_worker_session_factory()
    async with session_factory() as session:
        document = await session.get(DealDocumentRow, document_id)
        if document is None:
            return
        run = await enqueue_deal_document_processing(
            session, document=document,
        )
        await session.commit()
        run_id = run.id
    await process_deal_document_run(run_id, session_factory=session_factory)
