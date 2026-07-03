"""The deterministic hidden-risk scan — "what documents hide," as gates.

Every scenario comes from the founder's deal-desk spec: the post-sale tax trap,
the free-labor management fee, the missing reserves, the one-time repair spike,
the 16% roll-vs-T-12 gap, the physical-vs-economic occupancy gap. Before this
module, these catches depended on the model's judgment; now the engine
guarantees them on every package.
"""
import asyncio

import pytest

from cyrenza.finance.hidden_risks import (
    SEV_INFO,
    SEV_INVESTIGATE,
    SEV_MATERIAL,
    scan_hidden_risks,
)
from cyrenza.tools.calculator import CalculatorTool


def _by_code(scan):
    return {f.code: f for f in scan.findings}


def test_post_sale_tax_trap_the_number_one_catch():
    # spec: seller pays R500k on the old basis; R50M sale at 1.8% -> R900k
    scan = scan_hidden_risks({
        "cap_rate": 0.05,
        "seller": {"stated_tax": 500_000, "price": 50_000_000,
                   "effective_tax_rate": 0.018},
    })
    f = _by_code(scan)["tax_basis_understated"]
    assert f.severity == SEV_MATERIAL                      # 80% understated
    assert f.annual_impact == pytest.approx(400_000)
    assert f.value_at_cap_impact == pytest.approx(8_000_000)  # amplification at 5%


def test_free_labor_mgmt_fee_and_missing_reserves():
    # spec: owner-operator P&L — no management line, no reserves
    scan = scan_hidden_risks({
        "cap_rate": 0.05,
        "t12": {"egi": 1_000_000, "lines": {
            "property_taxes": 180_000, "insurance": 45_000,
            "utilities": 120_000, "repairs_maintenance": 90_000,
        }},
    })
    codes = _by_code(scan)
    fee = codes["management_fee_missing"]
    assert fee.severity == SEV_MATERIAL
    assert fee.annual_impact == pytest.approx(35_000)      # 3.5% of EGI
    assert fee.value_at_cap_impact == pytest.approx(700_000)
    assert codes["reserves_missing"].severity == SEV_INVESTIGATE


def test_below_market_fee_flags_but_present_market_fee_does_not():
    base = {"t12": {"egi": 1_000_000, "lines": {
        "management_fee": 35_000, "property_taxes": 180_000,
        "insurance": 45_000, "utilities": 120_000,
        "repairs": 90_000, "reserves": 30_000,
    }}}
    clean = scan_hidden_risks(base)
    assert "management_fee_missing" not in _by_code(clean)
    assert "management_fee_below_market" not in _by_code(clean)
    low = scan_hidden_risks({"t12": {**base["t12"], "lines": {
        **base["t12"]["lines"], "management_fee": 10_000}}})
    assert _by_code(low)["management_fee_below_market"].annual_impact == pytest.approx(25_000)


def test_expense_ratio_too_good_to_be_true():
    scan = scan_hidden_risks({"t12": {"egi": 1_000_000, "lines": {
        "management_fee": 35_000, "property_taxes": 100_000,
        "insurance": 20_000, "reserves": 10_000,
    }}})
    assert _by_code(scan)["expense_ratio_too_low"].severity == SEV_INVESTIGATE


def test_one_time_repair_spike_is_a_strip_candidate():
    # spec: a $30k one-month "repair" against a modest run-rate
    months = [{"repairs": 4_000, "rental_income": 22_000} for _ in range(11)]
    months.insert(5, {"repairs": 30_000, "rental_income": 22_000})
    scan = scan_hidden_risks({"t12": {"monthly": months}})
    f = _by_code(scan)["one_time_spike"]
    assert "'repairs'" in f.message
    assert f.annual_impact == pytest.approx(26_000)        # 30k - 4k median
    # steady income line does NOT spike-flag
    assert sum(1 for x in scan.findings if x.code == "one_time_spike") == 1


def test_roll_vs_t12_sixteen_pct_gap_is_material():
    # spec: roll claims $1.5M, T-12 collected $1.26M -> "massive 16% gap"
    scan = scan_hidden_risks({
        "cap_rate": 0.05,
        "rent_roll": {"annual_gross_rent": 1_500_000},
        "t12": {"collected_rent": 1_260_000},
    })
    f = _by_code(scan)["roll_vs_t12_gap"]
    assert f.severity == SEV_MATERIAL
    assert f.annual_impact == pytest.approx(240_000)
    assert f.value_at_cap_impact == pytest.approx(4_800_000)


def test_normal_vacancy_friction_stays_quiet():
    scan = scan_hidden_risks({
        "rent_roll": {"annual_gross_rent": 1_000_000, "as_at_date": "2026-06-30"},
        "t12": {"collected_rent": 970_000},
    })
    assert "roll_vs_t12_gap" not in _by_code(scan)          # 3% is normal friction


def test_physical_vs_economic_occupancy_gap():
    scan = scan_hidden_risks({"rent_roll": {
        "physical_occupancy": 0.95, "economic_occupancy": 0.87,
        "as_at_date": "2026-06-30",
    }})
    assert _by_code(scan)["occupancy_gap"].severity == SEV_INVESTIGATE


def test_concentration_and_expiry_clustering():
    scan = scan_hidden_risks({"rent_roll": {
        "as_at_date": "2026-06-30",
        "tenant_shares": [0.45, 0.25, 0.15, 0.15],
        "total_annual_rent": 330_000,
        "expiring_rent_by_year": {"2029": 180_000, "2030": 60_000},
    }})
    codes = _by_code(scan)
    assert "tenant_concentration" in codes                  # 45% > 25%
    assert "expiry_clustering" in codes                     # 55% in 2029


def test_unverified_inputs_are_flagged_never_silent():
    scan = scan_hidden_risks({
        "docs_provided": ["om", "rent_roll"],
        "rent_roll": {"annual_gross_rent": 267_360},       # no as_at_date
    })
    codes = _by_code(scan)
    assert codes["leases_not_provided"].severity == SEV_INFO
    assert codes["t12_not_provided"].severity == SEV_INFO
    assert codes["roll_undated"].severity == SEV_INFO
    # and the checks that COULDN'T run are named, not silently passed
    assert "tax_basis" in scan.summary()["checks_skipped"]


def test_clean_deal_reports_clean():
    scan = scan_hidden_risks({
        "cap_rate": 0.05,
        "seller": {"stated_tax": 270_000, "price": 15_000_000,
                   "effective_tax_rate": 0.018},
        "t12": {"egi": 1_000_000, "collected_rent": 980_000, "lines": {
            "rental_income": 980_000, "management_fee": 35_000,
            "property_taxes": 270_000, "insurance": 45_000,
            "utilities": 60_000, "repairs": 40_000, "reserves": 30_000,
        }},
        "rent_roll": {"annual_gross_rent": 1_000_000, "as_at_date": "2026-06-30",
                      "physical_occupancy": 0.97, "economic_occupancy": 0.95},
        "docs_provided": ["om", "rent_roll", "leases", "t12"],
    })
    s = scan.summary()
    assert s["clean"] is True
    assert s["material"] == 0 and s["investigate"] == 0
    assert s["checks_run"] >= 6


def test_summary_totals_the_noi_overstatement():
    scan = scan_hidden_risks({
        "cap_rate": 0.05,
        "seller": {"stated_tax": 500_000, "price": 50_000_000,
                   "effective_tax_rate": 0.018},
        "t12": {"egi": 2_000_000, "lines": {"property_taxes": 500_000}},
    })
    s = scan.summary()
    # 400k tax + 70k missing mgmt fee, worst-first ordering
    assert s["total_noi_overstatement"] == pytest.approx(470_000)
    rows = scan.to_rows()
    assert rows[0]["code"] == "tax_basis_understated"       # biggest material first


def test_through_the_calculator_tool():
    res = asyncio.run(CalculatorTool().execute({
        "operation": "cre_hidden_risk_scan",
        "values": {"deal": {
            "cap_rate": 0.05,
            "seller": {"stated_tax": 500_000, "price": 50_000_000,
                       "effective_tax_rate": 0.018},
        }},
    }, None))
    assert not res.is_error
    assert res.data["summary"]["material"] == 1
    assert res.data["findings"][0]["code"] == "tax_basis_understated"
    assert res.data["findings"][0]["value_at_cap_impact"] == pytest.approx(8_000_000)


def test_malformed_deal_raises_guiding_error():
    res = asyncio.run(CalculatorTool().execute({
        "operation": "cre_hidden_risk_scan",
        "values": {"deal": "not-a-dict"},
    }, None))
    assert res.is_error
