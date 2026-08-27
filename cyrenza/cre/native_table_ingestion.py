"""Deterministic ingestion for transaction- and asset-native Review tables."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import structlog

from cyrenza.cre.document_production import (
    build_extraction_coverage,
    record_extraction_result,
    select_active_mapping,
)
from cyrenza.cre.native_review_tables import (
    native_table_definition,
    native_tables_for_document,
)
from cyrenza.cre.native_tables import replace_native_rows
from cyrenza.cre.source_tables import (
    SUPPORTED_CRE_TABLE_TYPES,
    read_cre_table_candidates,
    source_security_gate,
    table_candidate_coverage,
    table_candidate_is_complete,
    table_source_locator,
)
from cyrenza.models import (
    DealDocumentRow,
    DealRow,
    PropertyRow,
    VaultFileRow,
)
from cyrenza.tools.vault.table_normalizer import parse_number

logger = structlog.get_logger(__name__)
_CORE_REVIEW_DOCUMENT_KINDS = frozenset({
    "rent_roll", "operating_statement", "lease", "lease_amendment",
})


@dataclass(frozen=True)
class NativeTableIngestionResult:
    status: str
    tables: dict[str, int]
    error: str | None = None


_HEADER_ALIASES = {
    "facility": {"facility", "loan", "tranche", "facility name"},
    "lender": {"lender", "bank", "provider"},
    "loan_amount": {"loan amount", "commitment", "principal", "balance"},
    "interest_rate": {"interest rate", "rate", "coupon", "all in rate"},
    "amortisation_years": {"amortisation", "amortization", "amort years"},
    "interest_only_months": {"interest only", "io months", "i o months"},
    "maturity_date": {"maturity", "maturity date"},
    "max_ltv": {"max ltv", "maximum ltv", "ltv"},
    "min_dscr": {"min dscr", "minimum dscr", "dscr"},
    "min_debt_yield": {"min debt yield", "minimum debt yield", "debt yield"},
    "category": {"category", "cost category", "cost code"},
    "line_item": {"line item", "description", "cost item"},
    "original_budget": {"original budget", "initial budget"},
    "approved_changes": {"approved changes", "change orders", "variations"},
    "revised_budget": {"revised budget", "current budget", "budget"},
    "committed": {"committed", "commitments"},
    "paid_to_date": {"paid to date", "spent to date", "actual to date"},
    "cost_to_complete": {"cost to complete", "etc", "remaining cost"},
    "forecast_final_cost": {"forecast final cost", "eac", "forecast cost"},
    "variance": {"variance", "budget variance"},
    "milestone": {"milestone", "activity", "programme item", "schedule item"},
    "planned_date": {"planned date", "baseline date"},
    "forecast_date": {"forecast date", "current forecast"},
    "actual_date": {"actual date", "completed date"},
    "days_variance": {"days variance", "delay days", "variance days"},
    "draw_number": {"draw number", "draw", "application number"},
    "period_end": {"period end", "period", "as of date"},
    "requested": {"requested", "draw requested"},
    "approved": {"approved", "draw approved"},
    "funded": {"funded", "paid", "draw funded"},
    "retention": {"retention", "retainage"},
    "remaining_commitment": {"remaining commitment", "undrawn"},
    "phase": {"phase", "stage"},
    "product": {"product", "unit type", "space type"},
    "inventory": {"inventory", "total units", "total area"},
    "available": {"available", "available units", "available area"},
    "monthly_absorption": {"monthly absorption", "absorption"},
    "target_stabilisation_date": {
        "target stabilisation date", "target stabilization date", "stabilisation",
    },
    "tenant": {"tenant", "tenant name", "counterparty"},
    "space": {"space", "suite", "unit", "premises"},
    "rentable_area": {"rentable area", "area", "leased area", "gla"},
    "term_months": {"term months", "lease term", "term"},
    "base_rent_monthly": {
        "base rent monthly", "monthly base rent", "starting rent", "base rent",
    },
    "annual_escalation_rate": {"annual escalation", "escalation", "rent growth"},
    "free_rent_months": {"free rent months", "free rent", "rent free"},
    "tenant_improvement_allowance": {
        "tenant improvement allowance", "ti allowance", "tenant improvements",
    },
    "leasing_commission": {"leasing commission", "commission", "lc"},
    "proposal_status": {"proposal status", "status"},
    "bidder": {"bidder", "buyer", "purchaser"},
    "round": {"round", "bid round"},
    "gross_price": {"gross price", "bid price", "purchase price", "price"},
    "deposit": {"deposit", "earnest money"},
    "financing_condition": {"financing condition", "financing contingency"},
    "diligence_days": {"diligence days", "due diligence period", "dd days"},
    "target_close_date": {"target close date", "closing date", "close"},
    "adjustments": {"adjustments", "price adjustments"},
    "net_price": {"net price", "net bid"},
    "certainty": {"certainty", "execution certainty"},
    "covenant": {"covenant", "test", "covenant name"},
    "threshold": {"threshold", "requirement", "minimum", "maximum"},
    "actual": {"actual", "current", "result"},
    "headroom": {"headroom", "cushion"},
    "measurement_date": {"measurement date", "test date", "as of date"},
    "cure_deadline": {"cure deadline", "cure date"},
    "strategy": {"strategy", "remedy", "option"},
    "gross_recovery": {"gross recovery", "gross proceeds"},
    "costs": {"costs", "enforcement costs", "resolution costs"},
    "time_to_recovery_months": {"time to recovery", "recovery months"},
    "net_recovery": {"net recovery", "net proceeds"},
    "recovery_rate": {"recovery rate", "recovery percent"},
    "loss_severity": {"loss severity", "loss rate"},
    "execution_risk": {"execution risk", "risk"},
    "metric": {"metric", "kpi", "measure"},
    "period": {"period", "month", "quarter", "year"},
    "budget": {"budget", "plan"},
    "forecast": {"forecast", "latest forecast"},
    "prior_period": {"prior period", "prior year", "previous"},
    "project": {"project", "capex project", "work item"},
    "approved_budget": {"approved budget", "project budget"},
    "spent": {"spent", "paid to date", "actual"},
    "completion_date": {"completion date", "forecast completion"},
    "unit_type": {"unit type", "type", "unit mix"},
    "units": {"units", "total units", "count"},
    "occupied_units": {"occupied units", "occupied"},
    "average_in_place_rent": {"average in place rent", "in place rent"},
    "average_market_rent": {"average market rent", "market rent"},
    "concessions": {"concessions", "rent concessions"},
    "arrears": {"arrears", "delinquency"},
    "available_room_nights": {"available room nights", "available rooms"},
    "occupied_room_nights": {"occupied room nights", "rooms sold"},
    "occupancy": {"occupancy", "occupancy percent"},
    "adr": {"adr", "average daily rate"},
    "revpar": {"revpar", "revenue per available room"},
    "total_revenue": {"total revenue", "revenue"},
    "gop": {"gop", "gross operating profit"},
    "noi": {"noi", "net operating income"},
    "physical_occupancy": {"physical occupancy", "occupied percent"},
    "economic_occupancy": {"economic occupancy"},
    "in_place_rate": {"in place rate", "in place rent"},
    "street_rate": {"street rate", "asking rate"},
    "delinquency": {"delinquency", "arrears"},
    "capacity_block": {"capacity block", "block", "suite"},
    "customer": {"customer", "tenant", "client"},
    "contracted_kw": {"contracted kw", "contracted capacity"},
    "available_kw": {"available kw", "available capacity"},
    "utilisation": {"utilisation", "utilization"},
    "monthly_revenue": {"monthly revenue", "contract revenue"},
    "power_cost_monthly": {"power cost monthly", "monthly power cost"},
    "contract_expiry": {"contract expiry", "expiry date"},
}


async def ingest_native_review_document(
    deal_document_id: str, *, session_factory=None,
) -> NativeTableIngestionResult:
    if session_factory is None:
        from cyrenza.db import get_worker_session_factory
        session_factory = get_worker_session_factory()
    try:
        return await _ingest(deal_document_id, session_factory=session_factory)
    # rationale: background extraction must persist parser, storage, and DB failures on its durable source row
    except Exception as exc:
        logger.exception(
            "cre_native_table_ingestion_failed",
            deal_document_id=deal_document_id,
            error=str(exc),
        )
        try:
            async with session_factory() as session:
                document = await session.get(DealDocumentRow, deal_document_id)
                if document is not None:
                    if document.document_kind not in _CORE_REVIEW_DOCUMENT_KINDS:
                        document.extraction_status = "failed"
                    metadata = dict(document.metadata_ or {})
                    metadata["cre_extraction_error"] = str(exc)[:500]
                    document.metadata_ = metadata
                    await record_extraction_result(
                        session,
                        document=document,
                        extractor="native",
                        status="failed",
                        error=str(exc)[:500],
                    )
                    await session.commit()
        # rationale: failure-state persistence is best effort and must not hide the original ingestion failure
        except Exception:
            pass
        return NativeTableIngestionResult(
            status="failed", tables={}, error=str(exc)[:500],
        )


async def _ingest(deal_document_id: str, *, session_factory) -> NativeTableIngestionResult:
    async with session_factory() as session:
        document = await session.get(DealDocumentRow, deal_document_id)
        if document is None:
            return NativeTableIngestionResult(
                status="failed", tables={}, error="Deal document not found",
            )
        file_row = await session.get(VaultFileRow, document.vault_file_id)
        deal = await session.get(DealRow, document.deal_id)
        property_row = (
            await session.get(PropertyRow, deal.property_id)
            if deal and deal.property_id else None
        )
        if file_row is None or deal is None:
            return NativeTableIngestionResult(
                status="failed", tables={}, error="Deal or Vault source not found",
            )
        table_names = native_tables_for_document(
            document.document_kind,
            deal_type=deal.deal_type,
            asset_class=property_row.asset_class if property_row else None,
        )
        owns_document_status = (
            document.document_kind not in _CORE_REVIEW_DOCUMENT_KINDS
        )
        if not table_names:
            if owns_document_status:
                document.extraction_status = "not_applicable"
                await session.commit()
            return NativeTableIngestionResult(status="not_applicable", tables={})
        allowed, security_state = source_security_gate(file_row)
        if not allowed:
            if owns_document_status:
                document.extraction_status = security_state
                await session.commit()
            return NativeTableIngestionResult(
                status=security_state,
                tables={},
                error="Vault source has not passed security scanning",
            )
        if file_row.document_type not in SUPPORTED_CRE_TABLE_TYPES:
            if owns_document_status:
                document.extraction_status = "requires_advanced"
                await session.commit()
            return NativeTableIngestionResult(
                status="requires_advanced", tables={},
            )
        if owns_document_status:
            document.extraction_status = "processing"
            await session.commit()
        candidates = await read_cre_table_candidates(file_row, max_rows=5000)
        extracted: dict[str, int] = {}
        mappings: dict[str, dict[str, str]] = {}
        mapping_ids: dict[str, str] = {}
        coverage: dict[str, dict[str, Any]] = {}
        partial_tables: list[str] = []
        for table_name in table_names:
            governed = await _select_governed_candidate(
                session,
                table_name=table_name,
                candidates=candidates,
                document=document,
                deal=deal,
                property_row=property_row,
            )
            selected = governed[:2] if governed else _select_candidate(table_name, candidates)
            if selected is None:
                candidate = candidates[0] if candidates else {}
                normalized = candidate.get("normalized") or {}
                headers = list(
                    normalized.get("headers") or candidate.get("headers") or []
                )
                source_rows = list(
                    normalized.get("rows") or candidate.get("rows") or []
                )
                coverage[table_name] = build_extraction_coverage(
                    table_name=table_name,
                    headers=headers,
                    source_rows=source_rows,
                    source_mapping={},
                    output_rows=[],
                    mapping=None,
                )
                continue
            candidate, mapping = selected
            if not table_candidate_is_complete(candidate):
                source_coverage = table_candidate_coverage(candidate)
                coverage[table_name] = {
                    **source_coverage,
                    "required_target_field_coverage": 0.0,
                    "row_yield": 0.0,
                    "output_row_count": 0,
                }
                partial_tables.append(table_name)
                continue
            mapping_row = governed[2] if governed else None
            inputs = _build_inputs(
                table_name=table_name,
                candidate=candidate,
                mapping=mapping,
            )
            if not inputs:
                continue
            rows = await replace_native_rows(
                session,
                deal=deal,
                table_name=table_name,
                document=document,
                inputs=inputs,
                user_id=document.linked_by_user_id or deal.created_by_user_id,
                update_document_status=owns_document_status,
                system_validate=True,
            )
            extracted[table_name] = len(rows)
            mappings[table_name] = mapping
            if mapping_row:
                mapping_ids[table_name] = mapping_row.id
            normalized = candidate.get("normalized") or {}
            headers = list(
                normalized.get("headers") or candidate.get("headers") or []
            )
            source_rows = list(
                normalized.get("rows") or candidate.get("rows") or []
            )
            coverage[table_name] = build_extraction_coverage(
                table_name=table_name,
                headers=headers,
                source_rows=source_rows,
                source_mapping=mapping,
                output_rows=rows,
                mapping=mapping_row,
            )
        metadata = dict(document.metadata_ or {})
        metadata["cre_native_table_mappings"] = mappings
        metadata["cre_native_table_mapping_ids"] = mapping_ids
        metadata["cre_native_table_counts"] = extracted
        if partial_tables:
            if owns_document_status:
                document.extraction_status = "requires_advanced"
            error = (
                "Source coverage is incomplete for: "
                + ", ".join(sorted(partial_tables))
                + "; no partial table rows were admitted"
            )
            metadata["cre_extraction_error"] = error
            metadata["cre_partial_native_tables"] = sorted(partial_tables)
            status = "requires_advanced"
            record_status = "partial"
        elif extracted:
            if owns_document_status:
                document.extraction_status = "extracted"
            metadata.pop("cre_extraction_error", None)
            status = "extracted"
            record_status = status
            error = None
        else:
            if owns_document_status:
                document.extraction_status = "needs_mapping"
            error = "No applicable CRE table headers were recognized"
            metadata["cre_extraction_error"] = error
            status = "needs_mapping"
            record_status = status
        document.metadata_ = metadata
        await record_extraction_result(
            session,
            document=document,
            extractor="native",
            status=record_status,
            coverage=coverage,
            error=error,
        )
        await session.commit()
        return NativeTableIngestionResult(
            status=status, tables=extracted, error=error,
        )


def _select_candidate(
    table_name: str, candidates: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, str]] | None:
    definition = native_table_definition(table_name)
    required = {
        column["key"] for column in definition["columns"] if column["required"]
    }
    best = None
    best_score = -1
    for candidate in candidates:
        normalized = candidate.get("normalized") or {}
        headers = list(normalized.get("headers") or candidate.get("headers") or [])
        mapping = _map_headers(definition, headers)
        mapped = set(mapping.values())
        if not required <= mapped:
            continue
        score = len(mapped)
        if score > best_score:
            best = (candidate, mapping)
            best_score = score
    return best


async def _select_governed_candidate(
    session, *, table_name, candidates, document, deal, property_row,
):
    required = {
        column["key"]
        for column in native_table_definition(table_name)["columns"]
        if column["required"]
    }
    ranked = []
    for candidate in candidates:
        normalized = candidate.get("normalized") or {}
        headers = list(normalized.get("headers") or candidate.get("headers") or [])
        selected = await select_active_mapping(
            session,
            document=document,
            deal=deal,
            property_row=property_row,
            table_name=table_name,
            headers=headers,
        )
        if selected is None:
            continue
        mapping_row, mapping = selected
        if not required <= set(mapping.values()):
            continue
        source_rows = list(normalized.get("rows") or candidate.get("rows") or [])
        ranked.append((len(mapping), len(source_rows), candidate, mapping, mapping_row))
    if not ranked:
        return None
    _score, _rows, candidate, mapping, mapping_row = max(
        ranked, key=lambda item: (item[0], item[1]),
    )
    return candidate, mapping, mapping_row


def _map_headers(definition: dict, headers: list[Any]) -> dict[str, str]:
    columns = {column["key"]: column for column in definition["columns"]}
    mapping: dict[str, str] = {}
    used: set[str] = set()
    for header in headers:
        raw = str(header or "").strip()
        normalized = _normalize(raw)
        matches = []
        for key, column in columns.items():
            aliases = {
                _normalize(key), _normalize(column["label"]),
                *({_normalize(alias) for alias in _HEADER_ALIASES.get(key, set())}),
            }
            if normalized in aliases:
                matches.append((1000 + len(normalized), key))
            else:
                for alias in aliases:
                    if len(alias) >= 4 and alias in normalized:
                        matches.append((len(alias), key))
        if not matches:
            continue
        key = max(matches)[1]
        if key in used:
            continue
        mapping[raw] = key
        used.add(key)
    return mapping


def _build_inputs(
    *, table_name: str, candidate: dict[str, Any], mapping: dict[str, str],
) -> list[dict]:
    definition = native_table_definition(table_name)
    column_kinds = {
        column["key"]: column["kind"] for column in definition["columns"]
    }
    required = [
        column["key"] for column in definition["columns"] if column["required"]
    ]
    normalized = candidate.get("normalized") or {}
    headers = [str(value or "").strip() for value in (
        normalized.get("headers") or candidate.get("headers") or []
    )]
    rows = list(normalized.get("rows") or candidate.get("rows") or [])
    locator = table_source_locator(candidate)
    inputs = []
    used_keys: set[str] = set()
    for row_number, source_row in enumerate(rows, start=2):
        raw = {
            header: source_row[index] if index < len(source_row) else None
            for index, header in enumerate(headers)
        }
        values = {}
        for header, key in mapping.items():
            value = _coerce(raw.get(header), column_kinds[key])
            if value is not None and value != "":
                values[key] = value
        if any(values.get(key) in {None, ""} for key in required):
            continue
        identity = "-".join(str(values[key]) for key in required[:2])
        base_key = _slug(identity) or f"row-{row_number}"
        record_key = base_key
        suffix = 2
        while record_key in used_keys:
            record_key = f"{base_key}-{suffix}"
            suffix += 1
        used_keys.add(record_key)
        inputs.append({
            "record_key": record_key[:160],
            "values": values,
            "source_locator": {**locator, "row": row_number},
            "raw_values": raw,
            "confidence": min(0.99, 0.75 + len(values) / max(1, len(column_kinds)) * 0.2),
        })
    return inputs


def _coerce(value: Any, kind: str) -> Any:
    if value is None or str(value).strip() == "":
        return None
    if kind in {"money", "percent", "ratio", "area", "number"}:
        parsed = parse_number(value)
        if parsed is None:
            return None
        number = Decimal(str(parsed))
        if kind == "percent" and (
            "%" in str(value) or Decimal("1") < abs(number) <= Decimal("100")
        ):
            number /= Decimal("100")
        return float(number)
    if kind in {"months", "years", "days"}:
        parsed = parse_number(value)
        return int(parsed) if parsed is not None else None
    if kind == "boolean":
        normalized = _normalize(value)
        if normalized in {"yes", "true", "y", "1", "conditional"}:
            return True
        if normalized in {"no", "false", "n", "0", "none"}:
            return False
        return None
    if kind == "date":
        if isinstance(value, datetime):
            return value.date().isoformat()
        if isinstance(value, date):
            return value.isoformat()
        text = str(value).strip()
        for pattern in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%b-%Y"):
            try:
                return datetime.strptime(text, pattern).date().isoformat()
            except ValueError:
                continue
        return None
    return str(value).strip()


def _normalize(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


__all__ = [
    "NativeTableIngestionResult",
    "ingest_native_review_document",
]
