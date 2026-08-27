"""Governed document mappings, extraction measurement, and exception routing."""
from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select

from cyrenza.cre.native_review_tables import native_table_definition
from cyrenza.cre.taxonomy import (
    ASSET_CLASSES,
    DEAL_TYPES,
    assert_known_document_kind,
)
from cyrenza.models import (
    DealDocumentExtractionRunRow,
    DealDocumentRow,
    DealProductionExceptionRow,
    DealRow,
    FirmDocumentMappingRow,
    PropertyRow,
)

CORE_MAPPING_TARGETS = {
    "rent_roll": {
        "suite", "tenant_name", "guarantor_name", "occupancy_status",
        "rentable_area", "base_rent_monthly", "base_rent_annual",
        "market_rent_monthly", "rent_commencement_date",
        "lease_commencement_date", "lease_expiration_date",
        "recovery_structure", "escalation_terms", "security_deposit",
        "concessions", "arrears",
    },
    "operating_statement": {"line_item", "month", "total"},
    "lease": {
        "suite", "tenant_name", "guarantor_name", "record_type",
        "execution_date", "commencement_date", "rent_commencement_date",
        "expiration_date", "base_rent_monthly", "base_rent_annual",
        "rentable_area", "recovery_structure", "escalation", "options",
        "critical_rights", "security_deposit", "concessions", "use_clause",
        "amendment_sequence", "is_current",
    },
}
CORE_MAPPING_DOCUMENT_KINDS = {
    "rent_roll": {"rent_roll"},
    "operating_statement": {"operating_statement"},
    "lease": {"lease", "lease_amendment"},
}


class DocumentMappingConflictError(ValueError):
    pass


def normalize_header(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


def mapping_targets(table_name: str) -> set[str]:
    if table_name in CORE_MAPPING_TARGETS:
        return set(CORE_MAPPING_TARGETS[table_name])
    try:
        definition = native_table_definition(table_name)
    except ValueError as exc:
        raise DocumentMappingConflictError(
            f"Unsupported CRE mapping table: {table_name}",
        ) from exc
    return {column["key"] for column in definition["columns"]}


def required_mapping_targets(table_name: str) -> set[str]:
    if table_name == "operating_statement":
        return {"line_item"}
    if table_name in CORE_MAPPING_TARGETS:
        return set()
    definition = native_table_definition(table_name)
    return {
        column["key"] for column in definition["columns"] if column["required"]
    }


def required_mapping_groups(table_name: str) -> list[set[str]]:
    if table_name == "rent_roll":
        return [
            {"suite", "tenant_name"},
            {"rentable_area", "base_rent_monthly", "base_rent_annual"},
        ]
    if table_name == "lease":
        return [
            {"suite", "tenant_name"},
            {"expiration_date", "base_rent_monthly", "base_rent_annual"},
        ]
    if table_name == "operating_statement":
        return [{"line_item"}, {"month", "total"}]
    return [{field} for field in sorted(required_mapping_targets(table_name))]


def validate_mapping_contract(
    *,
    document_kind: str,
    table_name: str,
    match_headers: list[str],
    field_mapping: dict[str, str],
) -> tuple[list[str], dict[str, str]]:
    assert_known_document_kind(document_kind)
    normalized_mapping: dict[str, str] = {}
    for source_header, target in field_mapping.items():
        source = normalize_header(source_header)
        if not source:
            raise DocumentMappingConflictError("Source headers cannot be blank")
        if source in normalized_mapping:
            raise DocumentMappingConflictError(
                f"Source header is repeated after normalization: {source_header}",
            )
        normalized_mapping[source] = str(target).strip()
    if not normalized_mapping:
        raise DocumentMappingConflictError("A document mapping requires fields")
    allowed = mapping_targets(table_name)
    unknown = sorted(set(normalized_mapping.values()) - allowed)
    if unknown:
        raise DocumentMappingConflictError(
            "Unsupported target field(s): " + ", ".join(unknown),
    )
    if table_name != "operating_statement":
        mapped_targets = list(normalized_mapping.values())
        if len(mapped_targets) != len(set(mapped_targets)):
            raise DocumentMappingConflictError(
                "Only one source header may map to each target field",
            )
    normalized_match = list(dict.fromkeys(
        normalize_header(header) for header in match_headers
        if normalize_header(header)
    ))
    if not normalized_match:
        raise DocumentMappingConflictError(
            "At least one match header is required for safe mapping reuse",
        )
    missing_match = sorted(set(normalized_match) - set(normalized_mapping))
    if missing_match:
        raise DocumentMappingConflictError(
            "Match headers must also appear in field_mapping: "
            + ", ".join(missing_match),
        )
    targets = set(normalized_mapping.values())
    if table_name in CORE_MAPPING_DOCUMENT_KINDS and (
        document_kind not in CORE_MAPPING_DOCUMENT_KINDS[table_name]
    ):
        raise DocumentMappingConflictError(
            f"{table_name} does not accept {document_kind} evidence",
        )
    if table_name == "rent_roll":
        if not ({"suite", "tenant_name"} & targets):
            raise DocumentMappingConflictError(
                "A rent-roll mapping requires suite or tenant_name",
            )
        if not ({"rentable_area", "base_rent_monthly", "base_rent_annual"} & targets):
            raise DocumentMappingConflictError(
                "A rent-roll mapping requires area or base rent",
            )
    elif table_name == "lease":
        if not ({"suite", "tenant_name"} & targets):
            raise DocumentMappingConflictError(
                "A lease mapping requires suite or tenant_name",
            )
        if not ({"expiration_date", "base_rent_monthly", "base_rent_annual"} & targets):
            raise DocumentMappingConflictError(
                "A lease mapping requires expiration or base rent",
            )
    elif table_name == "operating_statement":
        if "line_item" not in targets or not ({"month", "total"} & targets):
            raise DocumentMappingConflictError(
                "An operating-statement mapping requires line_item and month or total",
            )
    else:
        required = required_mapping_targets(table_name)
        if not required <= targets:
            raise DocumentMappingConflictError(
                "Required target field(s) are missing: "
                + ", ".join(sorted(required - targets)),
            )
        definition = native_table_definition(table_name)
        if document_kind not in definition["document_kinds"]:
            raise DocumentMappingConflictError(
                f"{table_name} does not accept {document_kind} evidence",
            )
    return normalized_match, normalized_mapping


async def create_mapping_version(
    session,
    *,
    tenant_id: str,
    workspace_id: str,
    user_id: str,
    name: str,
    document_kind: str,
    table_name: str,
    match_headers: list[str],
    field_mapping: dict[str, str],
    deal_type: str | None = None,
    asset_class: str | None = None,
    notes: str | None = None,
) -> FirmDocumentMappingRow:
    if deal_type is not None and deal_type not in DEAL_TYPES:
        raise DocumentMappingConflictError(f"Unsupported CRE Deal type: {deal_type}")
    if asset_class is not None and asset_class not in ASSET_CLASSES:
        raise DocumentMappingConflictError(
            f"Unsupported CRE asset class: {asset_class}",
        )
    normalized_match, normalized_mapping = validate_mapping_contract(
        document_kind=document_kind,
        table_name=table_name,
        match_headers=match_headers,
        field_mapping=field_mapping,
    )
    version = int(await session.scalar(
        select(func.coalesce(func.max(FirmDocumentMappingRow.version), 0)).where(
            FirmDocumentMappingRow.tenant_id == tenant_id,
            FirmDocumentMappingRow.workspace_id == workspace_id,
            FirmDocumentMappingRow.name == name,
        )
    ) or 0) + 1
    row = FirmDocumentMappingRow(
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        name=name,
        version=version,
        status="draft",
        document_kind=document_kind,
        table_name=table_name,
        deal_type=deal_type,
        asset_class=asset_class,
        match_headers=normalized_match,
        field_mapping=normalized_mapping,
        notes=notes,
        created_by_user_id=user_id,
    )
    session.add(row)
    await session.flush()
    return row


async def activate_mapping(
    session, *, mapping: FirmDocumentMappingRow, user_id: str,
) -> FirmDocumentMappingRow:
    if mapping.status == "retired":
        raise DocumentMappingConflictError("A retired mapping cannot be activated")
    now = datetime.now(UTC)
    active_rows = list((await session.scalars(
        select(FirmDocumentMappingRow).where(
            FirmDocumentMappingRow.tenant_id == mapping.tenant_id,
            FirmDocumentMappingRow.workspace_id == mapping.workspace_id,
            FirmDocumentMappingRow.id != mapping.id,
            FirmDocumentMappingRow.status == "active",
        )
    )).all())
    for row in active_rows:
        same_name = row.name == mapping.name
        same_signature = (
            row.document_kind == mapping.document_kind
            and row.table_name == mapping.table_name
            and row.deal_type == mapping.deal_type
            and row.asset_class == mapping.asset_class
            and set(row.match_headers or []) == set(mapping.match_headers or [])
        )
        if same_name or same_signature:
            row.status = "retired"
            row.retired_at = now
    mapping.status = "active"
    mapping.activated_by_user_id = user_id
    mapping.activated_at = now
    mapping.retired_at = None
    return mapping


async def select_active_mapping(
    session,
    *,
    document: DealDocumentRow,
    deal: DealRow,
    property_row: PropertyRow | None,
    table_name: str,
    headers: list[Any],
) -> tuple[FirmDocumentMappingRow, dict[str, str]] | None:
    rows = list((await session.scalars(
        select(FirmDocumentMappingRow).where(
            FirmDocumentMappingRow.tenant_id == document.tenant_id,
            FirmDocumentMappingRow.workspace_id == document.workspace_id,
            FirmDocumentMappingRow.document_kind == document.document_kind,
            FirmDocumentMappingRow.table_name == table_name,
            FirmDocumentMappingRow.status == "active",
        )
    )).all())
    actual_by_normalized: dict[str, str] = {}
    for header in headers:
        raw = str(header or "").strip()
        normalized = normalize_header(raw)
        if normalized and normalized not in actual_by_normalized:
            actual_by_normalized[normalized] = raw
    candidates = []
    for row in rows:
        if row.deal_type and row.deal_type != deal.deal_type:
            continue
        if row.asset_class and (
            property_row is None or row.asset_class != property_row.asset_class
        ):
            continue
        if not set(row.match_headers or []) <= set(actual_by_normalized):
            continue
        resolved = {
            actual_by_normalized[source]: target
            for source, target in (row.field_mapping or {}).items()
            if source in actual_by_normalized
        }
        specificity = int(bool(row.deal_type)) + int(bool(row.asset_class))
        candidates.append((
            specificity, len(row.match_headers or []), row.version, row.id, row, resolved,
        ))
    if not candidates:
        return None
    *_rank, row, resolved = max(candidates, key=lambda item: item[:4])
    return row, resolved


def build_extraction_coverage(
    *,
    table_name: str,
    headers: list[Any],
    source_rows: list[list[Any]],
    source_mapping: dict[str, str],
    output_rows: list[Any],
    mapping: FirmDocumentMappingRow | None,
) -> dict[str, Any]:
    nonblank_headers = [str(header).strip() for header in headers if str(header or "").strip()]
    source_index = {str(header or "").strip(): index for index, header in enumerate(headers)}
    mapped_indexes = [
        source_index[header] for header in source_mapping if header in source_index
    ]
    possible_cells = len(source_rows) * len(mapped_indexes)
    populated_cells = sum(
        value is not None and value != ""
        for row in source_rows
        for index in mapped_indexes
        for value in [row[index] if index < len(row) else None]
    )
    targets = set(source_mapping.values())
    required_groups = required_mapping_groups(table_name)
    required_coverage = (
        sum(bool(group & targets) for group in required_groups) / len(required_groups)
        if required_groups else 1.0
    )
    validation_exceptions = sum(
        getattr(row, "validation_status", None) == "requires_review"
        for row in output_rows
    )
    review_rows = [
        {
            "row_id": getattr(row, "id", None),
            "record_key": getattr(row, "record_key", None),
            "source_locator": getattr(row, "source_locator", None) or {},
            "findings": getattr(row, "validation_findings", None) or [],
        }
        for row in output_rows
        if getattr(row, "validation_status", None) == "requires_review"
    ][:100]
    system_validated = sum(
        getattr(row, "validation_status", None) == "passed" for row in output_rows
    )
    source_row_count = len(source_rows)
    output_row_count = len(output_rows)
    row_yield = output_row_count / source_row_count if source_row_count else 0.0
    validation_rate = system_validated / output_row_count if output_row_count else 0.0
    status = "passed"
    if required_coverage < 1 or row_yield < 0.5 or validation_rate < 1:
        status = "partial"
    return {
        "status": status,
        "table_name": table_name,
        "mapping_source": "firm" if mapping else "system",
        "mapping_id": mapping.id if mapping else None,
        "mapping_version": mapping.version if mapping else None,
        "source_column_count": len(nonblank_headers),
        "mapped_source_column_count": len(source_mapping),
        "mapped_target_field_count": len(targets),
        "target_field_count": len(mapping_targets(table_name)),
        "required_target_field_count": len(required_groups),
        "required_target_field_coverage": round(required_coverage, 6),
        "required_target_groups": [sorted(group) for group in required_groups],
        "mapped_cell_coverage": round(
            populated_cells / possible_cells if possible_cells else 0.0, 6,
        ),
        "source_row_count": source_row_count,
        "output_row_count": output_row_count,
        "row_yield": round(row_yield, 6),
        "system_validated_row_count": system_validated,
        "customer_resolution_row_count": validation_exceptions,
        "customer_resolution_rows": review_rows,
        "system_validation_rate": round(validation_rate, 6),
        "unmapped_headers": [
            header for header in nonblank_headers if header not in source_mapping
        ],
    }


async def record_extraction_result(
    session,
    *,
    document: DealDocumentRow,
    extractor: str,
    status: str,
    coverage: dict[str, dict[str, Any]] | None = None,
    error: str | None = None,
) -> DealDocumentExtractionRunRow:
    coverage = dict(coverage or {})
    mapping_ids = sorted({
        item["mapping_id"] for item in coverage.values() if item.get("mapping_id")
    })
    row_count = sum(int(item.get("output_row_count") or 0) for item in coverage.values())
    exception_count = sum(
        int(item.get("customer_resolution_row_count") or 0)
        for item in coverage.values()
    )
    run = DealDocumentExtractionRunRow(
        tenant_id=document.tenant_id,
        workspace_id=document.workspace_id,
        deal_id=document.deal_id,
        deal_document_id=document.id,
        extractor=extractor,
        status=status,
        mapping_ids=mapping_ids,
        coverage=coverage,
        row_count=row_count,
        exception_count=exception_count,
        error=error,
    )
    session.add(run)
    await session.flush()
    await _sync_production_exceptions(
        session,
        document=document,
        run=run,
        extractor=extractor,
        status=status,
        coverage=coverage,
        error=error,
    )
    metadata = dict(document.metadata_ or {})
    metadata["cre_extraction_run_id"] = run.id
    all_coverage = dict(metadata.get("cre_extraction_coverage") or {})
    all_coverage[extractor] = coverage
    metadata["cre_extraction_coverage"] = all_coverage
    document.metadata_ = metadata
    return run


async def _sync_production_exceptions(
    session,
    *,
    document: DealDocumentRow,
    run: DealDocumentExtractionRunRow,
    extractor: str,
    status: str,
    coverage: dict[str, dict[str, Any]],
    error: str | None,
) -> None:
    generated: dict[str, dict[str, Any]] = {}
    if status in {"needs_mapping", "partial", "failed"}:
        category = {
            "needs_mapping": "mapping_required",
            "partial": "incomplete_source_coverage",
            "failed": "extraction_failure",
        }[status]
        key = f"{extractor}:{category}"
        generated[key] = {
            "table_name": extractor,
            "category": category,
            "route": "system_production",
            "severity": "high",
            "title": (
                "Governed document mapping required"
                if status == "needs_mapping"
                else (
                    "Document coverage is incomplete"
                    if status == "partial"
                    else "Document extraction failed"
                )
            ),
            "detail": error or "The document could not enter CRE production.",
            "context": {"status": status},
        }
    for table_name, item in coverage.items():
        if (
            float(item.get("required_target_field_coverage") or 0) < 1
            or float(item.get("row_yield") or 0) < 0.5
        ):
            key = f"{extractor}:{table_name}:coverage"
            generated[key] = {
                "table_name": table_name,
                "category": "low_coverage",
                "route": "system_production",
                "severity": "high",
                "title": f"Low extraction coverage in {table_name.replace('_', ' ')}",
                "detail": "Required fields or source rows were not captured reliably.",
                "context": item,
            }
        review_count = int(item.get("customer_resolution_row_count") or 0)
        if review_count:
            key = f"{extractor}:{table_name}:row_validation"
            generated[key] = {
                "table_name": table_name,
                "category": "row_validation",
                "route": "client_evidence",
                "severity": "medium",
                "title": (
                    f"{review_count} {table_name.replace('_', ' ')} row(s) "
                    "require evidence correction"
                ),
                "detail": (
                    "The normalized rows failed deterministic admission and "
                    "cannot enter production until supported source evidence "
                    "is corrected, confirmed, or replaced."
                ),
                "context": item,
            }
    existing = list((await session.scalars(
        select(DealProductionExceptionRow).where(
            DealProductionExceptionRow.tenant_id == document.tenant_id,
            DealProductionExceptionRow.deal_document_id == document.id,
            DealProductionExceptionRow.exception_key.like(f"{extractor}:%"),
        )
    )).all())
    by_key = {row.exception_key: row for row in existing}
    now = datetime.now(UTC)
    for key, payload in generated.items():
        row = by_key.get(key)
        if row is None:
            row = DealProductionExceptionRow(
                tenant_id=document.tenant_id,
                workspace_id=document.workspace_id,
                deal_id=document.deal_id,
                deal_document_id=document.id,
                exception_key=key,
                **payload,
            )
            session.add(row)
        else:
            for field, value in payload.items():
                setattr(row, field, value)
        row.extraction_run_id = run.id
        row.status = "open"
        row.resolution = None
        row.resolved_by_user_id = None
        row.resolved_at = None
    for key, row in by_key.items():
        if key not in generated and row.status == "open":
            row.status = "resolved"
            row.resolution = "Automatically resolved by successful re-extraction."
            row.resolved_at = now


def serialize_mapping(row: FirmDocumentMappingRow) -> dict[str, Any]:
    return {
        "mapping_id": row.id,
        "workspace_id": row.workspace_id,
        "name": row.name,
        "version": row.version,
        "status": row.status,
        "document_kind": row.document_kind,
        "table_name": row.table_name,
        "deal_type": row.deal_type,
        "asset_class": row.asset_class,
        "match_headers": row.match_headers or [],
        "field_mapping": row.field_mapping or {},
        "notes": row.notes,
        "created_by_user_id": row.created_by_user_id,
        "activated_by_user_id": row.activated_by_user_id,
        "activated_at": row.activated_at,
        "retired_at": row.retired_at,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


__all__ = [
    "DocumentMappingConflictError",
    "activate_mapping",
    "build_extraction_coverage",
    "create_mapping_version",
    "mapping_targets",
    "record_extraction_result",
    "select_active_mapping",
    "serialize_mapping",
    "validate_mapping_contract",
]
