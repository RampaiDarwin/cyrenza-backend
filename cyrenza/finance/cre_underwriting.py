"""Deterministic CRE underwriting math — the verification-grade financial engine.

The single most important fix from the 2026-06-29 capability diagnosis: CRE math
must be computed by *tested functions*, not by the model in prose. A miscalculated
DSCR that ships "traced-to-source but wrong" is the deepest failure a trust product
can have. Every function here encodes a rule from the founder's deal-desk spec and
is covered by tests against real worked examples (see tests/test_cre_underwriting.py).

Golden rules encoded here:
  * NOI excludes debt service, CapEx, and depreciation (it measures the *building*,
    not the owner or the financing).
  * NOI is REBUILT from verified data, never trusted from the seller. Normalization:
    reassess property tax to the post-sale (purchase-price) basis, market management
    fee even if the owner self-managed, fresh insurance, reserves, strip one-time items.
  * Debt sizing = min(LTV test, DSCR test, debt-yield test); name the binding one.
  * Exit cap >= going-in cap (assets get older/riskier; never exit at the entry cap).
  * WALT and loss-to-lease are rent-weighted.
  * Value = NOI / cap, so a $1 NOI error is amplified by 1/cap (~20x at a 5% cap).

Pure functions, no I/O, no LLM. Currency-agnostic (works for $ or R).
"""

from __future__ import annotations

from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# Income & NOI
# ---------------------------------------------------------------------------
def effective_gross_income(
    gross_potential_rent: float,
    other_income: float = 0.0,
    vacancy_credit_loss: float = 0.0,
) -> float:
    """EGI = GPR + other income (parking/laundry/RUBS) - vacancy & credit loss.

    Use *economic* vacancy (market reality), not just physical vacancy.
    """
    return gross_potential_rent + other_income - vacancy_credit_loss


def net_operating_income(egi: float, operating_expenses: float) -> float:
    """NOI = EGI - operating expenses.

    Operating expenses EXCLUDE debt service, CapEx, and depreciation. Reserves are
    included above the line for multifamily (agency convention) and typically below
    the line for office/retail/industrial — see `reserves_treatment`.
    """
    return egi - operating_expenses


def expense_ratio(operating_expenses: float, egi: float) -> float:
    """Operating expenses / EGI. Multifamily sanity band is ~0.35-0.50; a ratio far
    below market signals understated expenses or deferred maintenance."""
    if egi == 0:
        raise ValueError("EGI cannot be zero for an expense ratio")
    return operating_expenses / egi


def expense_ratio_flag(ratio: float, low: float = 0.35, high: float = 0.50) -> str | None:
    """Return a warning string if the expense ratio is implausibly low/high."""
    if ratio < low:
        return (
            f"Expense ratio {ratio:.1%} is below the {low:.0%}-{high:.0%} norm — "
            "suspect understated expenses or deferred maintenance."
        )
    if ratio > high:
        return f"Expense ratio {ratio:.1%} is above the {low:.0%}-{high:.0%} norm."
    return None


# ---------------------------------------------------------------------------
# Normalization (post-sale basis) — the adjustments that rebuild the seller's NOI
# ---------------------------------------------------------------------------
def reassessed_property_tax(
    purchase_price: float,
    effective_tax_rate: float,
) -> float:
    """Forward (post-sale) property tax = purchase price x effective rate.

    The #1 trap: sellers underwrite taxes to THEIR old basis. On a sale the assessor
    reassesses toward the purchase price. Underwrite the buyer's forward tax, not the
    seller's stale figure.
    """
    return purchase_price * effective_tax_rate


def market_management_fee(egi: float, rate: float = 0.035) -> float:
    """Market management fee = EGI x rate (typically 3-4%). Add it even if an
    owner-operator self-managed for free — a buyer will pay for management."""
    return egi * rate


def reserves_treatment(asset_type: str) -> str:
    """Where replacement reserves sit relative to the NOI line, by asset type.
    Multifamily (agency): ABOVE the line (in NOI). Office/retail/industrial: BELOW
    the line (after NOI). Mixing these makes two NOIs non-comparable."""
    return "above_line" if asset_type.strip().lower() in {"multifamily", "apartment", "residential"} else "below_line"


# ---------------------------------------------------------------------------
# Rent-roll roll-ups
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class LeaseLine:
    """One rent-roll row for roll-up math."""
    unit: str
    annual_rent: float
    remaining_years: float = 0.0
    rsf: float = 0.0
    in_place_rent: float = 0.0   # monthly, per unit (or $/sf)
    market_rent: float = 0.0     # monthly, per unit (or $/sf)
    occupied: bool = True


def rent_roll_rollup(units: list[dict]) -> dict:
    """The whole rent-roll roll-up in one deterministic pass.

    2026-07-02 — added after a live bake showed the agent hand-summing 25 unit
    rents via ``evaluate`` because no cre_* op accepted the roll itself. One
    list-shaped call replaces a dozen fragile expressions.

    Each unit dict: ``{"unit": str, "monthly_rent": num,
    "occupied": bool | status str ("current"/"occupied" true; "vacant"/"down"/
    "model" false), "sqft": num?, "market_monthly": num?}``.

    Returns unit counts, physical occupancy, actual monthly/annual gross rent
    (occupied units), GPR (vacants at market when given, else at asking rent),
    economic occupancy (actual / GPR), average in-place rent, per-sqft figures
    when sqft is present, and the aggregate annual loss-to-lease when market
    rents are supplied.
    """
    if not units:
        raise ValueError("rent_roll_rollup needs a non-empty units list")

    def _occ(u: dict) -> bool:
        v = u.get("occupied", True)
        if isinstance(v, str):
            return v.strip().lower() not in {"vacant", "down", "model", "manager", "no", "false", ""}
        return bool(v)

    occ = [u for u in units if _occ(u)]
    vac = [u for u in units if not _occ(u)]
    monthly_actual = sum(float(u.get("monthly_rent", 0) or 0) for u in occ)
    # GPR: occupied at in-place + vacant at market (or asking) rent.
    vac_potential = sum(
        float(u.get("market_monthly", u.get("monthly_rent", 0)) or 0) for u in vac
    )
    gpr_monthly = monthly_actual + vac_potential
    out: dict = {
        "unit_count": len(units),
        "occupied_units": len(occ),
        "vacant_units": len(vac),
        "physical_occupancy": round(len(occ) / len(units), 4),
        "monthly_gross_rent_actual": round(monthly_actual, 2),
        "annual_gross_rent_actual": round(monthly_actual * 12, 2),
        "gpr_monthly": round(gpr_monthly, 2),
        "gpr_annual": round(gpr_monthly * 12, 2),
    }
    if gpr_monthly:
        out["economic_occupancy"] = round(monthly_actual / gpr_monthly, 4)
    if occ:
        out["avg_in_place_rent"] = round(monthly_actual / len(occ), 2)
    total_sqft = sum(float(u.get("sqft", 0) or 0) for u in units)
    if total_sqft:
        out["total_sqft"] = round(total_sqft, 0)
        out["monthly_rent_per_sqft"] = round(monthly_actual / total_sqft, 2)
    # Aggregate loss-to-lease across occupied units with a market rent.
    mtm = [
        (float(u["market_monthly"]) - float(u.get("monthly_rent", 0) or 0))
        for u in occ if u.get("market_monthly") is not None
    ]
    if mtm:
        out["annual_loss_to_lease"] = round(sum(mtm) * 12, 2)
        out["units_with_market_rent"] = len(mtm)
    return out


def walt(leases: list[LeaseLine], by: str = "rent") -> float:
    """Weighted-Average Lease Term (years), rent-weighted by default.

    WALT = sum(rent_i * years_i) / sum(rent_i). Rent-weighting is the income-risk
    standard (a big tenant with 1 year left dominates a tiny tenant with 10). May
    also weight by RSF (`by="rsf"`).
    """
    weight = (lambda ln: ln.rsf) if by == "rsf" else (lambda ln: ln.annual_rent)
    total = sum(weight(ln) for ln in leases)
    if total == 0:
        return 0.0
    return sum(weight(ln) * ln.remaining_years for ln in leases) / total


def loss_to_lease(in_place_monthly: float, market_monthly: float, units: int = 1) -> float:
    """Annual loss-to-lease = (market - in-place) monthly x 12 x units.

    The 'headline upside': rent left on the table because in-place leases are below
    market. Negative means gain-to-lease (in-place above market — a downside risk).
    """
    return (market_monthly - in_place_monthly) * 12 * units


def physical_occupancy(occupied_units: int, total_units: int) -> float:
    if total_units == 0:
        raise ValueError("total_units cannot be zero")
    return occupied_units / total_units


def economic_occupancy(collected_rent: float, gross_potential_rent: float) -> float:
    """Collected rent / GPR — the % of potential rent actually collected. Often lower
    than physical occupancy; the gap flags concessions, arrears, or below-market rent."""
    if gross_potential_rent == 0:
        raise ValueError("GPR cannot be zero")
    return collected_rent / gross_potential_rent


def tenant_concentration(tenant_nra: float, total_nra: float) -> float:
    """A tenant's share of net rentable area. >25% is a single-tenant red flag."""
    if total_nra == 0:
        raise ValueError("total_nra cannot be zero")
    return tenant_nra / total_nra


def pro_rata_share(unit_area: float, total_area: float) -> float:
    """Tenant's proportional slice of the building — drives NNN expense pass-throughs."""
    if total_area == 0:
        raise ValueError("total_area cannot be zero")
    return unit_area / total_area


# ---------------------------------------------------------------------------
# Value & cap rate
# ---------------------------------------------------------------------------
def cap_rate(noi: float, price: float) -> float:
    """Going-in cap = NOI / price (unlevered yield)."""
    if price == 0:
        raise ValueError("price cannot be zero")
    return noi / price


def value_from_cap(noi: float, cap: float) -> float:
    """Value = NOI / cap. A $1 NOI error is amplified by 1/cap."""
    if cap == 0:
        raise ValueError("cap rate cannot be zero")
    return noi / cap


def exit_value(exit_noi: float, exit_cap: float, going_in_cap: float | None = None) -> tuple[float, str | None]:
    """Reversion value = exit NOI / exit cap. Returns (value, warning). Warns if the
    exit cap is tighter than the going-in cap (assets should be underwritten to a
    softer exit, never an equal-or-tighter one)."""
    val = value_from_cap(exit_noi, exit_cap)
    warn = None
    if going_in_cap is not None and exit_cap < going_in_cap:
        warn = (
            f"Exit cap {exit_cap:.2%} is tighter than the going-in cap "
            f"{going_in_cap:.2%} — underwriting cap-rate compression is aggressive."
        )
    return val, warn


# ---------------------------------------------------------------------------
# Debt: service, coverage, and sizing to the binding constraint
# ---------------------------------------------------------------------------
def mortgage_constant(annual_rate: float, amort_years: int, interest_only: bool = False) -> float:
    """Annual debt-service per $1 of loan. IO = the rate; amortizing = the standard
    mortgage constant (12 x monthly payment factor)."""
    if interest_only:
        return annual_rate
    r = annual_rate / 12.0
    n = amort_years * 12
    if r == 0:
        return 12.0 / n
    factor = r * (1 + r) ** n / ((1 + r) ** n - 1)
    return 12.0 * factor


def annual_debt_service(loan: float, annual_rate: float, amort_years: int, interest_only: bool = False) -> float:
    return loan * mortgage_constant(annual_rate, amort_years, interest_only)


def dscr(noi: float, annual_debt_service_amt: float) -> float:
    """DSCR = NOI / annual debt service. 1.25x = 25% cushion over the payment."""
    if annual_debt_service_amt == 0:
        raise ValueError("debt service cannot be zero")
    return noi / annual_debt_service_amt


def debt_yield(noi: float, loan: float) -> float:
    """Debt yield = NOI / loan — the lender's foreclosure-day cash return; ignores
    rate and term."""
    if loan == 0:
        raise ValueError("loan cannot be zero")
    return noi / loan


@dataclass
class LoanSizing:
    ltv_loan: float
    dscr_loan: float
    debt_yield_loan: float
    max_loan: float = field(init=False)
    binding_constraint: str = field(init=False)

    def __post_init__(self) -> None:
        tests = {
            "LTV": self.ltv_loan,
            "DSCR": self.dscr_loan,
            "debt_yield": self.debt_yield_loan,
        }
        self.binding_constraint = min(tests, key=tests.get)
        self.max_loan = tests[self.binding_constraint]


def size_loan(
    *,
    value: float,
    noi: float,
    max_ltv: float,
    min_dscr: float,
    min_debt_yield: float,
    annual_rate: float,
    amort_years: int,
    interest_only: bool = False,
) -> LoanSizing:
    """Size the loan to the MINIMUM of the three lender tests and name the binding one.

      * LTV:        loan <= max_ltv x value
      * DSCR:       loan <= (NOI / min_dscr) / mortgage_constant
      * debt yield: loan <= NOI / min_debt_yield

    The lowest wins. This is the whole of lender loan sizing.
    """
    ltv_loan = max_ltv * value
    max_ds = noi / min_dscr  # most debt service NOI can carry at the floor DSCR
    dscr_loan = max_ds / mortgage_constant(annual_rate, amort_years, interest_only)
    dy_loan = noi / min_debt_yield
    return LoanSizing(ltv_loan=ltv_loan, dscr_loan=dscr_loan, debt_yield_loan=dy_loan)


# ---------------------------------------------------------------------------
# Equity returns
# ---------------------------------------------------------------------------
def equity_required(purchase_price: float, loan: float, closing_costs: float = 0.0) -> float:
    """Cash equity = price + costs - loan."""
    return purchase_price + closing_costs - loan


def cash_on_cash(noi: float, annual_debt_service_amt: float, equity: float) -> float:
    """Year-1 cash-on-cash = (NOI - debt service) / equity invested."""
    if equity == 0:
        raise ValueError("equity cannot be zero")
    return (noi - annual_debt_service_amt) / equity


def equity_multiple(total_distributions: float, equity_invested: float) -> float:
    """MOIC = total cash returned / total cash invested."""
    if equity_invested == 0:
        raise ValueError("equity cannot be zero")
    return total_distributions / equity_invested


def irr(cash_flows: list[float], guess: float = 0.1, max_iter: int = 1000, tol: float = 1e-8) -> float:
    """Levered/unlevered IRR via Newton's method. cash_flows[0] is the (negative)
    equity outflow at t0; subsequent entries are periodic net cash flows incl. sale."""
    rate = guess
    for _ in range(max_iter):
        npv = sum(cf / (1 + rate) ** i for i, cf in enumerate(cash_flows))
        d = sum(-i * cf / (1 + rate) ** (i + 1) for i, cf in enumerate(cash_flows))
        if abs(d) < 1e-14:
            break
        new = rate - npv / d
        if abs(new - rate) < tol:
            return new
        rate = new
    return rate


# ---------------------------------------------------------------------------
# Equity waterfall (single-hurdle pref + promote) — the common LP/GP split
# ---------------------------------------------------------------------------
def waterfall_single_hurdle(
    *,
    lp_equity: float,
    total_profit_distributable: float,
    pref_rate: float = 0.08,
    promote: float = 0.20,
    years: float = 1.0,
) -> dict[str, float]:
    """LP-friendly single-hurdle waterfall (simplified, non-compounding pref).

      1. Return of LP capital + a preferred return (pref_rate x capital x years).
      2. Remaining profit split (1 - promote) to LP / promote to GP.

    Returns the LP and GP totals. A full model layers catch-up + multiple tiers +
    compounding pref; this is the common single-hurdle case, deterministic and tested.
    """
    pref = lp_equity * pref_rate * years
    lp_first = lp_equity + pref
    if total_profit_distributable <= lp_first:
        return {"lp_total": total_profit_distributable, "gp_promote": 0.0, "pref_paid": max(0.0, total_profit_distributable - lp_equity)}
    residual = total_profit_distributable - lp_first
    gp_promote = residual * promote
    lp_residual = residual * (1 - promote)
    return {
        "lp_total": lp_first + lp_residual,
        "gp_promote": gp_promote,
        "pref_paid": pref,
    }


__all__ = [
    "LeaseLine", "LoanSizing",
    "effective_gross_income", "net_operating_income", "expense_ratio", "expense_ratio_flag",
    "reassessed_property_tax", "market_management_fee", "reserves_treatment",
    "walt", "loss_to_lease", "physical_occupancy", "economic_occupancy",
    "tenant_concentration", "pro_rata_share",
    "cap_rate", "value_from_cap", "exit_value",
    "mortgage_constant", "annual_debt_service", "dscr", "debt_yield", "size_loan",
    "equity_required", "cash_on_cash", "equity_multiple", "irr",
    "waterfall_single_hurdle",
]
