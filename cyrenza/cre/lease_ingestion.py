"""Deterministic CSV/XLSX lease-abstract ingestion for CRE deals."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

import structlog

from cyrenza.cre.document_production import (
    build_extraction_coverage,
    record_extraction_result,
    select_active_mapping,
)
from cyrenza.cre.reconciliation import reconcile_lease_to_rent_roll
from cyrenza.cre.review_validation import apply_core_row_validation
from cyrenza.cre.source_tables import (
    SUPPORTED_CRE_TABLE_TYPES,
    read_cre_table_candidates,
    source_security_gate,
    table_candidate_coverage,
    table_candidate_is_complete,
    table_source_locator,
)
from cyrenza.cre.tables import replace_table_rows
from cyrenza.models import (
    DealDocumentRow,
    DealRow,
    LeaseRecordRow,
    PropertyRow,
    VaultFileRow,
)
from cyrenza.tools.vault.table_normalizer import parse_number

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class LeaseIngestionResult:
    status: str
    row_count: int = 0
    variance_count: int = 0
    error: str | None = None


async def ingest_lease_document(
    deal_document_id: str,
    *,
    session_factory=None,
) -> LeaseIngestionResult:
    """Populate lease records and reconcile them against the primary rent roll."""
    if session_factory is None:
        from cyrenza.db import get_worker_session_factory
        session_factory = get_worker_session_factory()
    try:
        return await _ingest(deal_document_id, session_factory=session_factory)
    # rationale: background ingestion records parser, storage, and DB failures on the source document
    except Exception as exc:
        logger.exception(
            "cre_lease_ingestion_failed",
            deal_document_id=deal_document_id,
            error=str(exc),
        )
        try:
            async with session_factory() as session:
                document = await session.get(DealDocumentRow, deal_document_id)
                if document is not None:
                    document.extraction_status = "failed"
                    metadata = dict(document.metadata_ or {})
                    metadata["cre_extraction_error"] = str(exc)[:500]
                    document.metadata_ = metadata
                    await record_extraction_result(
                        session,
                        document=document,
                        extractor="lease",
                        status="failed",
                        error=str(exc)[:500],
                    )
                    await session.commit()
        # rationale: failure-status persistence is best-effort and must preserve the ingestion error
        except Exception:
            pass
        return LeaseIngestionResult(status="failed", error=str(exc)[:500])


async def _ingest(deal_document_id: str, *, session_factory) -> LeaseIngestionResult:
    async with session_factory() as session:
        document = await session.get(DealDocumentRow, deal_document_id)
        if document is None or document.document_kind not in {"lease", "lease_amendment"}:
            return LeaseIngestionResult(
                status="failed", error="Lease deal document not found",
            )
        file_row = await session.get(VaultFileRow, document.vault_file_id)
        deal = await session.get(DealRow, document.deal_id)
        property_row = (
            await session.get(PropertyRow, deal.property_id)
            if deal and deal.property_id else None
        )
        if file_row is None or deal is None:
            return LeaseIngestionResult(
                status="failed", error="Deal or Vault source not found",
            )
        source_allowed, security_state = source_security_gate(file_row)
        if not source_allowed:
            document.extraction_status = security_state
            await session.commit()
            return LeaseIngestionResult(
                status=security_state,
                error="Vault source has not passed security scanning",
            )
        if file_row.document_type not in SUPPORTED_CRE_TABLE_TYPES:
            document.extraction_status = "requires_advanced"
            await session.commit()
            return LeaseIngestionResult(status="requires_advanced")

        document.extraction_status = "processing"
        await session.commit()
        candidates = await read_cre_table_candidates(file_row, max_rows=5000)
        governed = await _select_governed_table(
            session,
            candidates=candidates,
            document=document,
            deal=deal,
            property_row=property_row,
        )
        table = governed[0] if governed else _select_table(candidates)
        if table is None:
            error = (
                "Required lease-abstract columns were not recognized"
                if candidates else "No reviewable lease table was found"
            )
            document.extraction_status = "needs_mapping"
            metadata = dict(document.metadata_ or {})
            metadata["cre_extraction_error"] = error
            document.metadata_ = metadata
            await record_extraction_result(
                session,
                document=document,
                extractor="lease",
                status="needs_mapping",
                error=error,
            )
            await session.commit()
            return LeaseIngestionResult(
                status="needs_mapping",
                error=error,
            )

        if not table_candidate_is_complete(table):
            source_coverage = table_candidate_coverage(table)
            error = (
                "Lease source coverage is incomplete; no partial rows were admitted"
            )
            document.extraction_status = "requires_advanced"
            metadata = dict(document.metadata_ or {})
            metadata["cre_extraction_error"] = error
            metadata["cre_source_coverage"] = source_coverage
            document.metadata_ = metadata
            await record_extraction_result(
                session,
                document=document,
                extractor="lease",
                status="partial",
                coverage={"lease": {
                    **source_coverage,
                    "required_target_field_coverage": 0.0,
                    "row_yield": 0.0,
                    "output_row_count": 0,
                }},
                error=error,
            )
            await session.commit()
            return LeaseIngestionResult(
                status="requires_advanced", error=error,
            )

        normalized = table.get("normalized") or {}
        headers = list(normalized.get("headers") or table.get("headers") or [])
        source_rows = list(normalized.get("rows") or table.get("rows") or [])
        mapping = governed[1] if governed else _map_headers(headers)
        mapping_row = governed[2] if governed else None
        source_mapping = (
            governed[3]
            if governed else {
                str(headers[index] or "").strip(): target
                for target, index in mapping.items()
            }
        )
        if not _mapping_is_usable(mapping):
            document.extraction_status = "needs_mapping"
            metadata = dict(document.metadata_ or {})
            metadata["cre_header_mapping"] = mapping
            metadata["cre_extraction_error"] = (
                "Required lease-abstract columns were not recognized"
            )
            document.metadata_ = metadata
            await record_extraction_result(
                session,
                document=document,
                extractor="lease",
                status="needs_mapping",
                error="Required lease-abstract columns were not recognized",
            )
            await session.commit()
            return LeaseIngestionResult(
                status="needs_mapping",
                error="Required lease-abstract columns were not recognized",
            )

        rows = _build_rows(
            document=document,
            headers=headers,
            source_rows=source_rows,
            mapping=mapping,
            source_locator=table_source_locator(table),
        )
        if not rows:
            raise RuntimeError("No lease records remained after normalization")
        for row in rows:
            apply_core_row_validation(row, "lease")
        await replace_table_rows(
            session,
            tenant_id=document.tenant_id,
            deal_id=document.deal_id,
            document=document,
            table_name="lease",
            rows=rows,
        )
        variances = await reconcile_lease_to_rent_roll(
            session, document=document, currency=deal.currency,
        )
        metadata = dict(document.metadata_ or {})
        metadata.update({
            "cre_header_mapping": mapping,
            "cre_header_mapping_source": "firm" if mapping_row else "system",
            "cre_header_mapping_id": mapping_row.id if mapping_row else None,
            "cre_normalization_notes": list(normalized.get("notes") or []),
            "cre_row_count": len(rows),
            "cre_extraction_quality": dict(table.get("quality") or {}),
            "cre_reconciliation_variance_count": len(variances),
        })
        metadata.pop("cre_extraction_error", None)
        document.metadata_ = metadata
        document.extraction_status = "extracted"
        coverage = build_extraction_coverage(
            table_name="lease",
            headers=headers,
            source_rows=source_rows,
            source_mapping=source_mapping,
            output_rows=rows,
            mapping=mapping_row,
        )
        await record_extraction_result(
            session,
            document=document,
            extractor="lease",
            status="extracted",
            coverage={"lease": coverage},
        )
        await session.commit()
        return LeaseIngestionResult(
            status="extracted",
            row_count=len(rows),
            variance_count=len(variances),
        )


async def _select_governed_table(
    session, *, candidates, document, deal, property_row,
):
    ranked = []
    for candidate in candidates:
        normalized = candidate.get("normalized") or {}
        headers = list(normalized.get("headers") or candidate.get("headers") or [])
        selected = await select_active_mapping(
            session,
            document=document,
            deal=deal,
            property_row=property_row,
            table_name="lease",
            headers=headers,
        )
        if selected is None:
            continue
        mapping_row, source_mapping = selected
        header_indexes = {
            str(header or "").strip(): index for index, header in enumerate(headers)
        }
        mapping = {
            target: header_indexes[source]
            for source, target in source_mapping.items()
            if source in header_indexes
        }
        if _mapping_is_usable(mapping):
            rows = list(normalized.get("rows") or candidate.get("rows") or [])
            ranked.append((len(mapping), len(rows), candidate, mapping, mapping_row, source_mapping))
    if not ranked:
        return None
    _score, _rows, candidate, mapping, mapping_row, source_mapping = max(
        ranked, key=lambda item: (item[0], item[1]),
    )
    return candidate, mapping, mapping_row, source_mapping


def _map_headers(headers: list[str]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    for index, header in enumerate(headers):
        key = _header_key(header)
        tokens = set(key.split())
        if "rental" in tokens:
            tokens.add("rent")
        if not key:
            continue
        if key in {
            "unit", "unit no", "unit number", "unit id", "suite", "suite no",
            "space", "premises", "shop", "shop no", "office", "office no",
        }:
            mapping.setdefault("suite", index)
        elif ({"tenant", "lessee", "occupant"} & tokens) and not (
            {"allowance", "improvement"} & tokens
        ):
            mapping.setdefault("tenant_name", index)
        elif "guarantor" in tokens or "obligor" in tokens:
            mapping.setdefault("guarantor_name", index)
        elif key in {"record type", "lease record type", "document type"}:
            mapping.setdefault("record_type", index)
        elif "execution" in tokens or "signed date" in key:
            mapping.setdefault("execution_date", index)
        elif "rent" in tokens and ({"commencement", "start"} & tokens):
            mapping.setdefault("rent_commencement_date", index)
        elif ({"commencement", "commence"} & tokens) or key == "lease start":
            mapping.setdefault("commencement_date", index)
        elif {"expir", "expiration", "expiry", "termination", "end"} & tokens:
            mapping.setdefault("expiration_date", index)
        elif "rent" in tokens and ({"annual", "yearly", "pa"} & tokens):
            mapping.setdefault("base_rent_annual", index)
        elif "rent" in tokens and (
            {"monthly", "month", "pm", "current"} & tokens or "per month" in key
        ):
            mapping.setdefault("base_rent_monthly", index)
        elif key in {
            "rent", "base rent", "current rent", "current rental", "passing rent",
            "passing rental", "contractual rent", "contractual rental",
        }:
            mapping.setdefault("base_rent_monthly", index)
        elif ({"area", "gla", "rsf", "sqft", "sqm", "m2", "sf"} & tokens):
            mapping.setdefault("rentable_area", index)
        elif {"recovery", "recoveries", "lease type", "expense type"} & {key, *tokens}:
            mapping.setdefault("recovery_structure", index)
        elif key in {"lease basis", "rent basis", "expense basis"}:
            mapping.setdefault("recovery_structure", index)
        elif "escalat" in key or "rent step" in key:
            mapping.setdefault("escalation", index)
        elif "option" in tokens or "renewal" in tokens:
            mapping.setdefault("options", index)
        elif "deposit" in tokens:
            mapping.setdefault("security_deposit", index)
        elif {"concession", "concessions", "free rent"} & {key, *tokens}:
            mapping.setdefault("concessions", index)
        elif key in {"use", "permitted use", "use clause"}:
            mapping.setdefault("use_clause", index)
        elif "amendment" in tokens and ({"sequence", "number", "no"} & tokens):
            mapping.setdefault("amendment_sequence", index)
        elif key in {"current", "is current", "active"}:
            mapping.setdefault("is_current", index)
        elif {
            "termination", "cotenant", "co tenancy", "rofo", "rofr",
            "exclusive", "assignment", "subletting",
        } & {key, *tokens}:
            mapping.setdefault("critical_rights", index)
    return mapping


def _mapping_is_usable(mapping: dict[str, int]) -> bool:
    has_identity = "tenant_name" in mapping or "suite" in mapping
    has_terms = bool({
        "expiration_date", "base_rent_monthly", "base_rent_annual",
        "rentable_area", "recovery_structure",
    } & mapping.keys())
    return has_identity and has_terms


def _select_table(candidates: list[dict]) -> dict | None:
    ranked = []
    for candidate in candidates:
        headers = list(
            (candidate.get("normalized") or {}).get("headers")
            or candidate.get("headers")
            or []
        )
        mapping = _map_headers(headers)
        if _mapping_is_usable(mapping):
            ranked.append((
                len(mapping),
                len((candidate.get("normalized") or {}).get("rows")
                    or candidate.get("rows")
                    or []),
                candidate,
            ))
    return max(ranked, key=lambda item: (item[0], item[1]))[2] if ranked else None


def _build_rows(*, document, headers, source_rows, mapping, source_locator):
    result = []
    for position, source_row in enumerate(source_rows, start=1):
        tenant_name = _cell(source_row, mapping.get("tenant_name"))
        suite = _cell(source_row, mapping.get("suite"))
        if not tenant_name and not suite:
            continue
        monthly = _decimal_cell(source_row, mapping.get("base_rent_monthly"))
        annual = _decimal_cell(source_row, mapping.get("base_rent_annual"))
        if monthly is None and annual is not None:
            monthly = annual / Decimal("12")
        elif annual is None and monthly is not None:
            annual = monthly * Decimal("12")
        commencement = _date_cell(source_row, mapping.get("commencement_date"))
        expiration = _date_cell(source_row, mapping.get("expiration_date"))
        escalation = _cell(source_row, mapping.get("escalation"))
        recovery_raw = _cell(source_row, mapping.get("recovery_structure"))
        schedule = []
        if monthly is not None or annual is not None:
            schedule.append({
                "start_date": str(document.effective_date or commencement or "") or None,
                "end_date": str(expiration or "") or None,
                "monthly_amount": str(monthly) if monthly is not None else None,
                "annual_amount": str(annual) if annual is not None else None,
                "escalation": escalation or None,
            })
        area_header = headers[mapping["rentable_area"]] if "rentable_area" in mapping else ""
        raw = {
            str(headers[i]): source_row[i] if i < len(source_row) else ""
            for i in range(len(headers))
        }
        result.append(LeaseRecordRow(
            tenant_id=document.tenant_id,
            deal_id=document.deal_id,
            deal_document_id=document.id,
            record_key=_record_key(position, suite, tenant_name),
            record_type=_record_type(
                _cell(source_row, mapping.get("record_type")), document.document_kind,
            ),
            tenant_name=tenant_name or f"Unknown tenant ({suite})",
            guarantor_name=_cell(source_row, mapping.get("guarantor_name")) or None,
            suite=suite or None,
            rentable_area=_decimal_cell(source_row, mapping.get("rentable_area")),
            area_unit=_area_unit(area_header),
            execution_date=_date_cell(source_row, mapping.get("execution_date")),
            commencement_date=commencement,
            rent_commencement_date=_date_cell(
                source_row, mapping.get("rent_commencement_date"),
            ),
            expiration_date=expiration,
            base_rent_schedule=schedule,
            recovery_structure=_recovery_structure(recovery_raw),
            recovery_terms={"raw": recovery_raw} if recovery_raw else {},
            options=_summary_list(_cell(source_row, mapping.get("options"))),
            critical_rights=_summary_dict(
                _cell(source_row, mapping.get("critical_rights")),
            ),
            security_deposit=_decimal_cell(
                source_row, mapping.get("security_deposit"),
            ),
            concessions=_summary_dict(
                _cell(source_row, mapping.get("concessions")),
            ),
            use_clause=_cell(source_row, mapping.get("use_clause")) or None,
            amendment_sequence=_int_cell(
                source_row, mapping.get("amendment_sequence"),
            ),
            is_current=_bool_cell(source_row, mapping.get("is_current")),
            source_locator={**source_locator, "normalized_row": position},
            raw_values=raw,
            confidence=0.92,
        ))
    return result


def _cell(row, index):
    if index is None or index >= len(row):
        return ""
    return str(row[index] or "").strip()


def _decimal_cell(row, index):
    value = parse_number(_cell(row, index))
    return Decimal(str(value)) if value is not None else None


def _date_cell(row, index) -> date | None:
    raw = _cell(row, index)
    if not raw:
        return None
    candidate = re.sub(r"\s+", " ", raw.replace(",", " ")).strip()
    formats = (
        "%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y",
        "%d-%b-%y", "%d-%b-%Y", "%d %b %Y", "%d %B %Y", "%b %d %Y",
        "%B %d %Y",
    )
    for value in (candidate, candidate[:10]):
        for fmt in formats:
            try:
                return datetime.strptime(value, fmt).date()
            except ValueError:
                continue
    return None


def _int_cell(row, index) -> int:
    value = parse_number(_cell(row, index))
    return max(0, int(value or 0))


def _bool_cell(row, index) -> bool:
    if index is None:
        return True
    return _cell(row, index).lower() not in {"false", "no", "n", "0", "inactive", "expired"}


def _record_type(raw: str, document_kind: str) -> str:
    value = raw.lower()
    if "amend" in value or document_kind == "lease_amendment":
        return "amendment"
    if "current" in value or "consolidat" in value:
        return "current_effective"
    return "base_lease"


def _recovery_structure(raw: str) -> str | None:
    value = raw.lower().replace("-", " ").strip()
    if not value:
        return None
    if "triple" in value or "nnn" in value:
        return "nnn"
    if "modified" in value or "semi gross" in value:
        return "modified_gross"
    if "full service" in value:
        return "full_service"
    if value == "net" or "single net" in value:
        return "net"
    if "gross" in value:
        return "gross"
    return "other"


def _area_unit(header: str) -> str | None:
    value = header.lower()
    if "sqm" in value or "m2" in value:
        return "sqm"
    if "sqft" in value or "sf" in value or "ft2" in value:
        return "sqft"
    return None


def _summary_list(raw: str) -> list[dict]:
    return [{"summary": raw}] if raw else []


def _summary_dict(raw: str) -> dict:
    return {"summary": raw} if raw else {}


def _header_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value).lower()).strip()


def _record_key(position: int, suite: str, tenant_name: str) -> str:
    identity = suite or tenant_name or "record"
    slug = re.sub(r"[^a-z0-9]+", "-", identity.lower()).strip("-")[:120]
    return f"lease-{position:04d}-{slug or 'record'}"
