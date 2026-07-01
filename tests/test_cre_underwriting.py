"""Deterministic CRE underwriting math — tested against the founder's worked examples.

Every case here comes from the deal-desk spec (WALT = 5.0, the loss-to-lease, the
post-sale tax reassessment, loan sizing = min of three tests). If these pass, the
math is computed by functions, not prose — the #1 fix from the capability diagnosis.
"""
import pytest

from cyrenza.finance.cre_underwriting import (
    LeaseLine,
    cash_on_cash,
    cap_rate,
    dscr,
    debt_yield,
    economic_occupancy,
    effective_gross_income,
    equity_multiple,
    exit_value,
    expense_ratio,
    expense_ratio_flag,
    irr,
    loss_to_lease,
    market_management_fee,
    net_operating_income,
    reassessed_property_tax,
    reserves_treatment,
    size_loan,
    tenant_concentration,
    value_from_cap,
    walt,
    waterfall_single_hurdle,
)


# --- Income & NOI ---
def test_egi_and_noi_golden_rule():
    egi = effective_gross_income(gross_potential_rent=1_100_000, other_income=50_000, vacancy_credit_loss=150_000)
    assert egi == pytest.approx(1_000_000)
    # NOI excludes debt service / capex / depreciation by construction
    assert net_operating_income(egi=1_000_000, operating_expenses=400_000) == pytest.approx(600_000)


def test_expense_ratio_and_flag():
    assert expense_ratio(450_000, 1_000_000) == pytest.approx(0.45)
    assert expense_ratio_flag(0.45) is None                 # in the 35-50% band
    assert "understated" in (expense_ratio_flag(0.20) or "")  # 20% too-good-to-be-true


# --- Normalization (post-sale basis) ---
def test_post_sale_tax_reassessment():
    # Seller taxed R500k on an old basis; property trades at R50M; forward rate 1.8% -> R900k
    assert reassessed_property_tax(purchase_price=50_000_000, effective_tax_rate=0.018) == pytest.approx(900_000)


def test_market_management_fee_added_even_if_self_managed():
    assert market_management_fee(egi=1_000_000, rate=0.035) == pytest.approx(35_000)


def test_reserves_treatment_by_asset_type():
    assert reserves_treatment("multifamily") == "above_line"   # agency convention
    assert reserves_treatment("office") == "below_line"


# --- Rent-roll roll-ups ---
def test_walt_rent_weighted_equals_5_years():
    leases = [
        LeaseLine(unit="A", annual_rent=500_000, remaining_years=5),
        LeaseLine(unit="B", annual_rent=300_000, remaining_years=3),
        LeaseLine(unit="C", annual_rent=200_000, remaining_years=8),
    ]
    assert walt(leases) == pytest.approx(5.0)   # (2.5M+0.9M+1.6M)/1.0M


def test_loss_to_lease():
    assert loss_to_lease(in_place_monthly=1_450, market_monthly=1_600, units=1) == pytest.approx(1_800)
    # gain-to-lease (in-place above market) is negative
    assert loss_to_lease(1_700, 1_600, 1) == pytest.approx(-1_200)


def test_occupancy_and_concentration():
    assert economic_occupancy(collected_rent=1_260_000, gross_potential_rent=1_500_000) == pytest.approx(0.84)
    assert tenant_concentration(tenant_nra=4_500, total_nra=10_000) == pytest.approx(0.45)  # >25% red flag


# --- Value & cap ---
def test_cap_rate_and_value():
    assert cap_rate(noi=1_000_000, price=15_000_000) == pytest.approx(0.066667, rel=1e-4)
    assert value_from_cap(noi=1_000_000, cap=0.065) == pytest.approx(15_384_615, rel=1e-4)


def test_exit_cap_warns_when_tighter_than_going_in():
    _, warn = exit_value(exit_noi=1_100_000, exit_cap=0.060, going_in_cap=0.065)
    assert warn is not None and "compression" in warn
    _, ok = exit_value(exit_noi=1_100_000, exit_cap=0.070, going_in_cap=0.065)
    assert ok is None


# --- Debt sizing = min(LTV, DSCR, debt-yield) ---
def test_loan_sizing_debt_yield_binds():
    s = size_loan(value=15_000_000, noi=1_000_000, max_ltv=0.70, min_dscr=1.25,
                  min_debt_yield=0.11, annual_rate=0.065, amort_years=30)
    assert s.ltv_loan == pytest.approx(10_500_000)
    assert s.debt_yield_loan == pytest.approx(9_090_909, rel=1e-4)   # 1M / 0.11
    assert s.binding_constraint == "debt_yield"
    assert s.max_loan == pytest.approx(9_090_909, rel=1e-4)


def test_loan_sizing_dscr_binds():
    s = size_loan(value=15_000_000, noi=1_000_000, max_ltv=0.70, min_dscr=1.50,
                  min_debt_yield=0.08, annual_rate=0.065, amort_years=30)
    # DSCR is the lowest of the three here
    assert s.binding_constraint == "DSCR"
    assert s.max_loan < s.ltv_loan and s.max_loan < s.debt_yield_loan


def test_dscr_and_debt_yield():
    assert dscr(noi=1_000_000, annual_debt_service_amt=800_000) == pytest.approx(1.25)
    assert debt_yield(noi=1_000_000, loan=10_000_000) == pytest.approx(0.10)


# --- Equity returns ---
def test_cash_on_cash_and_equity_multiple():
    assert cash_on_cash(noi=1_000_000, annual_debt_service_amt=700_000, equity=4_500_000) == pytest.approx(0.0667, rel=1e-3)
    assert equity_multiple(total_distributions=2_000_000, equity_invested=1_000_000) == pytest.approx(2.0)


def test_irr_simple():
    # -100 today, +10/yr for 4 yrs, +110 sale in yr5 -> IRR ~10%
    assert irr([-100, 10, 10, 10, 10, 110]) == pytest.approx(0.10, abs=1e-3)


# --- Waterfall (single hurdle) ---
def test_waterfall_single_hurdle():
    r = waterfall_single_hurdle(lp_equity=30_000_000, total_profit_distributable=50_000_000,
                                pref_rate=0.08, promote=0.20, years=1.0)
    # pref = 2.4M; lp_first = 32.4M; residual 17.6M -> GP 20% = 3.52M, LP 80% = 14.08M
    assert r["pref_paid"] == pytest.approx(2_400_000)
    assert r["gp_promote"] == pytest.approx(3_520_000)
    assert r["lp_total"] == pytest.approx(46_480_000)
