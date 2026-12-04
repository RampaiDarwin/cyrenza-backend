"""Deterministic CSV/XLSX rent-roll ingestion into reviewable CRE rows."""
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
from cyrenza.cre.reconciliation import reconcile_deal_leases, refresh_open_variances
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
    DealVarianceRow,
    PropertyRow,
    RentRollEntryRow,
    VaultFileRow,
)
from cyrenza.tools.vault.table_normalizer import parse_number

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class RentRollIngestionResult:
    status: str
    row_count: int = 0
    variance_count: int = 0
    error: str | None = None


async def ingest_rent_roll_document(
    deal_document_id: str,
    *,
    session_factory=None,
) -> RentRollIngestionResult:
    """Populate normalized rows for one CSV/XLSX rent-roll document."""
    if session_factory is None:
        from cyrenza.db import get_worker_session_factory
        session_factory = get_worker_session_factory()

    try:
        return await _ingest(deal_document_id, session_factory=session_factory)
    # rationale: background ingestion records parser, storage, and DB failures on the source document
    except Exception as exc:
        logger.exception(
            "cre_rent_roll_ingestion_failed",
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
                        extractor="rent_roll",
                        status="failed",
                        error=str(exc)[:500],
                    )
                    await session.commit()
        # rationale: failure-status persistence is best-effort and must preserve the ingestion error
        except Exception:
            pass
        return RentRollIngestionResult(status="failed", error=str(exc)[:500])


async def _ingest(deal_document_id: str, *, session_factory) -> RentRollIngestionResult:
    async with session_factory() as session:
        document = await session.get(DealDocumentRow, deal_document_id)
        if document is None or document.document_kind != "rent_roll":
            return RentRollIngestionResult(
                status="failed", error="Rent-roll deal document not found",
            )
        file_row = await session.get(VaultFileRow, document.vault_file_id)
        deal = await session.get(DealRow, document.deal_id)
        property_row = (
            await session.get(PropertyRow, deal.property_id)
            if deal and deal.property_id else None
        )
        if file_row is None or deal is None:
            return RentRollIngestionResult(
                status="failed", error="Deal or Vault source not found",
            )
        source_allowed, security_state = source_security_gate(file_row)
        if not source_allowed:
            document.extraction_status = security_state
            await session.commit()
            return RentRollIngestionResult(
                status=security_state,
                error="Vault source has not passed security scanning",
            )
        if file_row.document_type not in SUPPORTED_CRE_TABLE_TYPES:
            document.extraction_status = "requires_advanced"
            await session.commit()
            return RentRollIngestionResult(status="requires_advanced")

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
                "Required rent-roll columns were not recognized"
                if candidates else "No reviewable rent-roll table was found"
            )
            document.extraction_status = "needs_mapping"
            metadata = dict(document.metadata_ or {})
            metadata["cre_extraction_error"] = error
            document.metadata_ = metadata
            await record_extraction_result(
                session,
                document=document,
                extractor="rent_roll",
                status="needs_mapping",
                error=error,
            )
            await session.commit()
            return RentRollIngestionResult(
                status="needs_mapping",
                error=error,
            )

        if not table_candidate_is_complete(table):
            source_coverage = table_candidate_coverage(table)
            error = (
                "Rent-roll source coverage is incomplete; no partial rows "
                "were admitted"
            )
            document.extraction_status = "requires_advanced"
            metadata = dict(document.metadata_ or {})
            metadata["cre_extraction_error"] = error
            metadata["cre_source_coverage"] = source_coverage
            document.metadata_ = metadata
            await record_extraction_result(
                session,
                document=document,
                extractor="rent_roll",
                status="partial",
                coverage={"rent_roll": {
                    **source_coverage,
                    "required_target_field_coverage": 0.0,
                    "row_yield": 0.0,
                    "output_row_count": 0,
                }},
                error=error,
            )
            await session.commit()
            return RentRollIngestionResult(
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
            metadata["cre_extraction_error"] = "Required rent-roll columns were not recognized"
            document.metadata_ = metadata
            await record_extraction_result(
                session,
                document=document,
                extractor="rent_roll",
                status="needs_mapping",
                error="Required rent-roll columns were not recognized",
            )
            await session.commit()
            return RentRollIngestionResult(
                status="needs_mapping",
                error="Required rent-roll columns were not recognized",
            )

        rows = _build_rows(
            tenant_id=document.tenant_id,
            deal_id=document.deal_id,
            document_id=document.id,
            headers=headers,
            source_rows=source_rows,
            mapping=mapping,
            source_locator=table_source_locator(table),
        )
        if not rows:
            raise RuntimeError("No rent-roll records remained after normalization")
        for row in rows:
            apply_core_row_validation(row, "rent_roll")

        await replace_table_rows(
            session,
            tenant_id=document.tenant_id,
            deal_id=document.deal_id,
            document=document,
            table_name="rent_roll",
            rows=rows,
        )
        generated_variances = _build_total_variances(
            document=document,
            currency=deal.currency,
            totals_checks=list(normalized.get("totals_check") or []),
        )
        variances = await refresh_open_variances(
            session,
            tenant_id=document.tenant_id,
            deal_id=document.deal_id,
            source_document_id=document.id,
            categories={"rent_roll_total_mismatch"},
            generated=generated_variances,
        )
        lease_variance_count = await reconcile_deal_leases(
            session,
            tenant_id=document.tenant_id,
            deal_id=document.deal_id,
            currency=deal.currency,
        )
        metadata = dict(document.metadata_ or {})
        metadata.update({
            "cre_header_mapping": mapping,
            "cre_header_mapping_source": "firm" if mapping_row else "system",
            "cre_header_mapping_id": mapping_row.id if mapping_row else None,
            "cre_normalization_notes": list(normalized.get("notes") or []),
            "cre_totals_check": list(normalized.get("totals_check") or []),
            "cre_row_count": len(rows),
            "cre_extraction_quality": dict(table.get("quality") or {}),
            "cre_lease_reconciliation_variance_count": lease_variance_count,
        })
        metadata.pop("cre_extraction_error", None)
        document.metadata_ = metadata
        document.extraction_status = "extracted"
        coverage = build_extraction_coverage(
            table_name="rent_roll",
            headers=headers,
            source_rows=source_rows,
            source_mapping=source_mapping,
            output_rows=rows,
            mapping=mapping_row,
        )
        await record_extraction_result(
            session,
            document=document,
            extractor="rent_roll",
            status="extracted",
            coverage={"rent_roll": coverage},
        )
        await session.commit()
        return RentRollIngestionResult(
            status="extracted",
            row_count=len(rows),
            variance_count=len(variances) + lease_variance_count,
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
            table_name="rent_roll",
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
        # A quoted rent per square metre/foot is a rate, not the total rent.
        # In particular it must not win over a later Monthly_Rent column or
        # fall through to the rentable-area mapping. Rates need an explicit
        # governed derivation; never admit them as currency amounts.
        area_tokens = {"sqm", "sqft", "m2", "sf", "rsf", "sq", "square"}
        if "rent" in tokens and area_tokens & tokens:
            continue
        if key in {
            "unit", "unit no", "unit number", "unit id", "suite", "suite no",
            "space", "premises", "shop", "shop no", "office", "office no",
        }:
            mapping.setdefault("suite", index)
        elif ({"tenant", "lessee", "occupant"} & tokens) and not (
            {"market", "allowance"} & tokens
        ):
            mapping.setdefault("tenant_name", index)
        elif "guarantor" in tokens or "obligor" in tokens:
            mapping.setdefault("guarantor_name", index)
        elif "status" in tokens or "occupancy" in tokens or {"occ", "vac"} <= tokens:
            mapping.setdefault("occupancy_status", index)
        elif {"market", "rent"} <= tokens:
            mapping.setdefault("market_rent_monthly", index)
        elif "rent" in tokens and ({"annual", "yearly", "pa"} & tokens):
            mapping.setdefault("base_rent_annual", index)
        elif "rent" in tokens and (
            {"monthly", "month", "pm"} & tokens
            or "per month" in key
            or "p m" in key
        ):
            mapping.setdefault("base_rent_monthly", index)
        elif key in {
            "rent", "base rent", "net rent", "net rental", "passing rent",
            "passing rental", "contractual rent", "contractual rental",
            "current rental",
        }:
            mapping.setdefault("base_rent_monthly", index)
        elif (
            {"area", "gla", "rsf", "sqft", "sqm", "m2", "sf"} & tokens
            or "rentable area" in key
        ):
            mapping.setdefault("rentable_area", index)
        elif "rent" in tokens and ({"commencement", "start"} & tokens):
            mapping.setdefault("rent_commencement_date", index)
        elif "lease" in tokens and ({"commencement", "start"} & tokens):
            mapping.setdefault("lease_commencement_date", index)
        elif {"expir", "expiration", "expiry", "end"} & tokens:
            mapping.setdefault("lease_expiration_date", index)
        elif {"recovery", "recoveries", "lease type", "expense type"} & {key, *tokens}:
            mapping.setdefault("recovery_structure", index)
        elif "escalat" in key or "rent step" in key:
            mapping.setdefault("escalation_terms", index)
        elif "deposit" in tokens:
            mapping.setdefault("security_deposit", index)
        elif {"concession", "concessions", "free rent"} & {key, *tokens}:
            mapping.setdefault("concessions", index)
        elif {"arrears", "delinquent", "delinquency"} & tokens:
            mapping.setdefault("arrears", index)
    return mapping


def _mapping_is_usable(mapping: dict[str, int]) -> bool:
    has_identity = "suite" in mapping or "tenant_name" in mapping
    has_economics = bool({
        "base_rent_monthly", "base_rent_annual", "rentable_area",
        "lease_expiration_date",
    } & mapping.keys())
    return has_identity and has_economics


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


def _build_rows(
    *,
    tenant_id,
    deal_id,
    document_id,
    headers,
    source_rows,
    mapping,
    source_locator,
) -> list[RentRollEntryRow]:
    result: list[RentRollEntryRow] = []
    for position, source_row in enumerate(source_rows, start=1):
        raw = {
            str(headers[i]): source_row[i] if i < len(source_row) else ""
            for i in range(len(headers))
        }
        suite = _cell(source_row, mapping.get("suite"))
        tenant_name = _cell(source_row, mapping.get("tenant_name"))
        if not suite and not tenant_name and not any(str(value).strip() for value in source_row):
            continue
        if _is_non_tenancy_row(suite, tenant_name):
            continue
        status = _occupancy_status(
            _cell(source_row, mapping.get("occupancy_status")), tenant_name,
        )
        monthly = _decimal_cell(source_row, mapping.get("base_rent_monthly"))
        annual = _decimal_cell(source_row, mapping.get("base_rent_annual"))
        derived = False
        if monthly is None and annual is not None:
            monthly = annual / Decimal("12")
            derived = True
        elif annual is None and monthly is not None:
            annual = monthly * Decimal("12")
            derived = True
        area_header = (
            headers[mapping["rentable_area"]]
            if "rentable_area" in mapping else ""
        )
        record_key = _record_key(position, suite, tenant_name, status)
        result.append(RentRollEntryRow(
            tenant_id=tenant_id,
            deal_id=deal_id,
            deal_document_id=document_id,
            record_key=record_key,
            suite=suite or None,
            tenant_name=tenant_name or None,
            guarantor_name=_cell(source_row, mapping.get("guarantor_name")) or None,
            occupancy_status=status,
            rentable_area=_decimal_cell(source_row, mapping.get("rentable_area")),
            area_unit=_area_unit(area_header),
            lease_commencement_date=_date_cell(
                source_row, mapping.get("lease_commencement_date"),
            ),
            rent_commencement_date=_date_cell(
                source_row, mapping.get("rent_commencement_date"),
            ),
            lease_expiration_date=_date_cell(
                source_row, mapping.get("lease_expiration_date"),
            ),
            base_rent_monthly=monthly,
            base_rent_annual=annual,
            market_rent_monthly=_decimal_cell(
                source_row, mapping.get("market_rent_monthly"),
            ),
            recovery_structure=_recovery_structure(
                _cell(source_row, mapping.get("recovery_structure")),
            ),
            escalation_terms={
                "raw": _cell(source_row, mapping.get("escalation_terms")),
            } if "escalation_terms" in mapping else {},
            security_deposit=_decimal_cell(source_row, mapping.get("security_deposit")),
            concessions=_decimal_cell(source_row, mapping.get("concessions")),
            arrears=_decimal_cell(source_row, mapping.get("arrears")),
            source_locator={**source_locator, "normalized_row": position},
            raw_values=raw,
            confidence=0.88 if derived else 0.94,
        ))
    return result


def _is_non_tenancy_row(suite: str, tenant_name: str) -> bool:
    """Identify schedule furniture that must never become a tenancy.

    CRE rent rolls commonly place totals, notes and preparation metadata below
    the actual schedule. They can carry area or text in mapped columns, so an
    ordinary non-empty-row check admits them as tenants and then manufactures
    false lease-reconciliation exceptions. Only explicit schedule labels are
    excluded here; genuine tenant names containing words such as "Total" are
    unaffected unless the whole mapped identity is itself the footer label.
    """
    footer_label = re.compile(
        r"^(?:grand\s+)?totals?\s*:?$|^notes?\s*:?$|^source\s*:?$|"
        r"^prepared(?:\s+by)?\s*:?$|^summary\s*:?$",
        re.IGNORECASE,
    )
    return bool(footer_label.fullmatch(suite.strip()) or footer_label.fullmatch(tenant_name.strip()))


def _build_total_variances(*, document, currency, totals_checks) -> list[DealVarianceRow]:
    variances: list[DealVarianceRow] = []
    for check in totals_checks:
        if check.get("ties", True):
            continue
        stated = Decimal(str(check.get("stated") or 0))
        computed = Decimal(str(check.get("computed") or 0))
        difference = computed - stated
        difference_percent = (
            abs(difference) / abs(stated) * Decimal("100")
            if stated else None
        )
        variances.append(DealVarianceRow(
            tenant_id=document.tenant_id,
            deal_id=document.deal_id,
            source_document_id=document.id,
            category="rent_roll_total_mismatch",
            canonical_key=_header_key(str(check.get("column") or "total")),
            left_label="Stated rent-roll total",
            right_label="Recomputed rent-roll total",
            left_value={"amount": str(stated), "column": check.get("column")},
            right_value={"amount": str(computed), "column": check.get("column")},
            difference_amount=difference,
            difference_percent=difference_percent,
            financial_impact=abs(difference),
            currency=currency,
            materiality=(
                "material"
                if difference_percent is not None and difference_percent >= Decimal("5")
                else "review"
            ),
            status="open",
        ))
    return variances


def _cell(row: list, index: int | None) -> str:
    if index is None or index >= len(row):
        return ""
    return str(row[index] or "").strip()


def _decimal_cell(row: list, index: int | None) -> Decimal | None:
    value = parse_number(_cell(row, index))
    return Decimal(str(value)) if value is not None else None


def _date_cell(row: list, index: int | None) -> date | None:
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


def _occupancy_status(raw_status: str, tenant_name: str) -> str:
    value = f"{raw_status} {tenant_name}".lower()
    if "signed" in value and ("future" in value or "not commenced" in value):
        return "signed_not_commenced"
    if "holdover" in value or "month to month" in value:
        return "holdover"
    if "model" in value or "employee" in value:
        return "model"
    if "down" in value or "offline" in value:
        return "down"
    if "vacant" in value or "vacancy" in value or not tenant_name:
        return "vacant"
    return "occupied"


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
    if value in {"net", "double net", "single net"}:
        return "net"
    if "gross" in value:
        return "gross"
    return "other"


def _area_unit(header: str) -> str | None:
    value = header.lower()
    if any(token in value for token in ("sqm", "m2", "m²")):
        return "sqm"
    if any(token in value for token in ("sqft", "sq ft", "sf", "rsf")):
        return "sqft"
    return None


def _record_key(position: int, suite: str, tenant_name: str, status: str) -> str:
    identity = "-".join(part for part in (suite, tenant_name, status) if part)
    slug = re.sub(r"[^a-z0-9]+", "-", identity.lower()).strip("-")[:120]
    return f"row-{position:04d}-{slug or 'record'}"


def _header_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()
