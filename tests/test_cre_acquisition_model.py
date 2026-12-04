"""Deterministic multi-year acquisition cash-flow tests."""
from __future__ import annotations

import pytest

from cyrenza.cre.acquisition_model import annual_debt_schedule, project_acquisition


def _inputs(**overrides):
    values = {
        "gpr_annual": 5_000_000,
        "other_income": 250_000,
        "vacancy_rate": 0.05,
        "opex_taxes": 600_000,
        "opex_insurance": 120_000,
        "opex_utilities": 180_000,
        "opex_maintenance": 250_000,
        "opex_other": 200_000,
        "reserves": 100_000,
        "mgmt_fee_rate": 0.035,
        "purchase_price": 40_000_000,
        "closing_costs": 800_000,
        "upfront_capex": 1_200_000,
        "financing_fees": 300_000,
        "annual_rate": 0.09,
        "amort_years": 20,
        "interest_only": False,
        "hold_years": 5,
        "rent_growth_rate": 0.03,
        "market_rent_growth_rate": 0.03,
        "other_income_growth_rate": 0.03,
        "expense_growth_rate": 0.04,
        "renewal_probability": 0.65,
        "downtime_months": 6,
        "tenant_improvements_per_area": 1_500,
        "leasing_commission_rate": 0.05,
        "recurring_capex_annual": 200_000,
        "exit_cap_rate": 0.09,
        "sale_cost_rate": 0.02,
        "refinance_year": None,
        "refinance_ltv": 0.60,
        "refinance_cap_rate": 0.09,
        "refinance_rate": 0.085,
        "refinance_amort_years": 20,
        "refinance_interest_only": False,
        "refinance_cost_rate": 0.01,
        "min_dscr": 1.25,
        "min_debt_yield": 0.10,
    }
    values.update(overrides)
    return values


def test_projection_includes_rollover_sale_and_return_metrics():
    result = project_acquisition(
        _inputs(),
        initial_loan=24_000_000,
        lease_rollovers=[{
            "year": 3,
            "annual_rent": 1_500_000,
            "market_rent_annual": 1_650_000,
            "rentable_area": 2_000,
            "tenant_name": "Anchor Tenant",
        }],
    )
    assert len(result["cash_flow"]) == 5
    assert len(result["debt_schedule"]) == 5
    assert result["cash_flow"][2]["rollover_downtime_loss"] > 0
    assert result["cash_flow"][2]["tenant_improvements"] == 3_000_000
    assert result["cash_flow"][4]["net_sale_proceeds_before_debt"] > 0
    assert result["ending_debt_balance"] < 24_000_000
    assert result["levered_irr"] is not None
    assert result["unlevered_irr"] is not None
    assert result["equity_multiple"] > 1


def test_refinance_replaces_debt_and_records_net_proceeds():
    result = project_acquisition(
        _inputs(refinance_year=3),
        initial_loan=20_000_000,
    )
    assert result["refinance_new_loan"] > 0
    assert result["refinance_costs"] > 0
    assert result["cash_flow"][2]["refinance_net_proceeds"] == pytest.approx(
        result["refinance_net_proceeds"],
    )
    assert result["debt_schedule"][3]["facility"] == "refinance"


def test_interest_only_schedule_preserves_principal():
    rows = annual_debt_schedule(
        loan=10_000_000,
        annual_rate=0.08,
        amort_years=20,
        projection_years=5,
        interest_only=True,
    )
    assert all(row.principal == 0 for row in rows)
    assert rows[-1].ending_balance == 10_000_000
    assert rows[0].debt_service == pytest.approx(800_000)
