"""The structured variance register — the deal desk's master reconciliation.

Cases come straight from the founder's deal-desk spec: the 16% rent-roll-vs-T-12
gap that must be investigated, "the lease wins," the $5k-at-5%-cap = $100k
amplification, and the OM-vs-data retrade trigger. Deterministic — no LLM.
"""
import asyncio

import pytest

from cyrenza.finance.variance_register import (
    Severity,
    build_register,
    reconcile_figure,
)
from cyrenza.tools.calculator import CalculatorTool


def test_rent_roll_vs_t12_sixteen_pct_gap_is_material():
    # spec: roll claims $1.5M, T-12 collected $1.26M -> "massive 16% gap... investigate"
    item = reconcile_figure(
        "annual_rental_income",
        {"rent_roll": 1_500_000, "t12": 1_260_000},
        income_like=True, cap_rate=0.05,
    )
    assert item.severity is Severity.MATERIAL          # 19% vs t12 base, way past 8%
    assert item.authoritative_source == "t12"          # actuals beat the roll
    assert item.dollar_impact == pytest.approx(240_000)   # roll overstates by 240k
    assert item.value_at_cap_impact == pytest.approx(4_800_000)  # at a 5% cap


def test_the_lease_wins():
    # spec: roll says $30/sf, the signed lease says $28/sf -> the lease is truth
    item = reconcile_figure("suite_100_rent_psf", {"rent_roll": 30.0, "lease": 28.0})
    assert item.authoritative_source == "lease"
    assert item.authoritative_value == 28.0
    assert item.dollar_impact == pytest.approx(2.0)    # roll overstatement
    assert item.severity is not Severity.OK            # 7.1% -> investigate


def test_amplification_rule_5k_at_5_cap_is_100k():
    item = reconcile_figure(
        "noi", {"om": 1_005_000, "memo": 1_000_000},
        income_like=True, cap_rate=0.05,
    )
    assert item.dollar_impact == pytest.approx(5_000)
    assert item.value_at_cap_impact == pytest.approx(100_000)
    assert item.severity is Severity.OK                # 0.5% — small in %, big in $


def test_within_tolerance_ties_out():
    reg = build_register([
        {"label": "annual_income", "values": {"rent_roll": 1_000_000, "t12": 980_000}},
        {"label": "opex", "values": {"t12": 400_000, "om": 405_000}},
    ])
    assert reg.ties_out                                # 2% and 1.25% — normal friction
    assert reg.summary()["material"] == 0


def test_full_register_orders_worst_first_and_totals_impact():
    reg = build_register([
        {"label": "annual_income", "values": {"rent_roll": 1_500_000, "t12": 1_260_000, "om": 1_550_000},
         "income_like": True},
        {"label": "unit_4b_rent", "values": {"rent_roll": 1_450, "lease": 1_450}},
        {"label": "property_tax", "values": {"om": 500_000, "memo": 900_000},
         "income_like": True, "note": "seller basis vs post-sale reassessment"},
    ], cap_rate=0.05)
    rows = reg.to_rows()
    assert rows[0]["severity"] == "material"           # worst first
    assert rows[-1]["label"] == "unit_4b_rent"         # the clean line sinks
    s = reg.summary()
    assert s["figures_checked"] == 3 and s["material"] >= 1 and not s["ties_out"]
    assert s["total_value_at_cap_impact"] != 0


def test_om_overstatement_flags_retrade_material():
    # broker's OM claims income the data doesn't support -> credibility/retrade
    item = reconcile_figure(
        "headline_noi", {"om": 1_200_000, "t12": 1_000_000},
        income_like=True, cap_rate=0.05,
    )
    assert item.severity is Severity.MATERIAL
    assert item.authoritative_source == "t12"
    assert item.value_at_cap_impact == pytest.approx(4_000_000)


def test_malformed_figures_raise():
    with pytest.raises(ValueError):
        build_register([{"label": "x", "values": {"only_one_source": 1.0}}])
    with pytest.raises(ValueError):
        build_register([{"values": {"a": 1, "b": 2}}])  # no label


def test_through_the_calculator_tool():
    res = asyncio.run(CalculatorTool().execute({
        "operation": "cre_variance_register",
        "values": {
            "cap_rate": 0.05,
            "figures": [
                {"label": "annual_rental_income",
                 "values": {"rent_roll": 1_500_000, "t12": 1_260_000},
                 "income_like": True},
                {"label": "suite_100_rent_psf",
                 "values": {"rent_roll": 30.0, "lease": 28.0}},
            ],
        },
    }, None))
    assert not res.is_error
    assert res.data["summary"]["figures_checked"] == 2
    assert res.data["summary"]["ties_out"] is False
    assert res.data["register"][0]["severity"] == "material"
    assert "lease=28.0" in res.data["register"][1]["authoritative"]
