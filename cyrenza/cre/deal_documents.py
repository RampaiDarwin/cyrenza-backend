"""Deal-document validation and Vault-linking services."""
from __future__ import annotations

from cyrenza.cre.queries import clear_primary_document, find_deal_document
from cyrenza.cre.source_tables import SUPPORTED_CRE_TABLE_TYPES
from cyrenza.models import DealDocumentRow, DealRow, VaultFileRow

VALID_DOCUMENT_KINDS = frozenset({
    "offering_memorandum",
    "rent_roll",
    "operating_statement",
    "lease",
    "lease_amendment",
    "tax_statement",
    "insurance",
    "appraisal",
    "environmental",
    "property_condition",
    "title",
    "survey",
    "construction_budget",
    "other",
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
    if vault_file.status == "quarantined":
        row.extraction_status = "quarantined"
    if (
        document_kind in {
            "rent_roll", "operating_statement", "lease", "lease_amendment",
        }
        and vault_file.document_type not in SUPPORTED_CRE_TABLE_TYPES
    ):
        row.extraction_status = "requires_advanced"
    vault_file.entity_type = "deal"
    vault_file.entity_id = deal.id
    session.add(row)
    await session.flush()
    return row, vault_file
