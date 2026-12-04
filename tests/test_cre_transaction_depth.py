"""Professional-depth acceptance for all non-acquisition Deal engines."""
from __future__ import annotations

import pytest

from cyrenza.cre.transaction_depth import (
    TRANSACTION_DEPTH_CONTRACTS,
    deepen_transaction_analysis,
)


def test_depth_contracts_cover_all_eight_transaction_types() -> None:
    assert set(TRANSACTION_DEPTH_CONTRACTS) == {
        "acquisition", "refinance", "debt_placement", "development",
        "lease_transaction", "disposition", "workout", "asset_review",
    }
    assert all(contract["outputs"] for contract in TRANSACTION_DEPTH_CONTRACTS.values())
    assert all(
        contract["excluded_authority"]
        for contract in TRANSACTION_DEPTH_CONTRACTS.values()
    )


def test_development_builds_monthly_draw_interest_and_lease_up() -> None:
    values = {
        "land_cost": 10_000_000,
        "hard_costs": 40_000_000,
        "soft_costs": 8_000_000,
        "financing_costs": 1_000_000,
        "developer_fee": 2_000_000,
        "contingency_rate": 0.05,
        "construction_ltc": 0.65,
        "construction_annual_rate": 0.12,
        "construction_months": 12,
        "lease_up_months": 6,
        "initial_occupancy_rate": 0.10,
        "stabilized_occupancy_rate": 0.90,
        "stabilized_noi": 7_500_000,
        "stabilized_cap_rate": 0.075,
        "professional_inputs": {
            "development-budget": [{
                "revised_budget": 63_000_000,
                "paid_to_date": 15_000_000,
                "cost_to_complete": 48_000_000,
                "forecast_final_cost": 65_000_000,
            }],
            "draw-schedule": [
                {"draw_number": str(index), "funded": 5_000_000}
                for index in range(1, 7)
            ],
        },
    }
    result = deepen_transaction_analysis("development", values, {})
    schedule = result["analysis_detail"]["development_monthly"]
    assert len(schedule) == 18
    assert schedule[0]["phase"] == "construction"
    assert schedule[-1]["phase"] == "lease_up"
    assert schedule[-1]["occupancy"] == pytest.approx(0.90)
    assert result["capitalised_interest"] > 0
    assert result["total_development_cost"] > 63_000_000
    assert result["cost_to_complete"] == 48_000_000
    assert result["forecast_budget_variance"] == 2_000_000


@pytest.mark.parametrize("deal_type", ["refinance", "debt_placement"])
def test_debt_engines_compare_multiple_lenders_under_stated_objective(
    deal_type: str,
) -> None:
    values = {
        "property_value": 100_000_000,
        "noi": 9_000_000,
        "annual_rate": 0.10,
        "amort_years": 25,
        "max_ltv": 0.70,
        "min_dscr": 1.25,
        "min_debt_yield": 0.10,
        "current_debt_balance": 40_000_000,
        "debt_placement_objective": "minimize_all_in_cost",
        "professional_inputs": {
            "debt-terms": [
                {
                    "facility": "Bank A",
                    "lender": "Bank A",
                    "loan_amount": 65_000_000,
                    "interest_rate": 0.095,
                    "amortisation_years": 25,
                    "loan_term_years": 5,
                    "origination_fee_rate": 0.01,
                },
                {
                    "facility": "Bank B",
                    "lender": "Bank B",
                    "loan_amount": 60_000_000,
                    "interest_rate": 0.085,
                    "amortisation_years": 25,
                    "loan_term_years": 5,
                    "origination_fee_rate": 0.005,
                },
            ],
            "workout-covenants": [{
                "covenant": "DSCR", "status": "breached",
                "threshold": 1.25, "actual": 1.18,
            }],
        },
    }
    result = deepen_transaction_analysis(deal_type, values, {})
    options = result["analysis_detail"]["lender_comparison"]
    assert result["lender_option_count"] == 2
    assert result["selected_lender"] == "Bank B"
    assert options[0]["all_in_cost_rate"] < options[1]["all_in_cost_rate"]
    assert all(option["binding_constraint"] for option in options)
    if deal_type == "refinance":
        assert result["covenant_count"] == 1
        assert result["breached_covenant_count"] == 1
        assert result["analysis_detail"]["covenant_position"][0]["covenant"] \
            == "DSCR"
    else:
        assert result["covenant_count"] == 0


def test_lease_engine_exposes_landlord_and_tenant_economics() -> None:
    values = {
        "rentable_area": 1_000,
        "term_months": 60,
        "base_rent_monthly": 100_000,
        "annual_escalation_rate": 0.05,
        "discount_rate": 0.10,
        "tenant_discount_rate": 0.10,
        "tenant_operating_cost_monthly": 20_000,
        "tenant_upfront_costs": 100_000,
        "lease_perspective": "tenant",
        "professional_inputs": {
            "lease-proposals": [
                {
                    "tenant": "Proposal A", "rentable_area": 1_000,
                    "term_months": 60, "base_rent_monthly": 100_000,
                    "free_rent_months": 2,
                    "tenant_improvement_allowance": 500_000,
                },
                {
                    "tenant": "Proposal B", "rentable_area": 1_000,
                    "term_months": 60, "base_rent_monthly": 95_000,
                    "free_rent_months": 1,
                    "tenant_improvement_allowance": 300_000,
                },
            ],
        },
    }
    result = deepen_transaction_analysis("lease_transaction", values, {})
    assert result["proposal_count"] == 2
    assert result["tenant_present_value_occupancy_cost"] > 0
    assert result["net_present_value"] > 0
    assert {
        option["proposal"]
        for option in result["analysis_detail"]["lease_proposal_comparison"]
    } == {"Proposal A", "Proposal B"}


def test_disposition_compares_bids_and_reconstructs_realized_equity() -> None:
    values = {
        "sale_price": 100_000_000,
        "sale_cost_rate": 0.02,
        "current_debt_balance": 40_000_000,
        "monthly_carry_cost": 500_000,
        "sale_process_discount_rate": 0.10,
        "initial_equity_invested": 30_000_000,
        "prior_distributions": 10_000_000,
        "holding_period_years": 5,
        "professional_inputs": {
            "disposition-bids": [
                {"bidder": "Fast Buyer", "gross_price": 98_000_000, "diligence_days": 10},
                {"bidder": "Slow Buyer", "gross_price": 102_000_000, "diligence_days": 120},
            ],
        },
    }
    result = deepen_transaction_analysis("disposition", values, {})
    assert result["bid_count"] == 2
    assert result["net_sale_proceeds"] > 0
    assert result["realized_equity_multiple"] > 1
    assert result["annualized_equity_return"] > 0


def test_workout_keeps_legal_boundary_while_comparing_reviewed_remedies() -> None:
    values = {
        "recovery_discount_rate": 0.12,
        "extension_months": 24,
        "time_to_recovery_months": 18,
        "professional_inputs": {
            "workout-covenants": [
                {"covenant": "DSCR", "status": "breached"},
            ],
            "workout-remedies": [{
                "strategy": "consensual sale", "gross_recovery": 85_000_000,
                "costs": 2_000_000, "time_to_recovery_months": 9,
            }],
        },
    }
    baseline = {
        "total_exposure": 100_000_000,
        "modification_recovery_value": 80_000_000,
        "enforcement_gross_recovery": 90_000_000,
        "enforcement_costs": 8_000_000,
    }
    result = deepen_transaction_analysis("workout", values, baseline)
    assert result["strategy_count"] == 3
    assert result["breached_covenant_count"] == 1
    assert result["legal_scope_status"] == "economic_comparison_only"
    assert "Jurisdiction-specific" in result["analysis_detail"]["legal_boundary"]


def test_asset_review_builds_hold_sell_refinance_and_performance_views() -> None:
    values = {
        "noi": 10_000_000,
        "cap_rate": 0.08,
        "property_value": 125_000_000,
        "current_debt_balance": 50_000_000,
        "hold_years": 5,
        "asset_noi_growth_rate": 0.03,
        "asset_capex_annual": 1_000_000,
        "asset_exit_cap_rate": 0.085,
        "asset_discount_rate": 0.10,
        "annual_rate": 0.09,
        "amort_years": 25,
        "min_dscr": 1.25,
        "min_debt_yield": 0.10,
        "professional_inputs": {
            "asset-performance": [
                {"metric": "NOI", "budget": 9_500_000, "actual": 10_000_000},
            ],
            "capital-plan": [
                {"project": "Roof", "forecast_final_cost": 3_000_000},
            ],
        },
    }
    result = deepen_transaction_analysis("asset_review", values, {})
    assert len(result["analysis_detail"]["hold_cash_flow"]) == 5
    assert result["sell_now_net_proceeds"] > 0
    assert result["refinance_liquidity"] > 0
    assert result["refinance_binding_constraint"] in {
        "LTV", "DSCR", "debt_yield",
    }
    assert result["exit_debt_balance"] < 50_000_000
    assert result["analysis_detail"]["hold_cash_flow"][0][
        "annual_debt_service"
    ] > 0
    assert result["performance_variance"] == 500_000
    assert result["capital_plan_forecast"] == 3_000_000
    assert result["responsibility_boundary"]["final_authority"] == "human"
