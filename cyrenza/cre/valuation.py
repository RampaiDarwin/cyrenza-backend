"""Deterministic, evidence-governed CRE valuation analysis."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select

from cyrenza.cre.professional_work import attach_component, transition_professional_work
from cyrenza.models import (
    DealRow,
    DealValuationRunRow,
    ExtractedFieldRow,
    ExtractedFieldSourceRow,
    ProfessionalWorkRow,
)
from cyrenza.security.deal_access import require_deal_actor
from cyrenza.security.derived_access import require_analysis_evidence_access

MONEY_QUANTUM = Decimal("0.01")
METHODS = frozenset({"direct_capitalization", "discounted_cash_flow", "comparables"})


class ValuationInputError(ValueError):
    """Valuation inputs are not safe to execute."""


@dataclass(frozen=True)
class ValuationExecution:
    run: DealValuationRunRow


async def review_governed_valuation(
    session,
    *,
    deal: DealRow,
    run: DealValuationRunRow,
    user_id: str,
    review_status: str,
    note: str | None,
) -> DealValuationRunRow:
    """Apply authenticated professional judgment to a completed valuation."""

    auth = await require_deal_actor(session=session, deal=deal, user_id=user_id)
    await require_analysis_evidence_access(run=run, auth=auth, session=session)
    if run.deal_id != deal.id or run.tenant_id != deal.tenant_id:
        raise ValuationInputError("Valuation run does not belong to the active Deal")
    if run.status != "completed":
        raise ValuationInputError("Only completed valuation runs may be reviewed")
    if run.review_status != "pending":
        raise ValuationInputError("Valuation run has already been reviewed")
    if review_status not in {"approved", "rejected"}:
        raise ValuationInputError("Review status must be approved or rejected")
    if review_status == "rejected" and len((note or "").strip()) < 10:
        raise ValuationInputError(
            "A rejected valuation requires a review note of at least 10 characters"
        )
    if not run.source_snapshot or not run.method_results or not run.conclusion:
        raise ValuationInputError(
            "A valuation cannot be reviewed without sources, method results and a conclusion"
        )
    run.review_status = review_status
    run.review_note = (note or "").strip() or None
    run.reviewed_by_user_id = user_id
    run.reviewed_at = datetime.now(UTC)

    # A reviewed valuation is one component of Work. It cannot complete or
    # accept the assignment that contains it.
    await session.commit()
    await session.refresh(run)
    return run


async def execute_governed_valuation(
    session,
    *,
    deal: DealRow,
    work: ProfessionalWorkRow,
    user_id: str,
    valuation_date: date,
    currency: str,
    requested: dict[str, Any],
    available_market_evidence: dict[str, dict[str, Any]],
) -> ValuationExecution:
    auth = await require_deal_actor(session=session, deal=deal, user_id=user_id)
    if work.tenant_id != deal.tenant_id or work.deal_context_id != deal.id:
        raise ValuationInputError("Professional work does not belong to the active Deal")
    if work.status in {"completed", "cancelled"}:
        raise ValuationInputError("Closed professional work cannot receive valuation analysis")
    methods = list(dict.fromkeys(requested.get("methods") or []))
    if not methods or any(method not in METHODS for method in methods):
        raise ValuationInputError("At least one supported valuation method is required")
    currency = currency.strip().upper()
    if len(currency) != 3:
        raise ValuationInputError("currency must be a three-letter code")

    field_ids = _requested_field_ids(requested)
    fields, sources = await _load_admitted_fields(
        session, deal=deal, field_ids=field_ids, currency=currency,
    )
    market_refs = _requested_market_refs(requested)
    missing_refs = sorted(set(market_refs) - set(available_market_evidence))
    if missing_refs:
        raise ValuationInputError(
            "Market evidence was not retrieved in this governed execution: "
            + ", ".join(missing_refs)
        )
    market_evidence = [available_market_evidence[ref] for ref in market_refs]
    results: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    if "direct_capitalization" in methods:
        payload = dict(requested.get("direct_capitalization") or {})
        noi = _field_decimal(fields, str(payload.get("noi_field_id") or ""))
        cap_rate = _rate(payload.get("cap_rate"), "cap_rate")
        basis = str(payload.get("cap_rate_basis") or "").strip()
        if not basis:
            raise ValuationInputError("Direct capitalization requires a cap_rate_basis")
        value = (noi / cap_rate).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)
        results.append({
            "method": "direct_capitalization",
            "indicated_value": str(value),
            "currency": currency,
            "calculation": {
                "normalized_noi": str(noi),
                "cap_rate": str(cap_rate),
                "formula": "normalized_noi / cap_rate",
            },
            "assumption_basis": basis,
            "market_reference_ids": list(payload.get("market_reference_ids") or []),
        })

    if "discounted_cash_flow" in methods:
        payload = dict(requested.get("discounted_cash_flow") or {})
        cash_flow_ids = [str(item) for item in payload.get("cash_flow_field_ids") or []]
        if not cash_flow_ids:
            raise ValuationInputError("DCF requires admitted annual cash-flow fields")
        cash_flows = [_field_decimal(fields, item) for item in cash_flow_ids]
        terminal_noi = _field_decimal(
            fields, str(payload.get("terminal_noi_field_id") or "")
        )
        discount_rate = _rate(payload.get("discount_rate"), "discount_rate")
        terminal_cap_rate = _rate(payload.get("terminal_cap_rate"), "terminal_cap_rate")
        sale_cost_rate = _rate(
            payload.get("sale_cost_rate", "0"), "sale_cost_rate", allow_zero=True,
        )
        pv_cash_flows = sum(
            cash_flow / ((Decimal("1") + discount_rate) ** year)
            for year, cash_flow in enumerate(cash_flows, start=1)
        )
        terminal_value = (terminal_noi / terminal_cap_rate) * (
            Decimal("1") - sale_cost_rate
        )
        pv_terminal = terminal_value / (
            (Decimal("1") + discount_rate) ** len(cash_flows)
        )
        value = (pv_cash_flows + pv_terminal).quantize(
            MONEY_QUANTUM, rounding=ROUND_HALF_UP,
        )
        results.append({
            "method": "discounted_cash_flow",
            "indicated_value": str(value),
            "currency": currency,
            "calculation": {
                "annual_cash_flows": [str(item) for item in cash_flows],
                "terminal_noi": str(terminal_noi),
                "discount_rate": str(discount_rate),
                "terminal_cap_rate": str(terminal_cap_rate),
                "sale_cost_rate": str(sale_cost_rate),
                "present_value_cash_flows": str(pv_cash_flows.quantize(MONEY_QUANTUM)),
                "present_value_terminal": str(pv_terminal.quantize(MONEY_QUANTUM)),
            },
            "assumption_basis": str(payload.get("assumption_basis") or "").strip(),
            "market_reference_ids": list(payload.get("market_reference_ids") or []),
        })

    if "comparables" in methods:
        payload = dict(requested.get("comparables") or {})
        comparable_rows = list(payload.get("observations") or [])
        if len(comparable_rows) < 2:
            raise ValuationInputError("Comparable valuation requires at least two observations")
        weighted = Decimal("0")
        total_weight = Decimal("0")
        normalized: list[dict[str, Any]] = []
        for item in comparable_rows:
            reference_id = str(item.get("market_reference_id") or "")
            if reference_id not in available_market_evidence:
                raise ValuationInputError(f"Unverified comparable reference: {reference_id}")
            indicated_value = _decimal(item.get("indicated_value"), "indicated_value")
            weight = _decimal(item.get("weight", "1"), "weight")
            if weight <= 0:
                raise ValuationInputError("Comparable weights must be positive")
            weighted += indicated_value * weight
            total_weight += weight
            normalized.append({
                "market_reference_id": reference_id,
                "indicated_value": str(indicated_value),
                "weight": str(weight),
                "adjustment_basis": str(item.get("adjustment_basis") or "").strip(),
            })
        value = (weighted / total_weight).quantize(
            MONEY_QUANTUM, rounding=ROUND_HALF_UP,
        )
        results.append({
            "method": "comparables",
            "indicated_value": str(value),
            "currency": currency,
            "observations": normalized,
        })

    method_weights = dict(requested.get("method_weights") or {})
    weighted_total = Decimal("0")
    weight_total = Decimal("0")
    for result in results:
        method = str(result["method"])
        weight = _decimal(method_weights.get(method, "1"), f"weight for {method}")
        if weight <= 0:
            raise ValuationInputError("Method weights must be positive")
        weighted_total += Decimal(str(result["indicated_value"])) * weight
        weight_total += weight
        result["reconciliation_weight"] = str(weight)
    concluded = (weighted_total / weight_total).quantize(
        MONEY_QUANTUM, rounding=ROUND_HALF_UP,
    )
    if not market_evidence:
        warnings.append({
            "code": "no_retrieved_market_evidence",
            "detail": "The valuation uses explicit assumptions without retrieved market observations.",
        })

    source_snapshot = {
        "deal_id": deal.id,
        "field_ids": sorted(fields),
        "fields": [
            _field_snapshot(fields[field_id], sources[field_id])
            for field_id in sorted(fields)
        ],
        "market_reference_ids": market_refs,
        "valuation_date": valuation_date.isoformat(),
    }
    from types import SimpleNamespace

    await require_analysis_evidence_access(run=SimpleNamespace(
        tenant_id=deal.tenant_id, workspace_id=deal.workspace_id, deal_id=deal.id,
        professional_work_id=work.id, source_snapshot=source_snapshot, market_evidence=market_evidence,
    ), auth=auth, session=session)
    assumptions = {
        key: requested.get(key)
        for key in (
            "direct_capitalization", "discounted_cash_flow", "comparables",
            "method_weights",
        )
        if key in requested
    }
    hash_payload = {
        "source_snapshot": source_snapshot,
        "assumptions": assumptions,
        "methods": methods,
        "currency": currency,
    }
    input_hash = hashlib.sha256(
        json.dumps(hash_payload, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    authority_work_id = work.id
    if not authority_work_id:
        raise ValuationInputError(
            "Professional Work authority is unavailable for this Deal assignment"
        )
    existing = await session.scalar(select(DealValuationRunRow).where(
        DealValuationRunRow.professional_work_id == authority_work_id,
        DealValuationRunRow.input_hash == input_hash,
    ))
    if existing is not None:
        return ValuationExecution(run=existing)
    run = DealValuationRunRow(
        tenant_id=deal.tenant_id,
        workspace_id=deal.workspace_id,
        deal_id=deal.id,
        professional_work_id=authority_work_id,
        status="completed",
        review_status="pending",
        valuation_date=valuation_date,
        currency=currency,
        methods=methods,
        source_snapshot=source_snapshot,
        assumptions=assumptions,
        market_evidence=market_evidence,
        method_results=results,
        conclusion={
            "reconciled_value": str(concluded),
            "currency": currency,
            "method_count": len(results),
        },
        warnings=warnings,
        input_hash=input_hash,
        created_by_user_id=user_id,
        completed_at=datetime.now(UTC),
    )
    session.add(run)
    await session.flush()
    await attach_component(
        session,
        work=work,
        component_type="valuation_run",
        component_id=run.id,
        role="primary",
        user_id=user_id,
    )
    if work.status != "in_progress":
        await transition_professional_work(
            session,
            work=work,
            deal=deal,
            user_id=user_id,
            status="in_progress",
            change_summary="Governed valuation analysis completed for review",
        )
    await session.commit()
    return ValuationExecution(run=run)


def _requested_field_ids(requested: dict[str, Any]) -> list[str]:
    ids: list[str] = []
    direct = dict(requested.get("direct_capitalization") or {})
    if direct.get("noi_field_id"):
        ids.append(str(direct["noi_field_id"]))
    dcf = dict(requested.get("discounted_cash_flow") or {})
    ids.extend(str(item) for item in dcf.get("cash_flow_field_ids") or [])
    if dcf.get("terminal_noi_field_id"):
        ids.append(str(dcf["terminal_noi_field_id"]))
    return list(dict.fromkeys(ids))


def _requested_market_refs(requested: dict[str, Any]) -> list[str]:
    refs: list[str] = []
    for key in ("direct_capitalization", "discounted_cash_flow"):
        refs.extend(
            str(item)
            for item in (requested.get(key) or {}).get("market_reference_ids") or []
        )
    refs.extend(
        str(item.get("market_reference_id") or "")
        for item in (requested.get("comparables") or {}).get("observations") or []
    )
    return [item for item in dict.fromkeys(refs) if item]


async def _load_admitted_fields(session, *, deal, field_ids, currency):
    if not field_ids:
        return {}, {}
    rows = list((await session.scalars(select(ExtractedFieldRow).where(
        ExtractedFieldRow.id.in_(field_ids),
        ExtractedFieldRow.deal_id == deal.id,
        ExtractedFieldRow.tenant_id == deal.tenant_id,
        ExtractedFieldRow.is_current.is_(True),
        ExtractedFieldRow.review_status.in_(["approved", "system_validated"]),
    ))).all())
    if len(rows) != len(set(field_ids)):
        raise ValuationInputError("Every valuation fact must be current admitted evidence")
    fields = {row.id: row for row in rows}
    for row in rows:
        if row.currency and row.currency.upper() != currency:
            raise ValuationInputError("Valuation facts must use the run currency")
    source_rows = list((await session.scalars(select(ExtractedFieldSourceRow).where(
        ExtractedFieldSourceRow.extracted_field_id.in_(field_ids),
        ExtractedFieldSourceRow.tenant_id == deal.tenant_id,
        ExtractedFieldSourceRow.deal_id == deal.id,
    ))).all())
    sources: dict[str, list[ExtractedFieldSourceRow]] = {
        field_id: [] for field_id in field_ids
    }
    for row in source_rows:
        sources.setdefault(row.extracted_field_id, []).append(row)
    if any(not items for items in sources.values()):
        raise ValuationInputError("Every valuation fact must retain exact source locations")
    if any(
        not any(_has_exact_locator(source) for source in items)
        for items in sources.values()
    ):
        raise ValuationInputError(
            "Every valuation fact must retain a page, region or spreadsheet-cell locator"
        )
    return fields, sources


def _has_exact_locator(source: ExtractedFieldSourceRow) -> bool:
    return bool(
        source.page_number is not None
        or source.bounding_box
        or source.quoted_text
        or (
            source.sheet_name
            and (source.cell_range or source.table_name or source.row_label)
        )
    )


def _field_decimal(fields, field_id):
    if not field_id or field_id not in fields:
        raise ValuationInputError("A required admitted valuation field is missing")
    value = fields[field_id].value
    if isinstance(value, dict):
        value = value.get("value")
    return _decimal(value, fields[field_id].canonical_key)


def _decimal(value, label):
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValuationInputError(f"{label} must be numeric") from exc
    if not result.is_finite():
        raise ValuationInputError(f"{label} must be finite")
    return result


def _rate(value, label, *, allow_zero=False):
    result = _decimal(value, label)
    if result < 0 or result >= 1 or (not allow_zero and result == 0):
        raise ValuationInputError(f"{label} must be a decimal fraction between 0 and 1")
    return result


def _field_snapshot(field, sources):
    return {
        "field_id": field.id,
        "canonical_key": field.canonical_key,
        "value": field.value,
        "unit": field.unit,
        "currency": field.currency,
        "effective_date": field.effective_date,
        "review_status": field.review_status,
        "sources": [
            {
                "source_id": row.id,
                "deal_document_id": row.deal_document_id,
                "page_number": row.page_number,
                "bounding_box": row.bounding_box,
                "quoted_text": row.quoted_text,
                "sheet_name": row.sheet_name,
                "table_name": row.table_name,
                "cell_range": row.cell_range,
                "row_label": row.row_label,
                "source_hash": row.source_hash,
            }
            for row in sources
        ],
    }


__all__ = [
    "METHODS", "ValuationExecution", "ValuationInputError",
    "execute_governed_valuation", "review_governed_valuation",
]
