"""Deal-document validation and Vault-linking services."""
from __future__ import annotations

from sqlalchemy import delete, select

from cyrenza.cre.native_review_tables import has_native_table_for_document
from cyrenza.cre.queries import clear_primary_document, find_deal_document
from cyrenza.cre.source_tables import SUPPORTED_CRE_TABLE_TYPES
from cyrenza.cre.taxonomy import DOCUMENT_KINDS
from cyrenza.models import (
    DealDiligenceIssueRow,
    DealDocumentRow,
    DealReviewTableRow,
    DealRow,
    DealVarianceRow,
    LeaseRecordRow,
    OperatingStatementLineRow,
    RentRollEntryRow,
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
    source_party: str | None = None,
    as_of_date=None,
    effective_date=None,
    is_primary: bool = False,
    metadata: dict | None = None,
    allow_quarantined: bool = False,
) -> tuple[DealDocumentRow, VaultFileRow]:
    if document_kind not in VALID_DOCUMENT_KINDS:
        raise ValueError(f"Unsupported CRE document kind: {document_kind}")
    vault_file = await session.get(VaultFileRow, vault_file_id)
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
    if (
        document_kind not in CORE_REVIEW_DOCUMENT_KINDS
        and not has_native_table_for_document(document_kind)
    ):
        row.extraction_status = "not_applicable"
    if vault_file.status == "quarantined":
        row.extraction_status = "quarantined"
    if (
        document_kind in CORE_REVIEW_DOCUMENT_KINDS
        or has_native_table_for_document(document_kind)
    ) and vault_file.document_type not in SUPPORTED_CRE_TABLE_TYPES:
        row.extraction_status = "requires_advanced"
    vault_file.entity_type = "deal"
    vault_file.entity_id = deal.id
    session.add(row)
    await session.flush()
    return row, vault_file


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


async def sync_deal_document_review_status(
    session, *, tenant_id: str, deal_document_id: str,
) -> str:
    """Aggregate every core and native Review row backed by one source."""
    document = await session.get(DealDocumentRow, deal_document_id)
    if document is None or document.tenant_id != tenant_id:
        raise DealDocumentTargetNotFoundError("CRE source document not found")
    statuses: list[str] = []
    for model in (
        RentRollEntryRow,
        OperatingStatementLineRow,
        LeaseRecordRow,
        DealReviewTableRow,
    ):
        statuses.extend((await session.scalars(
            select(model.review_status).where(
                model.tenant_id == tenant_id,
                model.deal_document_id == deal_document_id,
            )
        )).all())
    if "rejected" in statuses:
        status = "rejected"
    elif not statuses or "unreviewed" in statuses:
        status = "unreviewed"
    elif "corrected" in statuses:
        status = "corrected"
    else:
        status = "approved"
    document.review_status = status
    return status


def schedule_deal_document_ingestion(
    document: DealDocumentRow, vault_file: VaultFileRow,
) -> None:
    """Schedule CRE table extraction after the document link is committed."""
    if vault_file.document_type not in SUPPORTED_CRE_TABLE_TYPES:
        return
    from cyrenza.observability.task_manager import spawn
    if document.document_kind == "rent_roll":
        from cyrenza.cre.rent_roll_ingestion import ingest_rent_roll_document
        spawn(
            "cre_rent_roll_ingest",
            _ingest_core_then_native(document.id, ingest_rent_roll_document),
        )
    elif document.document_kind == "operating_statement":
        from cyrenza.cre.operating_statement_ingestion import (
            ingest_operating_statement_document,
        )
        spawn(
            "cre_operating_statement_ingest",
            _ingest_core_then_native(
                document.id, ingest_operating_statement_document,
            ),
        )
    elif document.document_kind in {"lease", "lease_amendment"}:
        from cyrenza.cre.lease_ingestion import ingest_lease_document
        spawn(
            "cre_lease_ingest",
            _ingest_core_then_native(document.id, ingest_lease_document),
        )
    elif has_native_table_for_document(document.document_kind):
        from cyrenza.cre.native_table_ingestion import ingest_native_review_document
        spawn(
            "cre_native_review_table_ingest",
            ingest_native_review_document(document.id),
        )


async def _ingest_core_then_native(document_id: str, core_ingest) -> None:
    """Keep shared-source core and specialist extraction deterministic."""
    result = await core_ingest(document_id)
    if getattr(result, "status", None) != "extracted":
        return
    from cyrenza.cre.native_table_ingestion import ingest_native_review_document
    await ingest_native_review_document(document_id)
