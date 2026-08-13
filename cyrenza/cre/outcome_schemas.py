"""Transaction-specific actual-outcome contracts for Firm Intelligence."""
from __future__ import annotations

from copy import deepcopy


def _field(name: str, label: str, kind: str) -> dict:
    return {"name": name, "label": label, "kind": kind}


_SCHEMAS = {
    "acquisition": [
        _field("net_operating_income", "Actual NOI", "money"),
        _field("actual_noi", "Actual NOI", "money"),
        _field("actual_occupancy", "Actual occupancy", "percent"),
        _field("actual_capex", "Actual capital expenditure", "money"),
        _field("gross_sale_proceeds", "Gross sale proceeds", "money"),
        _field("net_sale_proceeds", "Net sale proceeds", "money"),
        _field("realized_levered_irr", "Realized levered IRR", "percent"),
        _field("realized_unlevered_irr", "Realized unlevered IRR", "percent"),
        _field("realized_equity_multiple", "Realized equity multiple", "ratio"),
    ],
    "refinance": [
        _field("actual_noi", "Actual NOI", "money"),
        _field("funded_loan", "Funded loan", "money"),
        _field("all_in_rate", "All-in rate", "percent"),
        _field("actual_ltv", "Actual LTV", "percent"),
        _field("actual_dscr", "Actual DSCR", "ratio"),
        _field("actual_debt_yield", "Actual debt yield", "percent"),
        _field("net_proceeds", "Net proceeds", "money"),
    ],
    "debt_placement": [
        _field("funded_loan", "Funded loan", "money"),
        _field("all_in_rate", "All-in rate", "percent"),
        _field("actual_ltv", "Actual LTV", "percent"),
        _field("actual_dscr", "Actual DSCR", "ratio"),
        _field("actual_debt_yield", "Actual debt yield", "percent"),
        _field("closing_costs", "Closing costs", "money"),
        _field("loss_severity", "Loss severity", "percent"),
    ],
    "development": [
        _field("actual_total_development_cost", "Actual development cost", "money"),
        _field("cost_variance", "Cost variance", "money"),
        _field("completion_delay_months", "Completion delay", "months"),
        _field("lease_up_months", "Lease-up period", "months"),
        _field("actual_stabilized_noi", "Actual stabilized NOI", "money"),
        _field("actual_yield_on_cost", "Actual yield on cost", "percent"),
        _field("realized_development_irr", "Realized development IRR", "percent"),
    ],
    "lease_transaction": [
        _field("actual_commencement_delay_days", "Commencement delay", "days"),
        _field("actual_monthly_base_rent", "Actual monthly base rent", "money"),
        _field("actual_landlord_investment", "Actual landlord investment", "money"),
        _field("actual_tenant_improvement_cost", "Actual TI cost", "money"),
        _field("actual_leasing_commission", "Actual commission", "money"),
        _field("actual_net_effective_rent", "Actual net effective rent", "money"),
        _field("rent_collected", "Rent collected", "money"),
        _field("termination_cost", "Termination cost", "money"),
    ],
    "disposition": [
        _field("gross_sale_price", "Gross sale price", "money"),
        _field("selling_costs", "Selling costs", "money"),
        _field("debt_repayment", "Debt repayment", "money"),
        _field("net_sale_proceeds", "Net sale proceeds", "money"),
        _field("realized_irr", "Realized IRR", "percent"),
        _field("realized_equity_multiple", "Realized equity multiple", "ratio"),
    ],
    "workout": [
        _field("cash_recovery", "Cash recovery", "money"),
        _field("recovery_rate", "Recovery rate", "percent"),
        _field("loss_severity", "Loss severity", "percent"),
        _field("resolution_months", "Resolution period", "months"),
        _field("guarantor_recovery", "Guarantor recovery", "money"),
        _field("enforcement_costs", "Enforcement costs", "money"),
    ],
    "asset_review": [
        _field("actual_noi", "Actual NOI", "money"),
        _field("actual_occupancy", "Actual occupancy", "percent"),
        _field("actual_capex", "Actual capital expenditure", "money"),
        _field("actual_value", "Actual value", "money"),
        _field("return_to_date", "Return to date", "percent"),
        _field("refinance_proceeds", "Refinance proceeds", "money"),
    ],
}


def outcome_schema(deal_type: str) -> dict:
    try:
        fields = deepcopy(_SCHEMAS[deal_type])
    except KeyError as exc:
        raise ValueError(f"Unsupported outcome Deal type: {deal_type}") from exc
    return {"deal_type": deal_type, "fields": fields}


def validate_outcome_metrics(deal_type: str, metrics: dict) -> dict:
    schema = outcome_schema(deal_type)
    allowed = {field["name"] for field in schema["fields"]}
    unknown = set(metrics) - allowed
    if unknown:
        raise ValueError(
            f"Unsupported {deal_type.replace('_', ' ')} outcome metric(s): "
            + ", ".join(sorted(unknown))
        )
    if not metrics:
        raise ValueError("At least one actual outcome metric is required")
    return metrics


__all__ = ["outcome_schema", "validate_outcome_metrics"]
