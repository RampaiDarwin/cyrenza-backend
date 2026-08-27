"""Typed contracts for transaction- and asset-native CRE Review tables."""
from __future__ import annotations

from copy import deepcopy
from datetime import date
from decimal import Decimal
from typing import Any


def _column(
    key: str, label: str, *, kind: str = "text", editable: bool = True,
    required: bool = False,
) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "kind": kind,
        "editable": editable,
        "required": required,
    }


_TABLES: dict[str, dict[str, Any]] = {
    "debt-terms": {
        "label": "Debt terms",
        "required_for_analysis": True,
        "deal_types": {"refinance", "debt_placement", "workout"},
        "document_kinds": {
            "loan_agreement", "loan_statement", "lender_term_sheet",
            "modification_proposal",
        },
        "columns": [
            _column("facility", "Facility", required=True),
            _column("lender", "Lender"),
            _column("loan_amount", "Loan amount", kind="money", required=True),
            _column("interest_rate", "Rate", kind="percent"),
            _column("amortisation_years", "Amortisation", kind="years"),
            _column("interest_only_months", "Interest only", kind="months"),
            _column("loan_term_years", "Loan term", kind="years"),
            _column("maturity_date", "Maturity", kind="date"),
            _column("max_ltv", "Maximum LTV", kind="percent"),
            _column("min_dscr", "Minimum DSCR", kind="ratio"),
            _column("min_debt_yield", "Minimum debt yield", kind="percent"),
            _column("origination_fee_rate", "Origination fee", kind="percent"),
            _column("exit_fee_rate", "Exit fee", kind="percent"),
            _column("legal_fees", "Legal fees", kind="money"),
            _column("reserves", "Required reserves", kind="money"),
            _column("prepayment", "Prepayment"),
            _column("recourse", "Recourse"),
            _column("certainty", "Execution certainty"),
            _column("execution_days", "Execution time", kind="days"),
            _column("status", "Status"),
        ],
    },
    "development-budget": {
        "label": "Development budget",
        "required_for_analysis": True,
        "deal_types": {"development"},
        "document_kinds": {"construction_budget"},
        "columns": [
            _column("category", "Category", required=True),
            _column("line_item", "Line item", required=True),
            _column("original_budget", "Original budget", kind="money"),
            _column("approved_changes", "Approved changes", kind="money"),
            _column("revised_budget", "Revised budget", kind="money", required=True),
            _column("committed", "Committed", kind="money"),
            _column("paid_to_date", "Paid to date", kind="money"),
            _column("cost_to_complete", "Cost to complete", kind="money"),
            _column("forecast_final_cost", "Forecast final cost", kind="money"),
            _column("variance", "Variance", kind="money"),
        ],
    },
    "development-programme": {
        "label": "Programme",
        "deal_types": {"development"},
        "document_kinds": {"development_programme"},
        "columns": [
            _column("milestone", "Milestone", required=True),
            _column("planned_date", "Planned", kind="date"),
            _column("forecast_date", "Forecast", kind="date"),
            _column("actual_date", "Actual", kind="date"),
            _column("days_variance", "Variance", kind="days"),
            _column("status", "Status", required=True),
        ],
    },
    "draw-schedule": {
        "label": "Draws",
        "deal_types": {"development"},
        "document_kinds": {"draw_report"},
        "columns": [
            _column("draw_number", "Draw", required=True),
            _column("period_end", "Period", kind="date"),
            _column("requested", "Requested", kind="money"),
            _column("approved", "Approved", kind="money"),
            _column("funded", "Funded", kind="money"),
            _column("retention", "Retention", kind="money"),
            _column("remaining_commitment", "Remaining commitment", kind="money"),
            _column("status", "Status"),
        ],
    },
    "development-absorption": {
        "label": "Leasing and absorption",
        "deal_types": {"development"},
        "document_kinds": {"leasing_report", "rent_roll"},
        "columns": [
            _column("phase", "Phase"),
            _column("product", "Product", required=True),
            _column("inventory", "Inventory", kind="number"),
            _column("committed", "Committed", kind="number"),
            _column("available", "Available", kind="number"),
            _column("monthly_absorption", "Monthly absorption", kind="number"),
            _column("target_stabilisation_date", "Stabilisation", kind="date"),
        ],
    },
    "lease-proposals": {
        "label": "Lease proposals",
        "required_for_analysis": True,
        "deal_types": {"lease_transaction"},
        "document_kinds": {
            "lease_proposal", "heads_of_terms", "lease", "broker_correspondence",
        },
        "columns": [
            _column("tenant", "Tenant", required=True),
            _column("space", "Space"),
            _column("rentable_area", "Area", kind="area", required=True),
            _column("term_months", "Term", kind="months", required=True),
            _column("base_rent_monthly", "Starting rent", kind="money", required=True),
            _column("annual_escalation_rate", "Escalation", kind="percent"),
            _column("free_rent_months", "Free rent", kind="months"),
            _column("tenant_improvement_allowance", "TI allowance", kind="money"),
            _column("tenant_improvement_cost", "Tenant improvement cost", kind="money"),
            _column("leasing_commission", "Commission", kind="money"),
            _column("recovery_income_monthly", "Monthly recoveries", kind="money"),
            _column("landlord_operating_cost_monthly", "Landlord operating cost", kind="money"),
            _column("tenant_operating_cost_monthly", "Tenant operating cost", kind="money"),
            _column("tenant_upfront_costs", "Tenant upfront costs", kind="money"),
            _column("proposal_status", "Status"),
        ],
    },
    "disposition-bids": {
        "label": "Bids",
        "deal_types": {"disposition"},
        "document_kinds": {"sale_bids", "broker_correspondence"},
        "columns": [
            _column("bidder", "Bidder", required=True),
            _column("round", "Round", kind="number"),
            _column("gross_price", "Gross price", kind="money", required=True),
            _column("deposit", "Deposit", kind="money"),
            _column("financing_condition", "Financing condition", kind="boolean"),
            _column("diligence_days", "Diligence", kind="days"),
            _column("target_close_date", "Close", kind="date"),
            _column("adjustments", "Adjustments", kind="money"),
            _column("net_price", "Net price", kind="money"),
            _column("certainty", "Certainty"),
        ],
    },
    "workout-covenants": {
        "label": "Covenants",
        "deal_types": {"refinance", "debt_placement", "workout"},
        "document_kinds": {
            "loan_agreement", "covenant_compliance", "default_notice",
        },
        "columns": [
            _column("covenant", "Covenant", required=True),
            _column("threshold", "Threshold", kind="ratio"),
            _column("actual", "Actual", kind="ratio"),
            _column("headroom", "Headroom", kind="ratio"),
            _column("measurement_date", "Measurement date", kind="date"),
            _column("status", "Status", required=True),
            _column("cure_deadline", "Cure deadline", kind="date"),
        ],
    },
    "workout-remedies": {
        "label": "Remedies",
        "deal_types": {"workout"},
        "document_kinds": {
            "modification_proposal", "borrower_financials",
        },
        "columns": [
            _column("strategy", "Strategy", required=True),
            _column("gross_recovery", "Gross recovery", kind="money"),
            _column("costs", "Costs", kind="money"),
            _column("time_to_recovery_months", "Time to recovery", kind="months"),
            _column("net_recovery", "Net recovery", kind="money"),
            _column("recovery_rate", "Recovery rate", kind="percent"),
            _column("loss_severity", "Loss severity", kind="percent"),
            _column("execution_risk", "Execution risk"),
        ],
    },
    "asset-performance": {
        "label": "Asset performance",
        "deal_types": {"asset_review"},
        "document_kinds": {"operating_metrics", "operating_statement"},
        "columns": [
            _column("metric", "Metric", required=True),
            _column("period", "Period", required=True),
            _column("budget", "Budget", kind="money"),
            _column("actual", "Actual", kind="money"),
            _column("variance", "Variance", kind="money"),
            _column("forecast", "Forecast", kind="money"),
            _column("prior_period", "Prior period", kind="money"),
        ],
    },
    "capital-plan": {
        "label": "Capital plan",
        "deal_types": {"asset_review"},
        "document_kinds": {
            "capital_plan", "property_condition", "construction_budget",
        },
        "columns": [
            _column("project", "Project", required=True),
            _column("category", "Category"),
            _column("approved_budget", "Approved budget", kind="money"),
            _column("committed", "Committed", kind="money"),
            _column("spent", "Spent", kind="money"),
            _column("forecast_final_cost", "Forecast final cost", kind="money"),
            _column("completion_date", "Completion", kind="date"),
            _column("status", "Status"),
        ],
    },
    "multifamily-unit-mix": {
        "label": "Unit mix",
        "asset_classes": {"multifamily"},
        "document_kinds": {"unit_mix", "rent_roll"},
        "columns": [
            _column("unit_type", "Unit type", required=True),
            _column("units", "Units", kind="number", required=True),
            _column("occupied_units", "Occupied", kind="number"),
            _column("average_in_place_rent", "In-place rent", kind="money"),
            _column("average_market_rent", "Market rent", kind="money"),
            _column("concessions", "Concessions", kind="money"),
            _column("arrears", "Arrears", kind="money"),
        ],
    },
    "hospitality-performance": {
        "label": "Hotel performance",
        "asset_classes": {"hospitality"},
        "document_kinds": {"operating_metrics", "operating_statement"},
        "columns": [
            _column("period", "Period", required=True),
            _column("available_room_nights", "Available room nights", kind="number"),
            _column("occupied_room_nights", "Occupied room nights", kind="number"),
            _column("occupancy", "Occupancy", kind="percent"),
            _column("adr", "ADR", kind="money"),
            _column("revpar", "RevPAR", kind="money"),
            _column("total_revenue", "Total revenue", kind="money"),
            _column("gop", "GOP", kind="money"),
            _column("noi", "NOI", kind="money"),
        ],
    },
    "storage-performance": {
        "label": "Storage performance",
        "asset_classes": {"self_storage"},
        "document_kinds": {"operating_metrics", "rent_roll"},
        "columns": [
            _column("unit_type", "Unit type", required=True),
            _column("units", "Units", kind="number"),
            _column("occupied_units", "Occupied", kind="number"),
            _column("physical_occupancy", "Physical occupancy", kind="percent"),
            _column("economic_occupancy", "Economic occupancy", kind="percent"),
            _column("in_place_rate", "In-place rate", kind="money"),
            _column("street_rate", "Street rate", kind="money"),
            _column("delinquency", "Delinquency", kind="money"),
        ],
    },
    "data-centre-capacity": {
        "label": "Capacity and contracts",
        "asset_classes": {"data_center"},
        "document_kinds": {"operating_metrics", "rent_roll", "lease"},
        "columns": [
            _column("capacity_block", "Capacity block", required=True),
            _column("customer", "Customer"),
            _column("contracted_kw", "Contracted kW", kind="number"),
            _column("available_kw", "Available kW", kind="number"),
            _column("utilisation", "Utilisation", kind="percent"),
            _column("monthly_revenue", "Monthly revenue", kind="money"),
            _column("power_cost_monthly", "Power cost", kind="money"),
            _column("contract_expiry", "Contract expiry", kind="date"),
        ],
    },
}


def native_table_names() -> tuple[str, ...]:
    return tuple(_TABLES)


def has_native_table_for_document(document_kind: str) -> bool:
    return any(
        document_kind in definition["document_kinds"]
        for definition in _TABLES.values()
    )


def native_tables_for_document(
    document_kind: str, *, deal_type: str, asset_class: str | None,
) -> tuple[str, ...]:
    return tuple(
        table_name for table_name, definition in _TABLES.items()
        if document_kind in definition["document_kinds"]
        and table_applies(
            table_name, deal_type=deal_type, asset_class=asset_class,
        )
    )


def native_table_definition(table_name: str) -> dict[str, Any]:
    try:
        return deepcopy(_TABLES[table_name])
    except KeyError as exc:
        raise ValueError(f"Unsupported CRE Review table: {table_name}") from exc


def native_table_view(table_name: str) -> dict[str, Any]:
    definition = native_table_definition(table_name)
    return {
        "id": table_name,
        "label": definition["label"],
        "kind": "table",
        "required_for_analysis": bool(
            definition.get("required_for_analysis", False)
        ),
        "columns": [
            *definition["columns"],
            _column("review_status", "Review", editable=False),
        ],
    }


def table_applies(
    table_name: str, *, deal_type: str, asset_class: str | None,
) -> bool:
    definition = _TABLES[table_name]
    deal_types = definition.get("deal_types")
    asset_classes = definition.get("asset_classes")
    return bool(
        (not deal_types or deal_type in deal_types)
        and (not asset_classes or asset_class in asset_classes)
    )


def validate_native_values(
    table_name: str, values: dict[str, Any], *, partial: bool = False,
) -> dict[str, Any]:
    definition = _TABLES[table_name]
    columns = {column["key"]: column for column in definition["columns"]}
    unknown = set(values) - set(columns)
    if unknown:
        raise ValueError(
            f"Unsupported {table_name} field(s): {', '.join(sorted(unknown))}"
        )
    if not partial:
        missing = {
            key for key, column in columns.items()
            if column["required"] and values.get(key) in {None, ""}
        }
        if missing:
            raise ValueError(
                f"Required {table_name} field(s) missing: {', '.join(sorted(missing))}"
            )
    normalized: dict[str, Any] = {}
    for key, value in values.items():
        if value is None:
            normalized[key] = None
            continue
        normalized[key] = _validate_value(key, columns[key]["kind"], value)
    return normalized


def _validate_value(key: str, kind: str, value: Any) -> Any:
    if kind in {"money", "percent", "ratio", "area", "number"}:
        if isinstance(value, bool):
            raise ValueError(f"{key} must be numeric")
        try:
            number = Decimal(str(value))
        except (ValueError, TypeError, ArithmeticError) as exc:
            raise ValueError(f"{key} must be numeric") from exc
        return float(number)
    if kind in {"months", "years", "days"}:
        if isinstance(value, bool):
            raise ValueError(f"{key} must be an integer")
        try:
            integer = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{key} must be an integer") from exc
        if integer < 0:
            raise ValueError(f"{key} cannot be negative")
        return integer
    if kind == "boolean":
        if not isinstance(value, bool):
            raise ValueError(f"{key} must be true or false")
        return value
    if kind == "date":
        if isinstance(value, date):
            return value.isoformat()
        try:
            return date.fromisoformat(str(value)).isoformat()
        except ValueError as exc:
            raise ValueError(f"{key} must be an ISO date") from exc
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} must be text")
    return value.strip()


__all__ = [
    "has_native_table_for_document",
    "native_table_definition",
    "native_table_names",
    "native_tables_for_document",
    "native_table_view",
    "table_applies",
    "validate_native_values",
]
