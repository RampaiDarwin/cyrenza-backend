"""Deterministic CSV/XLSX T-12 ingestion and initial rent-roll tie-out."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

import structlog
from sqlalchemy import select

from cyrenza.cre.document_production import (
    build_extraction_coverage,
    record_extraction_result,
    select_active_mapping,
)
from cyrenza.cre.reconciliation import refresh_open_variances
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
    OperatingStatementLineRow,
    PropertyRow,
    RentRollEntryRow,
    VaultFileRow,
)
from cyrenza.tools.vault.table_normalizer import parse_number

logger = structlog.get_logger(__name__)

_MONTH_RE = re.compile(
    r"^(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec|\d{4}[-/]\d{1,2}|\d{1,2}[-/]\d{4})",
    re.I,
)
_TOTAL_TOKENS = {
    "total", "annual", "year", "t12", "ttm", "trailing 12",
    "trailing twelve", "ytd", "amount", "actual",
}


@dataclass(frozen=True)
class OperatingStatementIngestionResult:
    status: str
    row_count: int = 0
    variance_count: int = 0
    error: str | None = None


async def ingest_operating_statement_document(
    deal_document_id: str,
    *,
    session_factory=None,
) -> OperatingStatementIngestionResult:
    if session_factory is None:
        from cyrenza.db import get_worker_session_factory
        session_factory = get_worker_session_factory()
    try:
        return await _ingest(deal_document_id, session_factory=session_factory)
    # rationale: background ingestion records parser, storage, and DB failures on the source document
    except Exception as exc:
        logger.exception(
            "cre_operating_statement_ingestion_failed",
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
                        extractor="operating_statement",
                        status="failed",
                        error=str(exc)[:500],
                    )
                    await session.commit()
        # rationale: failure-status persistence is best-effort and must preserve the ingestion error
        except Exception:
            pass
        return OperatingStatementIngestionResult(
            status="failed", error=str(exc)[:500],
        )


async def _ingest(deal_document_id: str, *, session_factory):
    async with session_factory() as session:
        document = await session.get(DealDocumentRow, deal_document_id)
        if document is None or document.document_kind != "operating_statement":
            return OperatingStatementIngestionResult(
                status="failed", error="Operating-statement deal document not found",
            )
        file_row = await session.get(VaultFileRow, document.vault_file_id)
        deal = await session.get(DealRow, document.deal_id)
        property_row = (
            await session.get(PropertyRow, deal.property_id)
            if deal and deal.property_id else None
        )
        if file_row is None or deal is None:
            return OperatingStatementIngestionResult(
                status="failed", error="Deal or Vault source not found",
            )
        source_allowed, security_state = source_security_gate(file_row)
        if not source_allowed:
            document.extraction_status = security_state
            await session.commit()
            return OperatingStatementIngestionResult(
                status=security_state,
                error="Vault source has not passed security scanning",
            )
        if file_row.document_type not in SUPPORTED_CRE_TABLE_TYPES:
            document.extraction_status = "requires_advanced"
            await session.commit()
            return OperatingStatementIngestionResult(status="requires_advanced")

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
                "Required T-12 columns were not recognized"
                if candidates
                else "No reviewable operating-statement table was found"
            )
            document.extraction_status = "needs_mapping"
            metadata = dict(document.metadata_ or {})
            metadata["cre_extraction_error"] = error
            document.metadata_ = metadata
            await record_extraction_result(
                session,
                document=document,
                extractor="operating_statement",
                status="needs_mapping",
                error=error,
            )
            await session.commit()
            return OperatingStatementIngestionResult(
                status="needs_mapping",
                error=error,
            )

        if not table_candidate_is_complete(table):
            source_coverage = table_candidate_coverage(table)
            error = (
                "Operating-statement source coverage is incomplete; no "
                "partial rows were admitted"
            )
            document.extraction_status = "requires_advanced"
            metadata = dict(document.metadata_ or {})
            metadata["cre_extraction_error"] = error
            metadata["cre_source_coverage"] = source_coverage
            document.metadata_ = metadata
            await record_extraction_result(
                session,
                document=document,
                extractor="operating_statement",
                status="partial",
                coverage={"operating_statement": {
                    **source_coverage,
                    "required_target_field_coverage": 0.0,
                    "row_yield": 0.0,
                    "output_row_count": 0,
                }},
                error=error,
            )
            await session.commit()
            return OperatingStatementIngestionResult(
                status="requires_advanced", error=error,
            )

        headers, source_rows, header_row = _statement_grid(table)
        layout = governed[1] if governed else _statement_layout(headers)
        mapping_row = governed[2] if governed else None
        source_mapping = (
            governed[3]
            if governed else _source_mapping_from_layout(headers, layout)
        )
        if layout["line_item"] is None or not (layout["months"] or layout["total"] is not None):
            document.extraction_status = "needs_mapping"
            metadata = dict(document.metadata_ or {})
            metadata["cre_extraction_error"] = "Required T-12 columns were not recognized"
            metadata["cre_statement_headers"] = headers
            document.metadata_ = metadata
            await record_extraction_result(
                session,
                document=document,
                extractor="operating_statement",
                status="needs_mapping",
                error="Required T-12 columns were not recognized",
            )
            await session.commit()
            return OperatingStatementIngestionResult(
                status="needs_mapping",
                error="Required T-12 columns were not recognized",
            )

        period_end = document.as_of_date
        period_start = period_end - timedelta(days=364) if period_end else None
        rows, total_checks = _build_statement_rows(
            tenant_id=document.tenant_id,
            deal_id=document.deal_id,
            document_id=document.id,
            currency=deal.currency,
            headers=headers,
            source_rows=source_rows,
            layout=layout,
            source_locator=table_source_locator(table),
            period_start=period_start,
            period_end=period_end,
        )
        if not rows:
            raise RuntimeError("No operating-statement lines remained after normalization")
        for row in rows:
            apply_core_row_validation(row, "operating_statement")

        await replace_table_rows(
            session,
            tenant_id=document.tenant_id,
            deal_id=document.deal_id,
            document=document,
            table_name="operating_statement",
            rows=rows,
        )
        generated_variances = _total_variances(document, deal.currency, total_checks)
        rent_variance = await _rent_roll_variance(
            session, document=document, currency=deal.currency, statement_rows=rows,
        )
        if rent_variance is not None:
            generated_variances.append(rent_variance)
        variances = await refresh_open_variances(
            session,
            tenant_id=document.tenant_id,
            deal_id=document.deal_id,
            source_document_id=document.id,
            categories={
                "operating_statement_total_mismatch",
                "rent_roll_vs_operating_statement",
            },
            generated=generated_variances,
        )
        metadata = dict(document.metadata_ or {})
        metadata.update({
            "cre_statement_header_row": header_row,
            "cre_statement_layout": layout,
            "cre_header_mapping_source": "firm" if mapping_row else "system",
            "cre_header_mapping_id": mapping_row.id if mapping_row else None,
            "cre_statement_total_checks": total_checks,
            "cre_row_count": len(rows),
            "cre_extraction_quality": dict(table.get("quality") or {}),
        })
        metadata.pop("cre_extraction_error", None)
        document.metadata_ = metadata
        document.extraction_status = "extracted"
        coverage = build_extraction_coverage(
            table_name="operating_statement",
            headers=headers,
            source_rows=source_rows,
            source_mapping=source_mapping,
            output_rows=rows,
            mapping=mapping_row,
        )
        await record_extraction_result(
            session,
            document=document,
            extractor="operating_statement",
            status="extracted",
            coverage={"operating_statement": coverage},
        )
        await session.commit()
        return OperatingStatementIngestionResult(
            status="extracted",
            row_count=len(rows),
            variance_count=len(variances),
        )


def _statement_grid(table: dict) -> tuple[list[str], list[list], int]:
    grid = [list(table.get("headers") or []), *list(table.get("rows") or [])]
    scan = grid[:15]
    scores = [_statement_header_score(row) for row in scan]
    header_index = max(range(len(scores)), key=scores.__getitem__) if scores else 0
    if not scores or scores[header_index] < 2:
        header_index = 0
    headers = [str(value or "").strip() for value in grid[header_index]]
    width = len(headers)
    rows = [
        list(row[:width]) + [""] * max(0, width - len(row))
        for row in grid[header_index + 1:]
    ]
    return headers, rows, header_index


def _statement_header_score(row: list) -> int:
    values = [_header_key(str(value or "")) for value in row]
    month_hits = sum(1 for value in values if _MONTH_RE.match(value))
    label_hits = sum(
        1 for value in values
        if value in {
            "account", "account name", "description", "item", "line item", "category",
        }
    )
    total_hits = sum(1 for value in values if any(token in value for token in _TOTAL_TOKENS))
    return month_hits + label_hits * 2 + total_hits


def _statement_layout(headers: list[str]) -> dict:
    normalized = [_header_key(header) for header in headers]
    months = [index for index, value in enumerate(normalized) if _MONTH_RE.match(value)]
    total = next((
        index for index, value in enumerate(normalized)
        if any(token == value or token in value for token in _TOTAL_TOKENS)
    ), None)
    line_item = next((
        index for index, value in enumerate(normalized)
        if value in {
            "account", "account name", "description", "item", "line item", "category",
        }
    ), None)
    if line_item is None:
        excluded = set(months)
        if total is not None:
            excluded.add(total)
        line_item = next((i for i in range(len(headers)) if i not in excluded), None)
    return {"line_item": line_item, "months": months, "total": total}


def _source_mapping_from_layout(headers: list[str], layout: dict) -> dict[str, str]:
    result = {}
    if layout["line_item"] is not None:
        result[str(headers[layout["line_item"]] or "").strip()] = "line_item"
    if layout["total"] is not None:
        result[str(headers[layout["total"]] or "").strip()] = "total"
    for index in layout["months"]:
        result[str(headers[index] or "").strip()] = "month"
    return result


async def _select_governed_table(
    session, *, candidates, document, deal, property_row,
):
    ranked = []
    for candidate in candidates:
        headers, rows, _header_row = _statement_grid(candidate)
        selected = await select_active_mapping(
            session,
            document=document,
            deal=deal,
            property_row=property_row,
            table_name="operating_statement",
            headers=headers,
        )
        if selected is None:
            continue
        mapping_row, source_mapping = selected
        header_indexes = {
            str(header or "").strip(): index for index, header in enumerate(headers)
        }
        line_items = [
            header_indexes[source] for source, target in source_mapping.items()
            if target == "line_item" and source in header_indexes
        ]
        totals = [
            header_indexes[source] for source, target in source_mapping.items()
            if target == "total" and source in header_indexes
        ]
        months = [
            header_indexes[source] for source, target in source_mapping.items()
            if target == "month" and source in header_indexes
        ]
        layout = {
            "line_item": line_items[0] if line_items else None,
            "months": months,
            "total": totals[0] if totals else None,
        }
        if layout["line_item"] is not None and (months or totals):
            ranked.append((len(source_mapping), len(rows), candidate, layout, mapping_row, source_mapping))
    if not ranked:
        return None
    _score, _rows, candidate, layout, mapping_row, source_mapping = max(
        ranked, key=lambda item: (item[0], item[1]),
    )
    return candidate, layout, mapping_row, source_mapping


def _select_table(candidates: list[dict]) -> dict | None:
    ranked = []
    for candidate in candidates:
        headers, rows, _ = _statement_grid(candidate)
        layout = _statement_layout(headers)
        if layout["line_item"] is None or not (
            layout["months"] or layout["total"] is not None
        ):
            continue
        ranked.append((
            len(layout["months"]) + int(layout["total"] is not None),
            len(rows),
            candidate,
        ))
    return max(ranked, key=lambda item: (item[0], item[1]))[2] if ranked else None


def _build_statement_rows(
    *, tenant_id, deal_id, document_id, currency, headers, source_rows, layout,
    source_locator, period_start, period_end,
) -> tuple[list[OperatingStatementLineRow], list[dict]]:
    result: list[OperatingStatementLineRow] = []
    total_checks: list[dict] = []
    section = ""
    for position, source_row in enumerate(source_rows, start=1):
        line_item = _cell(source_row, layout["line_item"])
        month_values = [
            _decimal_cell(source_row, index) for index in layout["months"]
        ]
        numeric_months = [value for value in month_values if value is not None]
        stated_total = _decimal_cell(source_row, layout["total"])
        if line_item and not numeric_months and stated_total is None:
            section = _section(line_item, section)
            continue
        if not line_item or (not numeric_months and stated_total is None):
            continue
        computed_total = sum(numeric_months, Decimal("0")) if numeric_months else None
        amount = stated_total if stated_total is not None else computed_total
        if amount is None:
            continue
        category = _category(line_item, section)
        is_expense = _is_expense_category(category)
        normalized_amount = abs(amount) if is_expense else amount
        normalization_reason = None
        if is_expense and amount < 0:
            normalization_reason = "Expense sign normalized to positive outflow"
        if stated_total is not None and computed_total is not None:
            base = abs(stated_total) or Decimal("1")
            delta = computed_total - stated_total
            total_checks.append({
                "line_item": line_item,
                "stated": str(stated_total),
                "computed": str(computed_total),
                "difference": str(delta),
                "ties": abs(delta) / base <= Decimal("0.005"),
            })
        raw = {
            str(headers[index]): source_row[index] if index < len(source_row) else ""
            for index in range(len(headers))
        }
        monthly = {
            str(headers[index]): str(value)
            for index, value in zip(layout["months"], month_values, strict=True)
            if value is not None
        }
        raw["_monthly_values"] = monthly
        result.append(OperatingStatementLineRow(
            tenant_id=tenant_id,
            deal_id=deal_id,
            deal_document_id=document_id,
            record_key=_record_key(position, line_item),
            statement_basis="actual",
            period_start=period_start,
            period_end=period_end,
            line_item=line_item,
            normalized_category=category,
            amount=amount,
            currency=currency,
            is_recurring=category not in {"capital_expenditure", "debt_service"},
            normalization_adjustment=(normalized_amount - amount) if normalized_amount != amount else None,
            normalized_amount=normalized_amount,
            normalization_reason=normalization_reason,
            source_locator={**source_locator, "normalized_row": position},
            raw_values=raw,
            confidence=0.94 if stated_total is not None else 0.90,
        ))
    return result, total_checks


def _category(line_item: str, section: str) -> str:
    value = _header_key(line_item)
    checks = (
        (("net operating income", "noi"), "net_operating_income"),
        (("effective gross income", "egi"), "effective_gross_income"),
        (("gross potential rent", "gross potential rental"), "gross_potential_rent"),
        (("vacancy", "vacancy loss"), "vacancy_loss"),
        (("concession", "free rent"), "concessions"),
        (("bad debt", "credit loss"), "bad_debt"),
        (("base rent", "rental income", "rent income", "net rental"), "rental_income"),
        (("recoveries", "expense recovery", "operating cost recovery"), "recoveries"),
        (("parking",), "parking_income"),
        (("other income",), "other_income"),
        (("total revenue", "total income"), "total_revenue"),
        (("municipal rates", "property tax", "real estate tax", "rates and taxes"), "property_tax"),
        (("insurance",), "insurance"),
        (("utilities", "electricity", "water", "sewer"), "utilities"),
        (("repairs", "maintenance"), "repairs_maintenance"),
        (("management fee", "property management"), "property_management"),
        (("payroll", "salaries", "wages"), "payroll"),
        (("security",), "security"),
        (("cleaning", "janitorial"), "cleaning"),
        (("landscaping",), "landscaping"),
        (("administrative", "admin expense"), "administrative"),
        (("reserve",), "reserves"),
        (("total operating expense", "total expenses"), "total_operating_expenses"),
        (("capital expenditure", "capex", "tenant improvement"), "capital_expenditure"),
        (("debt service", "interest expense"), "debt_service"),
    )
    for needles, category in checks:
        if any(needle == value or needle in value for needle in needles):
            return category
    return "other_operating_expense" if section == "expense" else "other_income"


async def _rent_roll_variance(session, *, document, currency, statement_rows):
    rent_actual = sum(
        (
            row.normalized_amount if row.normalized_amount is not None else row.amount
            for row in statement_rows if row.normalized_category == "rental_income"
        ),
        Decimal("0"),
    )
    rent_roll_rows = list((await session.scalars(
        select(RentRollEntryRow).where(
            RentRollEntryRow.tenant_id == document.tenant_id,
            RentRollEntryRow.deal_id == document.deal_id,
            RentRollEntryRow.occupancy_status.in_({"occupied", "holdover"}),
        )
    )).all())
    scheduled = sum((row.base_rent_annual or Decimal("0") for row in rent_roll_rows), Decimal("0"))
    if not scheduled or not rent_actual:
        return None
    difference = scheduled - rent_actual
    pct = abs(difference) / abs(rent_actual) * Decimal("100")
    if pct < Decimal("0.5"):
        return None
    return DealVarianceRow(
        tenant_id=document.tenant_id,
        deal_id=document.deal_id,
        source_document_id=document.id,
        category="rent_roll_vs_operating_statement",
        canonical_key="annual_rental_income",
        left_label="Annualized scheduled rent roll",
        right_label="T-12 collected rental income",
        left_value={"amount": str(scheduled)},
        right_value={"amount": str(rent_actual)},
        difference_amount=difference,
        difference_percent=pct,
        financial_impact=abs(difference),
        currency=currency,
        materiality="material" if pct >= Decimal("8") else "review",
        status="open",
    )


def _total_variances(document, currency, checks):
    variances = []
    for check in checks:
        if check["ties"]:
            continue
        stated = Decimal(check["stated"])
        computed = Decimal(check["computed"])
        difference = computed - stated
        pct = abs(difference) / (abs(stated) or Decimal("1")) * Decimal("100")
        variances.append(DealVarianceRow(
            tenant_id=document.tenant_id,
            deal_id=document.deal_id,
            source_document_id=document.id,
            category="operating_statement_total_mismatch",
            canonical_key=_header_key(check["line_item"]),
            left_label="Stated operating-statement total",
            right_label="Recomputed monthly total",
            left_value={"amount": str(stated), "line_item": check["line_item"]},
            right_value={"amount": str(computed), "line_item": check["line_item"]},
            difference_amount=difference,
            difference_percent=pct,
            financial_impact=abs(difference),
            currency=currency,
            materiality="material" if pct >= Decimal("5") else "review",
            status="open",
        ))
    return variances


def _section(line_item: str, current: str) -> str:
    value = _header_key(line_item)
    if "income" in value or "revenue" in value:
        return "income"
    if "expense" in value or "opex" in value:
        return "expense"
    return current


def _is_expense_category(category: str) -> bool:
    return category in {
        "property_tax", "insurance", "utilities", "repairs_maintenance",
        "property_management", "payroll", "security", "cleaning", "landscaping",
        "administrative", "reserves", "total_operating_expenses",
        "other_operating_expense", "capital_expenditure", "debt_service",
    }


def _cell(row, index):
    if index is None or index >= len(row):
        return ""
    return str(row[index] or "").strip()


def _decimal_cell(row, index):
    value = parse_number(_cell(row, index))
    return Decimal(str(value)) if value is not None else None


def _record_key(position: int, line_item: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", line_item.lower()).strip("-")[:120]
    return f"line-{position:04d}-{slug or 'record'}"


def _header_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()
