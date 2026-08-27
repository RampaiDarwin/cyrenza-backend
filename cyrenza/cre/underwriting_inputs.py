"""Authoritative frontend input contracts for deterministic CRE underwriting."""
from __future__ import annotations

from copy import deepcopy

from cyrenza.cre.taxonomy import DEAL_ANALYSIS_TITLES
from cyrenza.cre.transaction_depth import depth_contract

_COMMON_DEBT_FIELDS = [
    {
        "name": "cap_rate", "label": "Capitalisation rate", "kind": "percent",
        "required": True, "default": 0.085,
        "help_text": "Used with reviewed NOI when an explicit property value is not entered.",
    },
    {
        "name": "annual_rate", "label": "Debt rate", "kind": "percent",
        "required": True, "default": 0.11,
        "help_text": "Annual interest rate for debt sizing and debt service.",
    },
    {
        "name": "property_value", "label": "Property value", "kind": "money",
        "required": False,
        "help_text": "Leave blank to derive value from reviewed NOI and the capitalisation rate.",
    },
    {
        "name": "requested_loan_amount", "label": "Requested loan", "kind": "money",
        "required": False,
        "help_text": "Leave blank to use the Deal amount or maximum sized loan.",
    },
    {
        "name": "max_ltv", "label": "Maximum LTV", "kind": "percent",
        "required": False, "default": 0.65,
        "help_text": "Loan-to-value sizing limit.",
    },
    {
        "name": "min_dscr", "label": "Minimum DSCR", "kind": "ratio",
        "required": False, "default": 1.25,
        "help_text": "Minimum debt-service coverage ratio.",
    },
    {
        "name": "min_debt_yield", "label": "Minimum debt yield", "kind": "percent",
        "required": False, "default": 0.10,
        "help_text": "Minimum NOI-to-loan ratio.",
    },
    {
        "name": "amort_years", "label": "Amortisation", "kind": "years",
        "required": False, "default": 25,
        "help_text": "Amortisation period used to calculate annual debt service.",
    },
    {
        "name": "origination_fee_rate", "label": "Origination fee", "kind": "percent",
        "required": False, "default": 0.01,
        "help_text": "Fee deducted from loan proceeds.",
    },
]


_SCHEMAS = {
    "acquisition": {
        "title": "Acquisition underwriting",
        "description": "Price, property cash flow, leverage, hold and exit returns.",
        "fields": [
            {
                "name": "cap_rate", "label": "Going-in capitalisation rate",
                "kind": "percent", "required": True, "default": 0.085,
                "help_text": "Going-in yield on rebuilt NOI.",
            },
            {
                "name": "annual_rate", "label": "Debt rate", "kind": "percent",
                "required": True, "default": 0.115,
                "help_text": "Annual interest rate used for acquisition debt.",
            },
            {
                "name": "max_ltv", "label": "Maximum LTV", "kind": "percent",
                "required": False, "default": 0.60,
                "help_text": "Loan-to-value sizing limit.",
            },
            {
                "name": "hold_years", "label": "Hold period", "kind": "years",
                "required": False, "default": 5,
                "help_text": "Base investment hold period.",
            },
            {
                "name": "exit_cap_rate", "label": "Exit capitalisation rate",
                "kind": "percent", "required": False,
                "help_text": "Leave blank to apply the deterministic engine convention.",
            },
        ],
    },
    "refinance": {
        "title": "Refinance underwriting",
        "description": "Debt sizing, binding constraints, payoff and net refinance proceeds.",
        "fields": [
            *_COMMON_DEBT_FIELDS[:2],
            {
                "name": "current_debt_balance", "label": "Current debt balance",
                "kind": "money", "required": True,
                "help_text": "Debt repaid from the new loan at closing.",
            },
            *_COMMON_DEBT_FIELDS[2:],
            {
                "name": "debt_placement_objective", "label": "Term-selection objective",
                "kind": "choice", "required": False,
                "default": "maximize_net_proceeds",
                "help_text": "Orders reviewed lender terms by net proceeds, all-in cost or execution speed.",
            },
        ],
    },
    "debt_placement": {
        "title": "Debt placement underwriting",
        "description": "Credit sizing across LTV, DSCR and debt-yield constraints.",
        "fields": [
            *deepcopy(_COMMON_DEBT_FIELDS),
            {
                "name": "debt_placement_objective", "label": "Term-selection objective",
                "kind": "choice", "required": False,
                "default": "maximize_net_proceeds",
                "help_text": "Orders reviewed lender terms by net proceeds, all-in cost or execution speed.",
            },
        ],
    },
    "development": {
        "title": DEAL_ANALYSIS_TITLES["development"],
        "description": "Total development cost, yield on cost, development spread and capital stack.",
        "fields": [
            {"name": "land_cost", "label": "Land cost", "kind": "money", "required": True},
            {"name": "hard_costs", "label": "Hard costs", "kind": "money", "required": True},
            {"name": "soft_costs", "label": "Soft costs", "kind": "money", "required": True},
            {"name": "financing_costs", "label": "Financing costs", "kind": "money", "required": False, "default": 0},
            {"name": "contingency_rate", "label": "Contingency", "kind": "percent", "required": False, "default": 0.05},
            {"name": "developer_fee", "label": "Developer fee", "kind": "money", "required": False, "default": 0},
            {"name": "development_paid_to_date", "label": "Development cost paid to date", "kind": "money", "required": False, "default": 0},
            {"name": "stabilized_noi", "label": "Stabilised NOI", "kind": "money", "required": True},
            {"name": "stabilized_cap_rate", "label": "Stabilised capitalisation rate", "kind": "percent", "required": False, "default": 0.07},
            {"name": "construction_ltc", "label": "Construction LTC", "kind": "percent", "required": False, "default": 0.65},
            {"name": "construction_months", "label": "Construction period", "kind": "months", "required": False, "default": 24},
            {"name": "construction_annual_rate", "label": "Construction debt rate", "kind": "percent", "required": False, "default": 0.10},
            {"name": "lease_up_months", "label": "Lease-up period", "kind": "months", "required": False, "default": 12},
            {"name": "initial_occupancy_rate", "label": "Initial occupancy", "kind": "percent", "required": False, "default": 0},
            {"name": "stabilized_occupancy_rate", "label": "Stabilised occupancy", "kind": "percent", "required": False, "default": 0.95},
            {"name": "total_area", "label": "Development area", "kind": "area", "required": False},
        ],
    },
    "lease_transaction": {
        "title": DEAL_ANALYSIS_TITLES["lease_transaction"],
        "description": "Term, rent, concessions, recoveries and landlord investment on one proposed lease.",
        "fields": [
            {"name": "rentable_area", "label": "Leased area", "kind": "area", "required": True},
            {"name": "term_months", "label": "Lease term", "kind": "months", "required": True},
            {"name": "base_rent_monthly", "label": "Starting monthly base rent", "kind": "money", "required": True},
            {"name": "annual_escalation_rate", "label": "Annual escalation", "kind": "percent", "required": False, "default": 0.03},
            {"name": "free_rent_months", "label": "Free-rent period", "kind": "months", "required": False, "default": 0},
            {"name": "recovery_income_monthly", "label": "Monthly recoveries", "kind": "money", "required": False, "default": 0},
            {"name": "landlord_operating_cost_monthly", "label": "Monthly landlord operating cost", "kind": "money", "required": False, "default": 0},
            {"name": "tenant_improvement_allowance", "label": "Tenant-improvement allowance", "kind": "money", "required": False, "default": 0},
            {"name": "leasing_commission", "label": "Leasing commission", "kind": "money", "required": False, "default": 0},
            {"name": "other_landlord_costs", "label": "Other landlord costs", "kind": "money", "required": False, "default": 0},
            {"name": "discount_rate", "label": "Landlord discount rate", "kind": "percent", "required": False, "default": 0.10},
            {"name": "existing_base_rent_monthly", "label": "Existing monthly base rent", "kind": "money", "required": False},
            {"name": "lease_perspective", "label": "Comparison perspective", "kind": "choice", "required": False, "default": "landlord"},
            {"name": "tenant_discount_rate", "label": "Tenant discount rate", "kind": "percent", "required": False, "default": 0.10},
            {"name": "tenant_operating_cost_monthly", "label": "Tenant monthly operating cost", "kind": "money", "required": False, "default": 0},
            {"name": "tenant_upfront_costs", "label": "Tenant upfront costs", "kind": "money", "required": False, "default": 0},
            {"name": "tenant_improvement_cost", "label": "Tenant improvement cost", "kind": "money", "required": False, "default": 0},
        ],
    },
    "disposition": {
        "title": "Disposition underwriting",
        "description": "Sale-price waterfall, transaction costs, debt repayment and net proceeds.",
        "fields": [
            {"name": "sale_price", "label": "Sale price", "kind": "money", "required": True},
            {"name": "sale_cost_rate", "label": "Sale costs", "kind": "percent", "required": False, "default": 0.02},
            {"name": "disposition_capex", "label": "Pre-sale capital expenditure", "kind": "money", "required": False, "default": 0},
            {"name": "taxes_on_sale", "label": "Taxes on sale", "kind": "money", "required": False, "default": 0},
            {"name": "current_debt_balance", "label": "Debt repayment", "kind": "money", "required": True},
            {"name": "adjusted_cost_basis", "label": "Adjusted cost basis", "kind": "money", "required": False},
            {"name": "disposition_objective", "label": "Bid-ordering objective", "kind": "choice", "required": False, "default": "highest_time_adjusted_net"},
            {"name": "sale_process_discount_rate", "label": "Process discount rate", "kind": "percent", "required": False, "default": 0.10},
            {"name": "monthly_carry_cost", "label": "Monthly carrying cost", "kind": "money", "required": False, "default": 0},
            {"name": "initial_equity_invested", "label": "Initial equity invested", "kind": "money", "required": False},
            {"name": "prior_distributions", "label": "Prior distributions", "kind": "money", "required": False, "default": 0},
            {"name": "holding_period_years", "label": "Holding period", "kind": "years", "required": False},
        ],
    },
    "asset_review": {
        "title": "Asset review",
        "description": "Current value, equity position and refinance capacity from actual property performance.",
        "fields": [
            {"name": "cap_rate", "label": "Current capitalisation rate", "kind": "percent", "required": True, "default": 0.085},
            {"name": "property_value", "label": "Current property value", "kind": "money", "required": False},
            {"name": "current_debt_balance", "label": "Current debt balance", "kind": "money", "required": False, "default": 0},
            {"name": "max_ltv", "label": "Refinance LTV", "kind": "percent", "required": False, "default": 0.65},
            {"name": "annual_rate", "label": "Current debt rate", "kind": "percent", "required": False, "default": 0.10},
            {"name": "amort_years", "label": "Current amortisation", "kind": "years", "required": False, "default": 25},
            {"name": "min_dscr", "label": "Minimum refinance DSCR", "kind": "ratio", "required": False, "default": 1.25},
            {"name": "min_debt_yield", "label": "Minimum refinance debt yield", "kind": "percent", "required": False, "default": 0.10},
            {"name": "hold_years", "label": "Hold period", "kind": "years", "required": False, "default": 5},
            {"name": "asset_noi_growth_rate", "label": "NOI growth", "kind": "percent", "required": False, "default": 0.03},
            {"name": "asset_capex_annual", "label": "Annual capital expenditure", "kind": "money", "required": False, "default": 0},
            {"name": "asset_exit_cap_rate", "label": "Exit capitalisation rate", "kind": "percent", "required": False},
            {"name": "asset_sale_cost_rate", "label": "Sale cost rate", "kind": "percent", "required": False, "default": 0.02},
            {"name": "asset_discount_rate", "label": "Discount rate", "kind": "percent", "required": False, "default": 0.10},
        ],
    },
    "workout": {
        "title": DEAL_ANALYSIS_TITLES["workout"],
        "description": "Current credit position, modification economics and enforcement recovery.",
        "fields": [
            {"name": "outstanding_principal", "label": "Outstanding principal", "kind": "money", "required": True},
            {"name": "accrued_interest", "label": "Accrued interest and fees", "kind": "money", "required": False, "default": 0},
            {"name": "collateral_value", "label": "Current collateral value", "kind": "money", "required": True},
            {"name": "current_noi", "label": "Current NOI", "kind": "money", "required": True},
            {"name": "current_annual_debt_service", "label": "Current annual debt service", "kind": "money", "required": True},
            {"name": "modified_annual_rate", "label": "Modified debt rate", "kind": "percent", "required": True},
            {"name": "modified_amort_years", "label": "Modified amortisation", "kind": "years", "required": False, "default": 25},
            {"name": "extension_months", "label": "Extension period", "kind": "months", "required": False, "default": 24},
            {"name": "borrower_cash_contribution", "label": "Borrower cash contribution", "kind": "money", "required": False, "default": 0},
            {"name": "enforcement_cost_rate", "label": "Enforcement cost", "kind": "percent", "required": False, "default": 0.08},
            {"name": "time_to_recovery_months", "label": "Time to enforcement recovery", "kind": "months", "required": False, "default": 18},
            {"name": "recovery_discount_rate", "label": "Recovery discount rate", "kind": "percent", "required": False, "default": 0.12},
            {"name": "guarantor_recovery", "label": "Expected guarantor recovery", "kind": "money", "required": False, "default": 0},
        ],
    },
}


def underwriting_input_schema(deal_type: str) -> dict:
    """Return an isolated input contract for one deterministic Deal engine."""
    try:
        schema = deepcopy(_SCHEMAS[deal_type])
    except KeyError as exc:
        raise ValueError(f"Unsupported underwriting Deal type: {deal_type}") from exc
    return {
        "engine": deal_type,
        **schema,
        "professional_depth": depth_contract(deal_type),
    }


__all__ = ["underwriting_input_schema"]
