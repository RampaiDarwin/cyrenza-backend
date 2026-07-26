"""Deterministic multi-year CRE acquisition cash-flow projection."""
from __future__ import annotations

from dataclasses import dataclass

from cyrenza.cre.financial_engine import size_loan


@dataclass(frozen=True)
class DebtYear:
    year: int
    opening_balance: float
    interest: float
    principal: float
    debt_service: float
    ending_balance: float


def annual_debt_schedule(
    *,
    loan: float,
    annual_rate: float,
    amort_years: int,
    projection_years: int,
    interest_only: bool = False,
) -> list[DebtYear]:
    """Return annual debt balances from an exact monthly payment schedule."""
    if projection_years < 1:
        return []
    balance = max(float(loan), 0.0)
    monthly_rate = annual_rate / 12
    months = amort_years * 12
    if interest_only:
        monthly_payment = balance * monthly_rate
    elif monthly_rate:
        monthly_payment = (
            balance * monthly_rate * (1 + monthly_rate) ** months
            / ((1 + monthly_rate) ** months - 1)
        )
    else:
        monthly_payment = balance / months
    schedule = []
    for year in range(1, projection_years + 1):
        opening = balance
        interest = 0.0
        principal = 0.0
        for _month in range(12):
            if balance <= 0:
                break
            month_interest = balance * monthly_rate
            month_principal = 0.0 if interest_only else min(
                monthly_payment - month_interest, balance,
            )
            interest += month_interest
            principal += month_principal
            balance -= month_principal
        schedule.append(DebtYear(
            year=year,
            opening_balance=opening,
            interest=interest,
            principal=principal,
            debt_service=interest + principal,
            ending_balance=balance,
        ))
    return schedule


def project_acquisition(
    inputs: dict,
    *,
    initial_loan: float,
    lease_rollovers: list[dict] | None = None,
) -> dict:
    """Project annual property and equity cash flows through sale."""
    hold_years = int(inputs["hold_years"])
    rollovers = lease_rollovers or []
    initial_debt = annual_debt_schedule(
        loan=initial_loan,
        annual_rate=inputs["annual_rate"],
        amort_years=inputs["amort_years"],
        projection_years=hold_years,
        interest_only=inputs["interest_only"],
    )
    years = [
        _property_year(inputs, year=year, lease_rollovers=rollovers)
        for year in range(1, hold_years + 2)
    ]
    refinance_year = inputs.get("refinance_year")
    refinance_schedule: dict[int, DebtYear] = {}
    refinance_proceeds = 0.0
    refinance_new_loan = 0.0
    refinance_costs = 0.0
    if refinance_year:
        old_year = initial_debt[int(refinance_year) - 1]
        refi_noi = years[int(refinance_year) - 1]["net_operating_income"]
        refi_value = refi_noi / inputs["refinance_cap_rate"]
        sizing = size_loan(
            value=refi_value,
            noi=refi_noi,
            max_ltv=inputs["refinance_ltv"],
            min_dscr=inputs["min_dscr"],
            min_debt_yield=inputs["min_debt_yield"],
            annual_rate=inputs["refinance_rate"],
            amort_years=inputs["refinance_amort_years"],
            interest_only=inputs["refinance_interest_only"],
        )
        refinance_new_loan = sizing.max_loan
        refinance_costs = refinance_new_loan * inputs["refinance_cost_rate"]
        refinance_proceeds = (
            refinance_new_loan - old_year.ending_balance - refinance_costs
        )
        replacement = annual_debt_schedule(
            loan=refinance_new_loan,
            annual_rate=inputs["refinance_rate"],
            amort_years=inputs["refinance_amort_years"],
            projection_years=hold_years - int(refinance_year),
            interest_only=inputs["refinance_interest_only"],
        )
        refinance_schedule = {
            int(refinance_year) + row.year: row for row in replacement
        }

    debt_rows = []
    for year in range(1, hold_years + 1):
        source = refinance_schedule.get(year) or initial_debt[year - 1]
        debt_rows.append({
            "year": year,
            "facility": "refinance" if year in refinance_schedule else "acquisition",
            "opening_balance": source.opening_balance,
            "interest": source.interest,
            "principal": source.principal,
            "debt_service": source.debt_service,
            "ending_balance": source.ending_balance,
        })

    terminal_noi = years[-1]["net_operating_income"]
    gross_sale_price = terminal_noi / inputs["exit_cap_rate"]
    sale_costs = gross_sale_price * inputs["sale_cost_rate"]
    net_sale_before_debt = gross_sale_price - sale_costs
    ending_debt = debt_rows[-1]["ending_balance"] if debt_rows else 0.0
    initial_cost = (
        inputs["purchase_price"] + inputs["closing_costs"]
        + inputs["upfront_capex"]
    )
    initial_equity = (
        initial_cost + inputs["financing_fees"] - initial_loan
    )
    unlevered_cash_flows = [-initial_cost]
    levered_cash_flows = [-initial_equity]
    cash_flow_rows = []
    for index, year_row in enumerate(years[:-1], start=1):
        unlevered = year_row["cash_flow_before_debt"]
        debt_service = debt_rows[index - 1]["debt_service"]
        refi = refinance_proceeds if index == refinance_year else 0.0
        sale = net_sale_before_debt if index == hold_years else 0.0
        debt_payoff = ending_debt if index == hold_years else 0.0
        levered = unlevered - debt_service + refi + sale - debt_payoff
        unlevered_total = unlevered + sale
        unlevered_cash_flows.append(unlevered_total)
        levered_cash_flows.append(levered)
        cash_flow_rows.append({
            **year_row,
            "year": index,
            "debt_service": debt_service,
            "refinance_net_proceeds": refi,
            "net_sale_proceeds_before_debt": sale,
            "debt_payoff": debt_payoff,
            "unlevered_cash_flow": unlevered_total,
            "levered_cash_flow": levered,
        })
    return {
        "cash_flow": cash_flow_rows,
        "debt_schedule": debt_rows,
        "lease_rollover": _rollover_projection(inputs, rollovers),
        "lease_rollover_records": rollovers,
        "unlevered_cash_flows": unlevered_cash_flows,
        "levered_cash_flows": levered_cash_flows,
        "unlevered_irr": _safe_irr(unlevered_cash_flows),
        "levered_irr": _safe_irr(levered_cash_flows),
        "equity_multiple": _equity_multiple(levered_cash_flows),
        "gross_sale_price": gross_sale_price,
        "sale_costs": sale_costs,
        "net_sale_proceeds": net_sale_before_debt - ending_debt,
        "exit_noi": terminal_noi,
        "ending_debt_balance": ending_debt,
        "refinance_new_loan": refinance_new_loan,
        "refinance_costs": refinance_costs,
        "refinance_net_proceeds": refinance_proceeds,
    }


def _property_year(inputs: dict, *, year: int, lease_rollovers: list[dict]) -> dict:
    gpr = inputs["gpr_annual"] * (1 + inputs["rent_growth_rate"]) ** (year - 1)
    other_income = inputs["other_income"] * (
        1 + inputs["other_income_growth_rate"]
    ) ** (year - 1)
    rollover = _rollover_for_year(inputs, lease_rollovers, year)
    vacancy_loss = gpr * inputs["vacancy_rate"]
    effective_income = gpr + other_income - vacancy_loss - rollover["downtime_loss"]
    fixed_opex = sum(inputs[key] for key in (
        "opex_taxes", "opex_insurance", "opex_utilities",
        "opex_maintenance", "opex_other", "reserves",
    )) * (1 + inputs["expense_growth_rate"]) ** (year - 1)
    management_fee = effective_income * inputs["mgmt_fee_rate"]
    operating_expenses = fixed_opex + management_fee
    noi = effective_income - operating_expenses
    recurring_capex = inputs["recurring_capex_annual"] * (
        1 + inputs["expense_growth_rate"]
    ) ** (year - 1)
    cash_before_debt = (
        noi - recurring_capex - rollover["tenant_improvements"]
        - rollover["leasing_commissions"]
    )
    return {
        "gross_potential_rent": gpr,
        "other_income": other_income,
        "vacancy_loss": vacancy_loss,
        "rollover_downtime_loss": rollover["downtime_loss"],
        "effective_gross_income": effective_income,
        "operating_expenses": operating_expenses,
        "net_operating_income": noi,
        "tenant_improvements": rollover["tenant_improvements"],
        "leasing_commissions": rollover["leasing_commissions"],
        "recurring_capex": recurring_capex,
        "cash_flow_before_debt": cash_before_debt,
    }


def _rollover_projection(inputs: dict, rollovers: list[dict]) -> list[dict]:
    return [
        {"year": year, **_rollover_for_year(inputs, rollovers, year)}
        for year in range(1, int(inputs["hold_years"]) + 1)
    ]


def _rollover_for_year(inputs: dict, rollovers: list[dict], year: int) -> dict:
    rows = [row for row in rollovers if row["year"] == year]
    expiring_rent = sum(float(row.get("annual_rent") or 0) for row in rows)
    expiring_area = sum(float(row.get("rentable_area") or 0) for row in rows)
    market_rent = sum(
        float(row.get("market_rent_annual") or row.get("annual_rent") or 0)
        for row in rows
    ) * (1 + inputs["market_rent_growth_rate"]) ** (year - 1)
    nonrenewal = 1 - inputs["renewal_probability"]
    downtime_loss = market_rent * nonrenewal * min(
        inputs["downtime_months"] / 12, 1,
    )
    tenant_improvements = expiring_area * inputs["tenant_improvements_per_area"]
    leasing_commissions = market_rent * inputs["leasing_commission_rate"]
    return {
        "expiring_lease_count": len(rows),
        "expiring_rent": expiring_rent,
        "expiring_area": expiring_area,
        "market_rent": market_rent,
        "renewal_probability": inputs["renewal_probability"],
        "downtime_months": inputs["downtime_months"],
        "downtime_loss": downtime_loss,
        "tenant_improvements": tenant_improvements,
        "leasing_commissions": leasing_commissions,
    }


def _safe_irr(cash_flows: list[float]) -> float | None:
    if not any(value < 0 for value in cash_flows):
        return None
    if not any(value > 0 for value in cash_flows):
        return None
    def npv(rate):
        return sum(value / (1 + rate) ** period for period, value in enumerate(cash_flows))

    low = -0.9999
    high = 1.0
    low_value = npv(low)
    high_value = npv(high)
    while low_value * high_value > 0 and high < 1024:
        high = high * 2 + 1
        high_value = npv(high)
    if low_value * high_value > 0:
        return None
    for _iteration in range(200):
        midpoint = (low + high) / 2
        value = npv(midpoint)
        if abs(value) < 0.01:
            return midpoint
        if low_value * value <= 0:
            high = midpoint
        else:
            low = midpoint
            low_value = value
    return (low + high) / 2


def _equity_multiple(cash_flows: list[float]) -> float | None:
    invested = -sum(value for value in cash_flows if value < 0)
    if not invested:
        return None
    return sum(value for value in cash_flows if value > 0) / invested


__all__ = ["annual_debt_schedule", "project_acquisition"]
