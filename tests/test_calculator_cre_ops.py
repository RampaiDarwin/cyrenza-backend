"""The calculator's cre_* operations — deterministic CRE math THROUGH the tool.

This is the wiring test for the capability-diagnosis #1 fix: agents get the
deterministic underwriting library via the calculator (already on every CRE
agent's tool list — no YAML change), so DSCR / NOI / WALT / loan sizing are
computed by tested functions, never by the model in prose. Cases mirror the
founder's deal-desk spec worked examples.
"""
import asyncio

import pytest

from cyrenza.tools.calculator import CalculatorTool


def run(args):
    return asyncio.run(CalculatorTool().execute(args, None))


def test_cre_loan_sizing_names_binding_constraint():
    # founder's example: value 15M, NOI 1M, 70% LTV / 1.25x DSCR / 11% debt yield
    res = run({"operation": "cre_loan_sizing", "values": {
        "value": 15_000_000, "noi": 1_000_000, "max_ltv": 0.70,
        "min_dscr": 1.25, "min_debt_yield": 0.11,
        "annual_rate": 0.065, "amort_years": 30,
    }})
    assert not res.is_error
    d = res.data
    assert d["ltv_test_loan"] == pytest.approx(10_500_000)
    assert d["debt_yield_test_loan"] == pytest.approx(9_090_909.09, rel=1e-4)
    assert d["binding_constraint"] == "debt_yield"
    assert d["max_loan"] == pytest.approx(9_090_909.09, rel=1e-4)
    # coverage at the sized loan must clear the floors
    assert d["dscr_at_max"] >= 1.25
    assert d["debt_yield_at_max"] == pytest.approx(0.11, rel=1e-3)


def test_cre_noi_with_expense_ratio_flag():
    res = run({"operation": "cre_noi", "values": {
        "gross_potential_rent": 1_100_000, "other_income": 50_000,
        "vacancy_credit_loss": 150_000, "operating_expenses": 200_000,
        "asset_type": "multifamily",
    }})
    d = res.data
    assert d["egi"] == pytest.approx(1_000_000)
    assert d["noi"] == pytest.approx(800_000)
    assert d["expense_ratio"] == pytest.approx(0.20)
    assert "understated" in d["warning"]          # 20% is too-good-to-be-true
    assert d["reserves_treatment"] == "above_line"  # agency convention


def test_cre_tax_reassessment_post_sale_basis():
    # seller pays R500k on the old basis; R50M sale at 1.8% -> R900k forward
    res = run({"operation": "cre_tax_reassessment", "values": {
        "purchase_price": 50_000_000, "effective_tax_rate": 0.018,
        "seller_stated_tax": 500_000,
    }})
    d = res.data
    assert d["post_sale_tax"] == pytest.approx(900_000)
    assert d["annual_noi_impact"] == pytest.approx(-400_000)  # NOI overstated by 400k


def test_cre_walt_is_rent_weighted_5_years():
    res = run({"operation": "cre_walt", "values": {"leases": [
        {"unit": "A", "annual_rent": 500_000, "remaining_years": 5},
        {"unit": "B", "annual_rent": 300_000, "remaining_years": 3},
        {"unit": "C", "annual_rent": 200_000, "remaining_years": 8},
    ]}})
    assert res.data["walt_years"] == pytest.approx(5.0)


def test_cre_loss_to_lease():
    res = run({"operation": "cre_loss_to_lease", "values": {
        "in_place_monthly": 1_450, "market_monthly": 1_600, "units": 1,
    }})
    assert res.data["annual_loss_to_lease"] == pytest.approx(1_800)


def test_cre_value_amplification_and_exit_warning():
    # the notes' amplification rule: a $5,000 NOI error at a 5% cap = $100,000 of value
    res = run({"operation": "cre_value", "values": {"noi": 5_000, "cap_rate": 0.05}})
    assert res.data["value"] == pytest.approx(100_000)
    # exit cap tighter than going-in must warn
    res2 = run({"operation": "cre_value", "values": {
        "noi": 1_000_000, "exit_cap": 0.060, "going_in_cap": 0.065,
    }})
    assert "compression" in res2.data["warning"]


def test_cre_returns_all_three_metrics():
    res = run({"operation": "cre_returns", "values": {
        "noi": 1_000_000, "annual_debt_service": 700_000, "equity": 4_500_000,
        "total_distributions": 2_000_000, "equity_invested": 1_000_000,
        "cash_flows": [-100, 10, 10, 10, 10, 110],
    }})
    d = res.data
    assert d["cash_on_cash"] == pytest.approx(0.0667, rel=1e-2)
    assert d["equity_multiple"] == pytest.approx(2.0)
    assert d["irr"] == pytest.approx(0.10, abs=1e-3)


def test_cre_waterfall_single_hurdle():
    res = run({"operation": "cre_waterfall", "values": {
        "lp_equity": 30_000_000, "total_profit_distributable": 50_000_000,
        "pref_rate": 0.08, "promote": 0.20,
    }})
    d = res.data
    assert d["pref_paid"] == pytest.approx(2_400_000)
    assert d["gp_promote"] == pytest.approx(3_520_000)
    assert d["lp_total"] == pytest.approx(46_480_000)


def test_missing_inputs_return_guiding_error_not_crash():
    res = run({"operation": "cre_loan_sizing", "values": {"value": 15_000_000}})
    assert res.is_error
    res2 = run({"operation": "cre_walt", "values": {"leases": "not-a-list"}})
    assert res2.is_error


def test_legacy_operations_unchanged():
    res = run({"operation": "evaluate", "expression": "12*829+13*949"})
    assert not res.is_error and res.data["result"] == pytest.approx(22_285)


def test_cre_rent_roll_rollup_one_call_replaces_hand_summing():
    # a Lund-Pointe-shaped slice: mixed occupancy, market rents, sqft
    units = [
        {"unit": "B-102", "monthly_rent": 770, "occupied": "Current", "sqft": 840, "market_monthly": 895},
        {"unit": "B-103", "monthly_rent": 895, "occupied": "Current", "sqft": 840, "market_monthly": 895},
        {"unit": "A-101", "monthly_rent": 1215, "occupied": "Current", "sqft": 1050, "market_monthly": 995},
        {"unit": "C-201", "monthly_rent": 895, "occupied": "Vacant", "sqft": 1050, "market_monthly": 995},
    ]
    res = run({"operation": "cre_rent_roll_rollup", "values": {"units": units}})
    assert not res.is_error
    d = res.data
    assert d["unit_count"] == 4 and d["occupied_units"] == 3 and d["vacant_units"] == 1
    assert d["physical_occupancy"] == pytest.approx(0.75)
    assert d["monthly_gross_rent_actual"] == pytest.approx(770 + 895 + 1215)
    assert d["annual_gross_rent_actual"] == pytest.approx(2880 * 12)
    assert d["gpr_monthly"] == pytest.approx(2880 + 995)          # vacant at market
    assert d["economic_occupancy"] == pytest.approx(2880 / 3875, rel=1e-3)
    assert d["avg_in_place_rent"] == pytest.approx(960.0)
    assert d["total_sqft"] == pytest.approx(3780)
    # loss-to-lease: (895-770)+(895-895)+(995-1215) = 125+0-220 = -95/mo -> -1140/yr (gain)
    assert d["annual_loss_to_lease"] == pytest.approx(-1140)
    assert d["units_with_market_rent"] == 3


def test_cre_rent_roll_rollup_rejects_bad_shape():
    res = run({"operation": "cre_rent_roll_rollup", "values": {"units": "not-a-list"}})
    assert res.is_error
