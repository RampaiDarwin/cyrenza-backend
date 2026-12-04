"""Deterministic non-acquisition CRE transaction-engine contracts."""
from __future__ import annotations

from decimal import Decimal

import pytest

from cyrenza.cre.transaction_underwriting import _calculate, _scenario_inputs


@pytest.mark.asyncio
async def test_professional_completion_claim_cannot_execute_with_missing_depth(test_client,monkeypatch):
    from unittest.mock import AsyncMock

    from cyrenza.cre.transaction_underwriting import execute_transaction_underwriting
    from cyrenza.cre.underwriting import UnderwritingReadinessError
    from cyrenza.models import DealRow, ProfessionalWorkRow

    factory=test_client._transport.app.state.session_factory_test
    async with factory() as db:
        deal=DealRow(id="depth-required-deal",tenant_id="test-tenant-456",workspace_id="test-ws-001",
            name="Controlled",deal_type="refinance",created_by_user_id="test-user-123")
        work=ProfessionalWorkRow(id="depth-required-work",tenant_id="test-tenant-456",workspace_id="test-ws-001",
            title="Complete refinance",purpose="Controlled",assignment_type="refinance_underwriting",
            created_by_user_id="test-user-123",responsibility_manifest={"completion_standard":"professionally_complete"})
        db.add_all([deal,work])
        await db.commit()
        monkeypatch.setattr("cyrenza.cre.transaction_underwriting._source_snapshot",AsyncMock(return_value=({},{})))
        monkeypatch.setattr("cyrenza.cre.transaction_underwriting._native_source_snapshot",AsyncMock(return_value={}))
        monkeypatch.setattr("cyrenza.cre.transaction_underwriting._readiness",AsyncMock(return_value={
            "ready":True,"checks":[],"professional_depth":{"ready":False,"checks":[{"name":"debt terms","passed":False,"blocking":False}]},
        }))
        workbook=AsyncMock()
        monkeypatch.setattr("cyrenza.cre.transaction_underwriting._persist_workbook",workbook)
        with pytest.raises(UnderwritingReadinessError) as blocked:
            await execute_transaction_underwriting(db,deal=deal,user_id="test-user-123",requested={},professional_work_id=work.id)
        assert blocked.value.readiness["ready"] is False
        assert blocked.value.readiness["checks"][0]["blocking"] is True
        workbook.assert_not_awaited()


def test_refinance_sizes_to_binding_constraint_and_net_proceeds() -> None:
    metrics = _calculate("refinance", {
        "property_value": 50_000_000,
        "noi": 5_000_000,
        "annual_rate": 0.09,
        "amort_years": 20,
        "max_ltv": 0.65,
        "min_dscr": 1.25,
        "min_debt_yield": 0.10,
        "requested_loan_amount": 40_000_000,
        "current_debt_balance": 20_000_000,
        "origination_fee_rate": 0.01,
    })
    assert metrics["recommended_loan"] == min(
        metrics["ltv_loan"], metrics["dscr_loan"], metrics["debt_yield_loan"],
    )
    assert metrics["binding_constraint"] in {"LTV", "DSCR", "debt_yield"}
    assert metrics["net_proceeds"] == pytest.approx(
        metrics["recommended_loan"]
        - metrics["existing_debt_payoff"]
        - metrics["origination_fees"],
    )


def test_debt_placement_stresses_noi_and_rate_independently() -> None:
    scenarios = dict(_scenario_inputs("debt_placement", {
        "property_value": 60_000_000,
        "noi": 6_000_000,
        "cap_rate": 0.10,
        "annual_rate": 0.08,
    }, {}))
    assert scenarios["downside"]["noi"] < scenarios["base"]["noi"]
    assert scenarios["downside"]["annual_rate"] > scenarios["base"]["annual_rate"]
    assert scenarios["upside"]["noi"] > scenarios["base"]["noi"]
    assert scenarios["upside"]["annual_rate"] < scenarios["base"]["annual_rate"]


def test_development_calculates_cost_yield_spread_and_capital_stack() -> None:
    metrics = _calculate("development", {
        "land_cost": 10_000_000,
        "hard_costs": 50_000_000,
        "soft_costs": 10_000_000,
        "financing_costs": 3_000_000,
        "contingency_rate": 0.05,
        "developer_fee": 2_000_000,
        "stabilized_noi": 7_750_000,
        "stabilized_cap_rate": 0.08,
        "construction_ltc": 0.65,
        "total_area": 10_000,
    })
    assert metrics["base_development_cost"] == 77_500_000
    assert metrics["capitalised_interest"] > 0
    assert metrics["total_development_cost"] == pytest.approx(
        metrics["base_development_cost"] + metrics["capitalised_interest"],
    )
    assert metrics["yield_on_cost"] == pytest.approx(
        7_750_000 / metrics["total_development_cost"],
    )
    assert metrics["development_spread"] == pytest.approx(
        metrics["yield_on_cost"] - 0.08,
    )
    assert metrics["construction_loan"] + metrics["equity_required"] \
        == pytest.approx(metrics["total_development_cost"])
    assert metrics["loan_to_cost"] == pytest.approx(
        metrics["construction_loan"] / metrics["total_development_cost"],
    )


def test_disposition_builds_net_sale_proceeds_waterfall() -> None:
    metrics = _calculate("disposition", {
        "sale_price": 100_000_000,
        "sale_cost_rate": 0.02,
        "disposition_capex": 1_000_000,
        "taxes_on_sale": 3_000_000,
        "current_debt_balance": 30_000_000,
        "adjusted_cost_basis": 70_000_000,
        "noi": 8_000_000,
    })
    assert metrics["net_sale_proceeds"] == 64_000_000
    assert metrics["gain_on_sale"] == 28_000_000
    assert metrics["exit_cap_rate"] == pytest.approx(0.08)


def test_asset_review_quantifies_value_equity_and_refinance_capacity() -> None:
    metrics = _calculate("asset_review", {
        "noi": 6_000_000,
        "cap_rate": 0.08,
        "property_value": 70_000_000,
        "current_debt_balance": 30_000_000,
        "max_ltv": 0.65,
    })
    assert metrics["implied_value"] == 75_000_000
    assert metrics["net_equity_value"] == 45_000_000
    assert metrics["going_in_cap_rate"] == pytest.approx(6_000_000 / 70_000_000)
    assert metrics["refinance_capacity"] == pytest.approx(18_750_000)


def test_transaction_metrics_remain_json_numeric() -> None:
    metrics = _calculate("development", {
        "land_cost": Decimal("0"),
        "hard_costs": Decimal("10"),
        "soft_costs": Decimal("2"),
        "stabilized_noi": Decimal("1"),
    })
    assert metrics["base_development_cost"] == pytest.approx(12.5)
    assert metrics["total_development_cost"] == pytest.approx(
        12.5 + metrics["capitalised_interest"],
    )


def test_lease_transaction_calculates_landlord_economics() -> None:
    metrics = _calculate("lease_transaction", {
        "rentable_area": 1_000,
        "term_months": 60,
        "base_rent_monthly": 100_000,
        "annual_escalation_rate": 0.05,
        "free_rent_months": 3,
        "recovery_income_monthly": 10_000,
        "landlord_operating_cost_monthly": 4_000,
        "tenant_improvement_allowance": 500_000,
        "leasing_commission": 200_000,
        "other_landlord_costs": 50_000,
        "discount_rate": 0.10,
        "existing_base_rent_monthly": 90_000,
    })
    assert metrics["gross_contract_rent"] > metrics["collected_base_rent"]
    assert metrics["free_rent_value"] == 300_000
    assert metrics["total_landlord_investment"] == 750_000
    assert metrics["net_present_value"] > 0
    assert metrics["net_effective_rent_per_area_monthly"] > 0
    assert metrics["starting_rent_spread"] == pytest.approx(1 / 9)


def test_lease_downside_stresses_rent_concessions_and_ti() -> None:
    scenarios = dict(_scenario_inputs("lease_transaction", {
        "rentable_area": 1_000,
        "term_months": 60,
        "base_rent_monthly": 100_000,
        "free_rent_months": 3,
        "tenant_improvement_allowance": 500_000,
    }, {}))
    assert scenarios["downside"]["base_rent_monthly"] < 100_000
    assert scenarios["downside"]["free_rent_months"] > 3
    assert scenarios["downside"]["tenant_improvement_allowance"] > 500_000
    assert scenarios["upside"]["base_rent_monthly"] > 100_000


def test_workout_compares_modification_and_enforcement_recovery() -> None:
    metrics = _calculate("workout", {
        "outstanding_principal": 30_000_000,
        "accrued_interest": 1_000_000,
        "collateral_value": 26_000_000,
        "current_noi": 2_500_000,
        "current_annual_debt_service": 3_000_000,
        "modified_annual_rate": 0.08,
        "modified_amort_years": 25,
        "extension_months": 24,
        "borrower_cash_contribution": 2_000_000,
        "enforcement_cost_rate": 0.08,
        "time_to_recovery_months": 18,
        "recovery_discount_rate": 0.12,
        "guarantor_recovery": 500_000,
    })
    assert metrics["total_exposure"] == 31_000_000
    assert metrics["current_ltv"] == pytest.approx(31 / 26)
    assert metrics["current_dscr"] == pytest.approx(2.5 / 3)
    assert metrics["preferred_strategy"] in {"modification", "enforcement"}
    assert 0 <= metrics["recovery_rate"]
    assert 0 <= metrics["loss_severity"] <= 1


def test_workout_downside_reduces_collateral_and_delays_recovery() -> None:
    scenarios = dict(_scenario_inputs("workout", {
        "collateral_value": 30_000_000,
        "current_noi": 3_000_000,
        "time_to_recovery_months": 18,
    }, {}))
    assert scenarios["downside"]["collateral_value"] < 30_000_000
    assert scenarios["downside"]["current_noi"] < 3_000_000
    assert scenarios["downside"]["time_to_recovery_months"] == 24
    assert scenarios["upside"]["time_to_recovery_months"] == 15
