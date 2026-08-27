"""Admit Property-surveillance metrics only from authoritative Deal evidence."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select

from cyrenza.models import ExtractedFieldRow, ExtractedFieldSourceRow

SURVEILLANCE_SECTIONS = frozenset({
    "actual_metrics",
    "budget_metrics",
    "business_plan_metrics",
    "operating_statement",
    "rent_roll_summary",
    "debt_snapshot",
    "valuation_snapshot",
    "capex_snapshot",
})
_PATH_PART = re.compile(r"^[a-z][a-z0-9_]{0,79}$")
_METRIC_ALIASES: dict[str, frozenset[str]] = {
    "net_operating_income": frozenset({
        "net_operating_income", "normalized_noi", "period_noi", "noi",
    }),
    "operating_expenses": frozenset({
        "operating_expenses", "total_operating_expenses", "opex",
    }),
    "occupancy": frozenset({
        "occupancy", "occupancy_rate", "occupied_percentage",
    }),
    "dscr": frozenset({"dscr", "debt_service_coverage_ratio"}),
    "debt_yield": frozenset({"debt_yield"}),
    "ltv": frozenset({"ltv", "loan_to_value"}),
    "ltc": frozenset({"ltc", "loan_to_cost"}),
}


class SurveillanceEvidenceError(ValueError):
    pass


async def build_surveillance_metrics(
    session,
    *,
    tenant_id: str,
    deal_id: str,
    property_id: str,
    metric_bindings: dict[str, str],
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    if not metric_bindings:
        raise SurveillanceEvidenceError("metric_bindings are required")
    normalized: dict[str, str] = {}
    for raw_path, raw_field_id in metric_bindings.items():
        path = str(raw_path).strip()
        field_id = str(raw_field_id).strip()
        parts = path.split(".")
        if (
            len(parts) < 2
            or parts[0] not in SURVEILLANCE_SECTIONS
            or any(not _PATH_PART.fullmatch(part) for part in parts)
        ):
            raise SurveillanceEvidenceError(f"Unsupported surveillance metric path: {path}")
        if not field_id:
            raise SurveillanceEvidenceError(f"Missing evidence field for {path}")
        normalized[path] = field_id
    field_ids = list(dict.fromkeys(normalized.values()))
    rows = list((await session.scalars(select(ExtractedFieldRow).where(
        ExtractedFieldRow.id.in_(field_ids),
        ExtractedFieldRow.tenant_id == tenant_id,
        ExtractedFieldRow.deal_id == deal_id,
        ExtractedFieldRow.is_current.is_(True),
        ExtractedFieldRow.review_status.in_(["approved", "system_validated"]),
    ))).all())
    fields = {row.id: row for row in rows}
    if len(fields) != len(field_ids):
        raise SurveillanceEvidenceError(
            "Every surveillance metric must bind to current admitted evidence"
        )
    for path, field_id in normalized.items():
        row = fields[field_id]
        if row.scope_type == "property" and row.scope_id not in {None, property_id}:
            raise SurveillanceEvidenceError(
                "A surveillance field belongs to a different Property"
            )
        if not _canonical_matches_path(path, row.canonical_key):
            raise SurveillanceEvidenceError(
                f"Evidence field {row.canonical_key} does not match metric {path}"
            )
    source_rows = list((await session.scalars(select(ExtractedFieldSourceRow).where(
        ExtractedFieldSourceRow.extracted_field_id.in_(field_ids),
        ExtractedFieldSourceRow.tenant_id == tenant_id,
        ExtractedFieldSourceRow.deal_id == deal_id,
    ))).all())
    sources: dict[str, list[ExtractedFieldSourceRow]] = {
        field_id: [] for field_id in field_ids
    }
    for row in source_rows:
        sources.setdefault(row.extracted_field_id, []).append(row)
    if any(not items for items in sources.values()):
        raise SurveillanceEvidenceError(
            "Every surveillance metric must retain an exact source location"
        )
    if any(
        not any(_has_exact_locator(source) for source in items)
        for items in sources.values()
    ):
        raise SurveillanceEvidenceError(
            "Every surveillance metric must retain a page, region or spreadsheet-cell locator"
        )

    payload: dict[str, Any] = {
        section: {} for section in SURVEILLANCE_SECTIONS
    }
    source_links: dict[str, Any] = {}
    for path, field_id in normalized.items():
        field = fields[field_id]
        _set_path(payload, path, field.value)
        source_links[path] = {
            "field_id": field.id,
            "canonical_key": field.canonical_key,
            "review_status": field.review_status,
            "sources": [
                {
                    "source_id": source.id,
                    "deal_document_id": source.deal_document_id,
                    "page_number": source.page_number,
                    "sheet_name": source.sheet_name,
                    "table_name": source.table_name,
                    "cell_range": source.cell_range,
                    "row_label": source.row_label,
                    "bounding_box": source.bounding_box,
                    "quoted_text": source.quoted_text,
                    "source_hash": source.source_hash,
                }
                for source in sources[field_id]
            ],
        }
    if not payload["actual_metrics"]:
        raise SurveillanceEvidenceError(
            "At least one actual_metrics binding is required"
        )
    return payload, source_links


def _set_path(payload: dict[str, Any], path: str, value: Any) -> None:
    parts = path.split(".")
    current = payload[parts[0]]
    for part in parts[1:-1]:
        existing = current.get(part)
        if existing is None:
            existing = {}
            current[part] = existing
        if not isinstance(existing, dict):
            raise SurveillanceEvidenceError(f"Conflicting metric path: {path}")
        current = existing
    current[parts[-1]] = value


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


def _canonical_matches_path(path: str, canonical_key: str) -> bool:
    metric = path.rsplit(".", 1)[-1]
    canonical = re.sub(r"[^a-z0-9]+", "_", canonical_key.lower()).strip("_")
    aliases = _METRIC_ALIASES.get(metric, frozenset({metric}))
    return any(
        canonical == alias
        or canonical.endswith("_" + alias)
        or f"_{alias}_" in f"_{canonical}_"
        for alias in aliases
    )


__all__ = [
    "SURVEILLANCE_SECTIONS", "SurveillanceEvidenceError",
    "build_surveillance_metrics",
]
