"""Deterministic professional-depth calculations for non-acquisition Deals.

These functions consume only explicit assumptions and governed Review rows.
They expose schedules and comparisons; they never make the investment, credit,
legal, tax, or committee decision represented by the work.
"""
from __future__ import annotations

import math
from copy import deepcopy
from typing import Any

from cyrenza.cre.financial_engine import (
    annual_debt_service,
    debt_yield,
    dscr,
    irr,
    size_loan,
)

TRANSACTION_DEPTH_CONTRACTS: dict[str, dict[str, Any]] = {
    "acquisition": {
        "review_tables": (),
        "outputs": (
            "rebuilt property economics", "debt sizing", "hold cash flow",
            "lease rollover", "exit and returns", "decision materials",
        ),
        "excluded_authority": ("investment approval",),
    },
    "refinance": {
        "review_tables": ("debt-terms", "workout-covenants"),
        "outputs": (
            "current debt position", "lender comparison", "constraint sizing",
            "payoff and net proceeds", "covenant position",
        ),
        "excluded_authority": ("credit approval", "binding legal interpretation"),
    },
    "debt_placement": {
        "review_tables": ("debt-terms",),
        "outputs": (
            "multi-lender comparison", "constraint sizing", "all-in cost",
            "net proceeds", "term trade-offs",
        ),
        "excluded_authority": ("lender commitment", "credit approval"),
    },
    "development": {
        "review_tables": (
            "development-budget", "development-programme", "draw-schedule",
            "development-absorption",
        ),
        "outputs": (
            "monthly construction schedule", "draw and equity schedule",
            "capitalised interest", "cost to complete", "lease-up",
            "stabilised value and returns",
        ),
        "excluded_authority": (
            "construction certification", "planning approval", "funding approval",
        ),
    },
    "lease_transaction": {
        "review_tables": ("lease-proposals",),
        "outputs": (
            "proposal comparison", "landlord NPV", "tenant occupancy cost",
            "concessions and effective rent", "term cash flow",
        ),
        "excluded_authority": ("lease execution", "binding legal interpretation"),
    },
    "disposition": {
        "review_tables": ("disposition-bids",),
        "outputs": (
            "bid comparison", "net proceeds", "time-adjusted proceeds",
            "conditions and certainty", "realised equity reconstruction",
        ),
        "excluded_authority": ("bid acceptance", "tax opinion"),
    },
    "workout": {
        "review_tables": ("debt-terms", "workout-covenants", "workout-remedies"),
        "outputs": (
            "exposure", "covenant position", "modification economics",
            "recovery alternatives", "loss severity",
        ),
        "excluded_authority": (
            "legal remedies advice", "enforcement instruction", "credit approval",
        ),
    },
    "asset_review": {
        "review_tables": ("asset-performance", "capital-plan"),
        "outputs": (
            "actual-versus-budget", "capital plan", "hold cash flow",
            "sell proceeds", "refinance liquidity", "alternative economics",
        ),
        "excluded_authority": ("hold/sell/refinance decision",),
    },
}


def depth_contract(deal_type: str) -> dict[str, Any]:
    try:
        return deepcopy(TRANSACTION_DEPTH_CONTRACTS[deal_type])
    except KeyError as exc:
        raise ValueError(f"Unsupported transaction depth contract: {deal_type}") from exc


def deepen_transaction_analysis(
    deal_type: str,
    values: dict[str, Any],
    baseline: dict[str, Any],
) -> dict[str, Any]:
    """Add transaction-native schedules and comparisons to base metrics."""
    tables = dict(values.get("professional_inputs") or {})
    if deal_type in {"refinance", "debt_placement"}:
        detail = _debt_comparison(
            values,
            tables,
            refinance=deal_type == "refinance",
        )
    elif deal_type == "development":
        detail = _development_schedule(values, tables)
    elif deal_type == "lease_transaction":
        detail = _lease_comparison(values, list(tables.get("lease-proposals") or []))
    elif deal_type == "disposition":
        detail = _disposition_comparison(
            values, list(tables.get("disposition-bids") or []),
        )
    elif deal_type == "workout":
        detail = _workout_comparison(values, tables, baseline)
    elif deal_type == "asset_review":
        detail = _asset_alternatives(values, tables, baseline)
    else:
        return baseline

    result = dict(baseline)
    result.update(detail["summary"])
    result["analysis_detail"] = detail["detail"]
    result["responsibility_boundary"] = {
        "calculation_owner": "cyrenza_deterministic_engine",
        "final_authority": "human",
        "excluded_authority": list(
            TRANSACTION_DEPTH_CONTRACTS[deal_type]["excluded_authority"]
        ),
    }
    return result


def _professional_rows(tables: dict[str, Any], table_name: str) -> list[dict[str, Any]]:
    return [dict(row) for row in tables.get(table_name) or [] if isinstance(row, dict)]


def _development_schedule(
    values: dict[str, Any], tables: dict[str, Any],
) -> dict[str, Any]:
    land = _float(values.get("land_cost"))
    hard = _float(values.get("hard_costs"))
    soft = _float(values.get("soft_costs"))
    financing = _float(values.get("financing_costs"))
    contingency = hard * _float(values.get("contingency_rate"), 0.05)
    developer_fee = _float(values.get("developer_fee"))
    base_cost = land + hard + soft + financing + contingency + developer_fee
    ltc = _float(values.get("construction_ltc"), 0.65)
    annual_rate = _float(values.get("construction_annual_rate"), 0.10)
    construction_months = max(1, int(values.get("construction_months") or 24))
    lease_up_months = max(0, int(values.get("lease_up_months") or 12))
    initial_occupancy = _bounded(values.get("initial_occupancy_rate"), 0.0)
    stabilized_occupancy = max(
        0.01, _bounded(values.get("stabilized_occupancy_rate"), 0.95),
    )
    draw_rows = _professional_rows(tables, "draw-schedule")
    cost_draws = _draw_curve(base_cost, construction_months, draw_rows)
    monthly_rate = annual_rate / 12
    schedule: list[dict[str, Any]] = []
    loan_balance = 0.0
    total_equity = 0.0
    interest_carry = 0.0
    stabilized_noi = _float(values.get("stabilized_noi"))
    total_months = construction_months + lease_up_months
    for month in range(1, total_months + 1):
        cost_draw = cost_draws[month - 1] if month <= construction_months else 0.0
        loan_advance = cost_draw * ltc
        equity = cost_draw - loan_advance
        interest = (loan_balance + loan_advance / 2) * monthly_rate
        loan_balance += loan_advance + interest
        interest_carry += interest
        total_equity += equity
        if month <= construction_months:
            occupancy = initial_occupancy
        elif lease_up_months:
            elapsed = month - construction_months
            occupancy = initial_occupancy + (
                stabilized_occupancy - initial_occupancy
            ) * min(1.0, elapsed / lease_up_months)
        else:
            occupancy = stabilized_occupancy
        noi = (
            stabilized_noi / 12 * occupancy / stabilized_occupancy
            if month > construction_months else 0.0
        )
        schedule.append({
            "month": month,
            "phase": "construction" if month <= construction_months else "lease_up",
            "cost_draw": cost_draw,
            "loan_advance": loan_advance,
            "equity_contribution": equity,
            "capitalised_interest": interest,
            "closing_loan_balance": loan_balance,
            "occupancy": occupancy,
            "monthly_noi": noi,
        })

    budget_rows = _professional_rows(tables, "development-budget")
    revised_budget = sum(_float(row.get("revised_budget")) for row in budget_rows)
    paid_to_date = sum(_float(row.get("paid_to_date")) for row in budget_rows)
    reported_cost_to_complete = sum(
        _float(row.get("cost_to_complete")) for row in budget_rows
    )
    forecast_final_cost = sum(
        _float(row.get("forecast_final_cost")) for row in budget_rows
    )
    total_cost = base_cost + interest_carry
    cap_rate = _float(values.get("stabilized_cap_rate"), 0.07)
    stabilized_value = stabilized_noi / cap_rate if cap_rate else None
    return {
        "summary": {
            "base_development_cost": base_cost,
            "total_development_cost": total_cost,
            "contingency": contingency,
            "capitalised_interest": interest_carry,
            "construction_loan": loan_balance,
            "equity_required": total_equity,
            "loan_to_cost": loan_balance / total_cost if total_cost else None,
            "cost_per_area": (
                total_cost / _float(values.get("total_area"))
                if _float(values.get("total_area")) else None
            ),
            "cost_to_complete": (
                reported_cost_to_complete
                if reported_cost_to_complete
                else (
                    max(0.0, revised_budget - paid_to_date)
                    if revised_budget
                    else max(
                        0.0,
                        total_cost
                        - _float(values.get("development_paid_to_date")),
                    )
                )
            ),
            "forecast_budget_variance": (
                forecast_final_cost - revised_budget
                if forecast_final_cost and revised_budget else None
            ),
            "yield_on_cost": stabilized_noi / total_cost if total_cost else None,
            "stabilized_value": stabilized_value,
            "development_spread": (
                stabilized_noi / total_cost - cap_rate if total_cost else None
            ),
            "stabilization_month": total_months,
        },
        "detail": {
            "development_monthly": schedule,
            "budget_reconciliation": {
                "revised_budget": revised_budget or None,
                "paid_to_date": paid_to_date or None,
                "reported_cost_to_complete": reported_cost_to_complete or None,
                "forecast_final_cost": forecast_final_cost or None,
            },
            "programme": _professional_rows(tables, "development-programme"),
            "absorption": _professional_rows(tables, "development-absorption"),
        },
    }


def _draw_curve(
    total_cost: float, months: int, draw_rows: list[dict[str, Any]],
) -> list[float]:
    observed = [
        _float(row.get("funded") or row.get("approved") or row.get("requested"))
        for row in draw_rows[:months]
    ]
    if observed and sum(observed) > 0:
        observed += [0.0] * (months - len(observed))
        remaining = max(0.0, total_cost - sum(observed))
        open_months = [index for index, amount in enumerate(observed) if amount == 0]
        if open_months:
            allocation = remaining / len(open_months)
            for index in open_months:
                observed[index] = allocation
        elif remaining:
            observed[-1] += remaining
        return observed
    weights = [math.sin(math.pi * (month - 0.5) / months) for month in range(1, months + 1)]
    total_weight = sum(weights)
    return [total_cost * weight / total_weight for weight in weights]


def _debt_comparison(
    values: dict[str, Any], tables: dict[str, Any], *, refinance: bool,
) -> dict[str, Any]:
    rows = _professional_rows(tables, "debt-terms")
    if not rows:
        rows = [{
            "facility": "Requested terms",
            "lender": None,
            "loan_amount": values.get("requested_loan_amount"),
            "interest_rate": values.get("annual_rate"),
            "amortisation_years": values.get("amort_years"),
            "max_ltv": values.get("max_ltv"),
            "min_dscr": values.get("min_dscr"),
            "min_debt_yield": values.get("min_debt_yield"),
            "origination_fee_rate": values.get("origination_fee_rate"),
            "loan_term_years": values.get("loan_term_years"),
            "certainty": "unassessed",
        }]
    value = _float(values.get("property_value") or values.get("target_price"))
    noi = _float(values.get("noi"))
    existing = _float(values.get("current_debt_balance")) if refinance else 0.0
    options: list[dict[str, Any]] = []
    for position, row in enumerate(rows, start=1):
        annual_rate = _float(row.get("interest_rate"), _float(values.get("annual_rate")))
        amort_years = int(row.get("amortisation_years") or values.get("amort_years") or 25)
        max_ltv = _float(row.get("max_ltv"), _float(values.get("max_ltv"), 0.65))
        min_dscr = _float(row.get("min_dscr"), _float(values.get("min_dscr"), 1.25))
        min_dy = _float(
            row.get("min_debt_yield"), _float(values.get("min_debt_yield"), 0.10),
        )
        interest_only = int(row.get("interest_only_months") or 0) > 0
        sizing = size_loan(
            value=value,
            noi=noi,
            max_ltv=max_ltv,
            min_dscr=min_dscr,
            min_debt_yield=min_dy,
            annual_rate=annual_rate,
            amort_years=amort_years,
            interest_only=interest_only,
        )
        offered = _float(
            row.get("loan_amount"),
            _float(values.get("requested_loan_amount"), sizing.max_loan),
        )
        executable = min(offered or sizing.max_loan, sizing.max_loan)
        debt_service = annual_debt_service(
            executable, annual_rate, amort_years, interest_only,
        )
        origination_rate = _float(
            row.get("origination_fee_rate"),
            _float(values.get("origination_fee_rate"), 0.01),
        )
        exit_rate = _float(row.get("exit_fee_rate"))
        legal_fees = _float(row.get("legal_fees"))
        reserves = _float(row.get("reserves"))
        upfront_fees = executable * origination_rate + legal_fees
        exit_fees = executable * exit_rate
        term_years = max(1, int(row.get("loan_term_years") or values.get("loan_term_years") or 5))
        all_in_rate = (
            annual_rate + (upfront_fees + exit_fees) / executable / term_years
            if executable else None
        )
        option = {
            "rank": position,
            "facility": row.get("facility") or f"Option {position}",
            "lender": row.get("lender"),
            "offered_loan": offered,
            "executable_loan": executable,
            "binding_constraint": sizing.binding_constraint,
            "annual_rate": annual_rate,
            "all_in_cost_rate": all_in_rate,
            "annual_debt_service": debt_service,
            "ltv": executable / value if value else None,
            "dscr": dscr(noi, debt_service) if debt_service else None,
            "debt_yield": debt_yield(noi, executable) if executable else None,
            "upfront_fees": upfront_fees,
            "exit_fees": exit_fees,
            "reserves": reserves,
            "existing_debt_payoff": existing,
            "net_proceeds": executable - existing - upfront_fees - reserves,
            "term_years": term_years,
            "prepayment": row.get("prepayment"),
            "recourse": row.get("recourse"),
            "certainty": row.get("certainty"),
            "execution_days": row.get("execution_days"),
            "offered_amount_compliant": offered <= sizing.max_loan + 0.01,
        }
        options.append(option)

    objective = str(values.get("debt_placement_objective") or "maximize_net_proceeds")
    if objective == "minimize_all_in_cost":
        options.sort(key=lambda row: (
            row["all_in_cost_rate"] is None,
            row["all_in_cost_rate"] or math.inf,
        ))
    elif objective == "fastest_execution":
        options.sort(key=lambda row: (row["execution_days"] is None, row["execution_days"] or math.inf))
    else:
        options.sort(key=lambda row: row["net_proceeds"], reverse=True)
    for rank, option in enumerate(options, start=1):
        option["rank"] = rank
    selected = options[0]
    covenants = (
        _professional_rows(tables, "workout-covenants") if refinance else []
    )
    breached = [
        row for row in covenants
        if str(row.get("status") or "").lower()
        in {"breach", "breached", "default", "failed"}
    ]
    return {
        "summary": {
            "recommended_loan": selected["executable_loan"],
            "selected_lender": selected["lender"],
            "selected_facility": selected["facility"],
            "selected_all_in_cost_rate": selected["all_in_cost_rate"],
            "annual_debt_service": selected["annual_debt_service"],
            "actual_ltv": selected["ltv"],
            "dscr": selected["dscr"],
            "debt_yield": selected["debt_yield"],
            "net_proceeds": selected["net_proceeds"],
            "lender_option_count": len(options),
            "optimization_objective": objective,
            "covenant_count": len(covenants),
            "breached_covenant_count": len(breached),
        },
        "detail": {
            "lender_comparison": options,
            "covenant_position": covenants,
            "selection_basis": (
                "Economic ordering under the stated objective; it is not a lender commitment or credit decision."
            ),
        },
    }


def _lease_comparison(
    values: dict[str, Any], proposals: list[dict[str, Any]],
) -> dict[str, Any]:
    if not proposals:
        proposals = [{key: values.get(key) for key in (
            "rentable_area", "term_months", "base_rent_monthly",
            "annual_escalation_rate", "free_rent_months",
            "tenant_improvement_allowance", "leasing_commission",
        )}]
        proposals[0]["tenant"] = "Current proposal"
    options = [_lease_option({**values, **proposal}, position) for position, proposal in enumerate(proposals, start=1)]
    perspective = str(values.get("lease_perspective") or "landlord")
    if perspective == "tenant":
        options.sort(key=lambda row: row["tenant_present_value_occupancy_cost"])
    else:
        options.sort(key=lambda row: row["landlord_net_present_value"], reverse=True)
    for rank, option in enumerate(options, start=1):
        option["rank"] = rank
    selected = options[0]
    return {
        "summary": {
            "selected_proposal": selected["proposal"],
            "lease_perspective": perspective,
            "net_present_value": selected["landlord_net_present_value"],
            "tenant_present_value_occupancy_cost": selected[
                "tenant_present_value_occupancy_cost"
            ],
            "net_effective_rent_monthly": selected["landlord_net_effective_rent_monthly"],
            "tenant_effective_occupancy_cost_monthly": selected[
                "tenant_effective_occupancy_cost_monthly"
            ],
            "proposal_count": len(options),
        },
        "detail": {
            "lease_proposal_comparison": options,
            "selection_basis": (
                f"Ordered for the {perspective}; execution and legal interpretation remain human."
            ),
        },
    }


def _lease_option(values: dict[str, Any], position: int) -> dict[str, Any]:
    term = max(1, int(values.get("term_months") or 1))
    rent = _float(values.get("base_rent_monthly"))
    escalation = _float(values.get("annual_escalation_rate"), 0.03)
    free = min(term, int(values.get("free_rent_months") or 0))
    recoveries = _float(values.get("recovery_income_monthly"))
    landlord_opex = _float(values.get("landlord_operating_cost_monthly"))
    ti_allowance = _float(values.get("tenant_improvement_allowance"))
    upfront_landlord = ti_allowance + _float(values.get("leasing_commission")) + _float(
        values.get("other_landlord_costs")
    )
    landlord_rate = _float(values.get("discount_rate"), 0.10)
    tenant_rate = _float(values.get("tenant_discount_rate"), landlord_rate)
    tenant_opex = _float(values.get("tenant_operating_cost_monthly"))
    tenant_upfront = _float(values.get("tenant_upfront_costs")) + max(
        0.0, _float(values.get("tenant_improvement_cost")) - ti_allowance,
    )
    scheduled = [rent * (1 + escalation) ** (month // 12) for month in range(term)]
    collected = [0.0 if month < free else amount for month, amount in enumerate(scheduled)]
    landlord_cf = [amount + recoveries - landlord_opex for amount in collected]
    tenant_cost = [amount + recoveries + tenant_opex for amount in collected]
    landlord_monthly_rate = (1 + landlord_rate) ** (1 / 12) - 1
    tenant_monthly_rate = (1 + tenant_rate) ** (1 / 12) - 1
    landlord_npv = -upfront_landlord + sum(
        amount / (1 + landlord_monthly_rate) ** (month + 1)
        for month, amount in enumerate(landlord_cf)
    )
    tenant_pv = tenant_upfront + sum(
        amount / (1 + tenant_monthly_rate) ** (month + 1)
        for month, amount in enumerate(tenant_cost)
    )
    return {
        "rank": position,
        "proposal": values.get("tenant") or values.get("space") or f"Proposal {position}",
        "rentable_area": _float(values.get("rentable_area")),
        "term_months": term,
        "gross_contract_rent": sum(scheduled),
        "free_rent_value": sum(scheduled[:free]),
        "landlord_investment": upfront_landlord,
        "landlord_net_present_value": landlord_npv,
        "landlord_net_effective_rent_monthly": (
            (sum(collected) - upfront_landlord) / term
        ),
        "tenant_upfront_cost": tenant_upfront,
        "tenant_present_value_occupancy_cost": tenant_pv,
        "tenant_effective_occupancy_cost_monthly": tenant_pv / term,
        "proposal_status": values.get("proposal_status"),
    }


def _disposition_comparison(
    values: dict[str, Any], bids: list[dict[str, Any]],
) -> dict[str, Any]:
    if not bids:
        bids = [{
            "bidder": "Assumed sale",
            "gross_price": values.get("sale_price"),
            "adjustments": 0,
            "diligence_days": 0,
            "financing_condition": False,
            "certainty": "unassessed",
        }]
    debt = _float(values.get("current_debt_balance"))
    capex = _float(values.get("disposition_capex"))
    taxes = _float(values.get("taxes_on_sale"))
    sale_cost_rate = _float(values.get("sale_cost_rate"), 0.02)
    annual_discount = _float(values.get("sale_process_discount_rate"), 0.10)
    daily_carry = _float(values.get("monthly_carry_cost")) / 30
    options = []
    for position, bid in enumerate(bids, start=1):
        gross = _float(bid.get("gross_price"), _float(values.get("sale_price")))
        adjustments = _float(bid.get("adjustments"))
        stated_net = bid.get("net_price")
        contractual_net = _float(stated_net) if stated_net is not None else gross - adjustments
        sale_costs = gross * sale_cost_rate
        days = max(0, int(bid.get("diligence_days") or 0))
        net = contractual_net - sale_costs - capex - taxes - debt - daily_carry * days
        time_adjusted = net / ((1 + annual_discount) ** (days / 365))
        options.append({
            "rank": position,
            "bidder": bid.get("bidder") or f"Bid {position}",
            "round": bid.get("round"),
            "gross_price": gross,
            "adjustments": adjustments,
            "sale_costs": sale_costs,
            "debt_repayment": debt,
            "economic_net_proceeds": net,
            "time_adjusted_net_proceeds": time_adjusted,
            "diligence_days": days,
            "financing_condition": bool(bid.get("financing_condition")),
            "target_close_date": bid.get("target_close_date"),
            "certainty": bid.get("certainty"),
        })
    objective = str(values.get("disposition_objective") or "highest_time_adjusted_net")
    if objective == "fastest_close":
        options.sort(key=lambda row: row["diligence_days"])
    elif objective == "highest_stated_net":
        options.sort(key=lambda row: row["economic_net_proceeds"], reverse=True)
    else:
        options.sort(key=lambda row: row["time_adjusted_net_proceeds"], reverse=True)
    for rank, option in enumerate(options, start=1):
        option["rank"] = rank
    selected = options[0]
    initial_equity = _float(values.get("initial_equity_invested"))
    prior_distributions = _float(values.get("prior_distributions"))
    holding_years = _float(values.get("holding_period_years"))
    total_distributions = prior_distributions + selected["economic_net_proceeds"]
    multiple = total_distributions / initial_equity if initial_equity else None
    annualized = (
        multiple ** (1 / holding_years) - 1
        if multiple is not None and multiple >= 0 and holding_years > 0 else None
    )
    return {
        "summary": {
            "selected_bidder": selected["bidder"],
            "gross_sale_price": selected["gross_price"],
            "net_sale_proceeds": selected["economic_net_proceeds"],
            "time_adjusted_net_proceeds": selected["time_adjusted_net_proceeds"],
            "bid_count": len(options),
            "disposition_objective": objective,
            "realized_equity_multiple": multiple,
            "annualized_equity_return": annualized,
        },
        "detail": {
            "bid_comparison": options,
            "realized_return_reconstruction": {
                "initial_equity_invested": initial_equity or None,
                "prior_distributions": prior_distributions or None,
                "holding_period_years": holding_years or None,
                "total_distributions": total_distributions if initial_equity else None,
            },
        },
    }


def _workout_comparison(
    values: dict[str, Any], tables: dict[str, Any], baseline: dict[str, Any],
) -> dict[str, Any]:
    exposure = _float(baseline.get("total_exposure"))
    discount_rate = _float(values.get("recovery_discount_rate"), 0.12)
    strategies: list[dict[str, Any]] = [
        {
            "strategy": "modification",
            "gross_recovery": _float(baseline.get("modification_recovery_value")),
            "costs": 0.0,
            "time_to_recovery_months": int(values.get("extension_months") or 0),
            "source": "deterministic_modification",
        },
        {
            "strategy": "enforcement",
            "gross_recovery": _float(baseline.get("enforcement_gross_recovery")),
            "costs": _float(baseline.get("enforcement_costs")),
            "time_to_recovery_months": int(values.get("time_to_recovery_months") or 0),
            "source": "deterministic_collateral_recovery",
        },
    ]
    for row in _professional_rows(tables, "workout-remedies"):
        strategies.append({
            "strategy": row.get("strategy"),
            "gross_recovery": _float(row.get("gross_recovery")),
            "costs": _float(row.get("costs")),
            "time_to_recovery_months": int(row.get("time_to_recovery_months") or 0),
            "execution_risk": row.get("execution_risk"),
            "source": "reviewed_remedy",
        })
    for strategy in strategies:
        months = float(strategy["time_to_recovery_months"])
        net = float(strategy["gross_recovery"]) - float(strategy["costs"])
        strategy["net_recovery"] = net
        strategy["discounted_net_recovery"] = net / (
            (1 + discount_rate) ** (months / 12)
        )
        strategy["recovery_rate"] = net / exposure if exposure else None
        strategy["loss_severity"] = max(0.0, exposure - net) / exposure if exposure else None
    strategies.sort(
        key=lambda row: float(row["discounted_net_recovery"]), reverse=True,
    )
    for rank, strategy in enumerate(strategies, start=1):
        strategy["economic_rank"] = rank
    selected = strategies[0]
    covenants = _professional_rows(tables, "workout-covenants")
    breached = [
        row for row in covenants
        if str(row.get("status") or "").lower() in {"breach", "breached", "default", "failed"}
    ]
    return {
        "summary": {
            "preferred_strategy": selected["strategy"],
            "preferred_recovery": selected["discounted_net_recovery"],
            "recovery_rate": selected["recovery_rate"],
            "loss_severity": selected["loss_severity"],
            "strategy_count": len(strategies),
            "covenant_count": len(covenants),
            "breached_covenant_count": len(breached),
            "legal_scope_status": "economic_comparison_only",
        },
        "detail": {
            "recovery_alternatives": strategies,
            "covenant_position": covenants,
            "legal_boundary": (
                "Cyrenza compares supplied economic assumptions. Jurisdiction-specific remedies, servicing duties and enforcement advice are excluded."
            ),
        },
    }


def _asset_alternatives(
    values: dict[str, Any], tables: dict[str, Any], baseline: dict[str, Any],
) -> dict[str, Any]:
    noi = _float(values.get("noi") or baseline.get("net_operating_income"))
    cap_rate = _float(values.get("cap_rate"), 0.085)
    current_value = _float(values.get("property_value"), noi / cap_rate if cap_rate else 0)
    debt = _float(values.get("current_debt_balance"))
    years = max(1, int(values.get("hold_years") or 5))
    growth = _float(values.get("asset_noi_growth_rate"), 0.03)
    annual_capex = _float(values.get("asset_capex_annual"))
    exit_cap = _float(values.get("asset_exit_cap_rate"), cap_rate + 0.005)
    sale_cost_rate = _float(values.get("asset_sale_cost_rate"), 0.02)
    discount_rate = _float(values.get("asset_discount_rate"), 0.10)
    initial_equity = max(0.0, current_value - debt)
    debt_rate = _float(values.get("annual_rate"), 0.10)
    debt_amort_years = max(1, int(values.get("amort_years") or 25))
    debt_interest_only = bool(values.get("interest_only"))
    current_debt_service = annual_debt_service(
        debt, debt_rate, debt_amort_years, debt_interest_only,
    ) if debt else 0.0
    exit_debt_balance = _remaining_loan_balance(
        debt,
        annual_rate=debt_rate,
        amort_years=debt_amort_years,
        elapsed_years=years,
        interest_only=debt_interest_only,
    )
    cash_flows = [-initial_equity]
    annual = []
    for year in range(1, years + 1):
        year_noi = noi * (1 + growth) ** (year - 1)
        cash = year_noi - annual_capex - current_debt_service
        exit_value = None
        if year == years:
            forward_noi = noi * (1 + growth) ** years
            exit_value = forward_noi / exit_cap if exit_cap else 0.0
            cash += exit_value * (1 - sale_cost_rate) - exit_debt_balance
        cash_flows.append(cash)
        annual.append({
            "year": year,
            "noi": year_noi,
            "capital_expenditure": annual_capex,
            "annual_debt_service": current_debt_service,
            "exit_value": exit_value,
            "equity_cash_flow": cash,
        })
    hold_irr = irr(cash_flows) if initial_equity else None
    hold_npv = sum(
        cash / (1 + discount_rate) ** year
        for year, cash in enumerate(cash_flows)
    )
    sell_now = current_value * (1 - sale_cost_rate) - debt
    refi_ltv = _float(values.get("max_ltv"), 0.65)
    refi_rate = _float(values.get("refinance_rate"), debt_rate)
    refi_amort = max(1, int(values.get("refinance_amort_years") or debt_amort_years))
    refi_io = bool(values.get("refinance_interest_only"))
    refi_sizing = size_loan(
        value=current_value,
        noi=noi,
        max_ltv=refi_ltv,
        min_dscr=_float(values.get("min_dscr"), 1.25),
        min_debt_yield=_float(values.get("min_debt_yield"), 0.10),
        annual_rate=refi_rate,
        amort_years=refi_amort,
        interest_only=refi_io,
    )
    refi_loan = refi_sizing.max_loan
    refi_fees = refi_loan * _float(values.get("origination_fee_rate"), 0.01)
    refi_liquidity = max(0.0, refi_loan - debt - refi_fees)
    performance = _professional_rows(tables, "asset-performance")
    capital_plan = _professional_rows(tables, "capital-plan")
    budget_total = sum(_float(row.get("budget")) for row in performance)
    actual_total = sum(_float(row.get("actual")) for row in performance)
    capex_forecast = sum(
        _float(row.get("forecast_final_cost") or row.get("approved_budget"))
        for row in capital_plan
    )
    return {
        "summary": {
            "hold_irr": hold_irr,
            "hold_npv": hold_npv,
            "sell_now_net_proceeds": sell_now,
            "refinance_loan": refi_loan,
            "refinance_liquidity": refi_liquidity,
            "refinance_binding_constraint": refi_sizing.binding_constraint,
            "current_annual_debt_service": current_debt_service,
            "exit_debt_balance": exit_debt_balance,
            "performance_budget": budget_total or None,
            "performance_actual": actual_total or None,
            "performance_variance": (
                actual_total - budget_total if performance else None
            ),
            "capital_plan_forecast": capex_forecast or None,
        },
        "detail": {
            "hold_cash_flow": annual,
            "alternatives": [
                {"alternative": "hold", "npv": hold_npv, "irr": hold_irr},
                {"alternative": "sell_now", "net_proceeds": sell_now},
                {
                    "alternative": "refinance",
                    "new_loan": refi_loan,
                    "net_liquidity": refi_liquidity,
                    "retained_equity": current_value - refi_loan,
                    "binding_constraint": refi_sizing.binding_constraint,
                    "ltv": refi_loan / current_value if current_value else None,
                    "debt_yield": debt_yield(noi, refi_loan) if refi_loan else None,
                    "dscr": dscr(
                        noi,
                        annual_debt_service(
                            refi_loan, refi_rate, refi_amort, refi_io,
                        ),
                    ) if refi_loan else None,
                },
            ],
            "actual_vs_budget": performance,
            "capital_plan": capital_plan,
            "comparison_boundary": (
                "The alternatives expose unlike economic consequences; Cyrenza does not convert them into an autonomous hold/sell/refinance decision."
            ),
        },
    }


def _float(value: Any, default: float = 0.0) -> float:
    if value is None or value == "":
        return float(default)
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _bounded(value: Any, default: float) -> float:
    return min(1.0, max(0.0, _float(value, default)))


def _remaining_loan_balance(
    principal: float,
    *,
    annual_rate: float,
    amort_years: int,
    elapsed_years: int,
    interest_only: bool,
) -> float:
    if principal <= 0 or interest_only:
        return max(0.0, principal)
    months = min(amort_years * 12, max(0, elapsed_years * 12))
    remaining_months = amort_years * 12 - months
    if remaining_months <= 0:
        return 0.0
    monthly_rate = annual_rate / 12
    monthly_payment = annual_debt_service(
        principal, annual_rate, amort_years,
    ) / 12
    if monthly_rate == 0:
        return max(0.0, principal - monthly_payment * months)
    growth = (1 + monthly_rate) ** months
    return max(
        0.0,
        principal * growth
        - monthly_payment * (growth - 1) / monthly_rate,
    )


__all__ = [
    "TRANSACTION_DEPTH_CONTRACTS",
    "deepen_transaction_analysis",
    "depth_contract",
]
