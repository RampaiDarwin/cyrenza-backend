"""Deterministic hidden-risk scan — the catches "what documents hide."

The verification diagnosis (2026-06-29) found the deal desk's deepest catches —
post-sale tax reassessment, missing management fee, one-time items, the rent-
roll-vs-T-12 gap — lived in the MODEL's judgment: a capable model caught them,
nothing guaranteed the catch. This module turns the founder's deal-desk spec
into gates: one call scans a deal package and every applicable check runs,
deterministically, with dollar and value-at-cap impact.

The checks (from the spec, verbatim rules):

  * seller tax on the OLD basis vs post-sale reassessment (the #1 trap)
  * management fee absent / below market ("free labor" — add 3-4% of EGI)
  * replacement reserves absent (the rainy-day fund)
  * expense ratio outside the 35-50% band (understated expenses or
    deferred maintenance)
  * one-time spikes in monthly T-12 lines (strip before underwriting)
  * annualised rent roll vs T-12 collected beyond ~5-8% (juiced roll,
    recent pushes, or a lie — investigate)
  * physical vs economic occupancy gap (concessions / loss-to-lease signal)
  * tenant concentration > 25% of income
  * lease-expiry clustering (rollover risk)
  * missing verification inputs — no leases, undated roll — flagged
    explicitly so "unverified" can never masquerade as "verified"

Pure functions, no LLM, no I/O. Sections of the deal dict are optional — the
scan runs every check its inputs allow and says which checks could NOT run.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from statistics import median

from cyrenza.cre.financial_engine import (
    reassessed_property_tax,
)
from cyrenza.cre.variance_register import (
    INVESTIGATE_PCT,
    MATERIAL_PCT,
)

SEV_INFO = "info"
SEV_INVESTIGATE = "investigate"
SEV_MATERIAL = "material"

_MGMT_FEE_MARKET = 0.035          # 3.5% of EGI — the lender-norm placeholder
_ONE_TIME_SPIKE_FACTOR = 2.0      # a month > 2x the line's median is a spike
_EXPIRY_CLUSTER_PCT = 0.40        # >40% of rent expiring in one 12-month window
_TENANT_CONCENTRATION_PCT = 0.25  # single tenant > 25% of income


@dataclass
class RiskFinding:
    code: str
    severity: str
    message: str
    annual_impact: float | None = None   # signed vs underwritten NOI (overstatement > 0)
    value_at_cap_impact: float | None = None

    def to_row(self) -> dict[str, str | float]:
        out: dict[str, str | float] = {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
        }
        if self.annual_impact is not None:
            out["annual_impact"] = round(self.annual_impact, 2)
        if self.value_at_cap_impact is not None:
            out["value_at_cap_impact"] = round(self.value_at_cap_impact, 2)
        return out


@dataclass
class RiskScan:
    findings: list[RiskFinding] = field(default_factory=list)
    checks_run: list[str] = field(default_factory=list)
    checks_skipped: dict[str, str] = field(default_factory=dict)  # check -> missing input
    cap_rate: float | None = None

    def add(self, finding: RiskFinding) -> None:
        if self.cap_rate and finding.annual_impact is not None \
                and finding.value_at_cap_impact is None:
            finding.value_at_cap_impact = finding.annual_impact / self.cap_rate
        self.findings.append(finding)

    def summary(self) -> dict:
        sev = [f.severity for f in self.findings]
        return {
            "findings": len(self.findings),
            "material": sev.count(SEV_MATERIAL),
            "investigate": sev.count(SEV_INVESTIGATE),
            "info": sev.count(SEV_INFO),
            "checks_run": len(self.checks_run),
            "checks_skipped": dict(self.checks_skipped),
            "total_noi_overstatement": round(sum(
                f.annual_impact for f in self.findings
                if f.annual_impact and f.annual_impact > 0), 2),
            "clean": not any(s != SEV_INFO for s in sev),
        }

    def to_rows(self) -> list[dict]:
        order = {SEV_MATERIAL: 0, SEV_INVESTIGATE: 1, SEV_INFO: 2}
        return [f.to_row() for f in sorted(
            self.findings,
            key=lambda f: (order[f.severity], -abs(f.annual_impact or 0)))]


def _num(v) -> float | None:
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def scan_hidden_risks(deal: dict) -> RiskScan:
    """Run every applicable hidden-risk gate over a deal package.

    ``deal`` sections (all optional — missing inputs SKIP a check loudly,
    they never silently pass it):

      cap_rate: 0.05
      seller:   {stated_tax, stated_noi, price, effective_tax_rate}
      t12:      {lines: {label: annual_amount},
                 monthly: [{label: amount, ...} per month],
                 egi (optional — else derived from income lines)}
      rent_roll:{annual_gross_rent, physical_occupancy, economic_occupancy,
                 as_at_date, tenant_shares: [0.45, ...],
                 expiring_rent_by_year: {"2027": 120000, ...},
                 total_annual_rent}
      docs_provided: ["om", "rent_roll", ...]   # leases/t12 absence -> flags
    """
    if not isinstance(deal, dict):
        raise ValueError("scan_hidden_risks needs a deal object (dict)")
    scan = RiskScan(cap_rate=_num(deal.get("cap_rate")))
    seller = deal.get("seller") or {}
    t12 = deal.get("t12") or {}
    roll = deal.get("rent_roll") or {}
    lines: dict = t12.get("lines") or {}

    def _line(*names) -> float | None:
        for k, v in lines.items():
            kl = str(k).lower().replace("_", " ")
            if any(n in kl for n in names):
                return _num(v)
        return None

    # --- 1. Post-sale property-tax basis (the #1 trap) ----------------------
    price = _num(seller.get("price"))
    rate = _num(seller.get("effective_tax_rate"))
    stated_tax = _num(seller.get("stated_tax"))
    if stated_tax is None:
        stated_tax = _line("tax", "rates")
    if price and rate and stated_tax is not None:
        scan.checks_run.append("tax_basis")
        fwd = reassessed_property_tax(price, rate)
        delta = fwd - stated_tax
        if stated_tax and delta / stated_tax >= INVESTIGATE_PCT:
            scan.add(RiskFinding(
                "tax_basis_understated",
                SEV_MATERIAL if delta / stated_tax >= MATERIAL_PCT else SEV_INVESTIGATE,
                f"Seller taxes {stated_tax:,.0f} are on the OLD basis; post-sale "
                f"reassessment at {rate:.2%} on {price:,.0f} projects {fwd:,.0f} "
                f"(+{delta:,.0f}/yr). Underwrite the buyer's forward tax.",
                annual_impact=delta,
            ))
    else:
        scan.checks_skipped["tax_basis"] = "needs seller.price + effective_tax_rate + a stated tax"

    # --- 2 + 3. Management fee + reserves (the "free labor" traps) ----------
    egi = _num(t12.get("egi"))
    if lines:
        scan.checks_run.append("mgmt_fee")
        mgmt = _line("management")
        market_fee = (egi or 0) * _MGMT_FEE_MARKET
        if mgmt is None or mgmt == 0:
            scan.add(RiskFinding(
                "management_fee_missing", SEV_MATERIAL,
                "No management-fee line — owner-operator 'free labor'. A buyer "
                f"pays a market fee (~{_MGMT_FEE_MARKET:.1%} of EGI"
                + (f" = {market_fee:,.0f}/yr" if egi else "") + ").",
                annual_impact=market_fee or None,
            ))
        elif egi and mgmt < 0.5 * market_fee:
            scan.add(RiskFinding(
                "management_fee_below_market", SEV_INVESTIGATE,
                f"Management fee {mgmt:,.0f} is under half the market "
                f"~{market_fee:,.0f} ({_MGMT_FEE_MARKET:.1%} of EGI).",
                annual_impact=market_fee - mgmt,
            ))
        scan.checks_run.append("reserves")
        if _line("reserve") in (None, 0.0):
            scan.add(RiskFinding(
                "reserves_missing", SEV_INVESTIGATE,
                "No replacement-reserves line — the seller isn't saving for the "
                "roof. A prudent buyer underwrites reserves.",
            ))
        # --- 4. Expense ratio band ---------------------------------------
        if egi:
            scan.checks_run.append("expense_ratio")
            expense_keys = ("tax", "rates", "insurance", "utilit", "water",
                            "maintenance", "repair", "management", "reserve",
                            "payroll", "opex", "expense")
            opex = sum(
                _num(v) or 0 for k, v in lines.items()
                if any(n in str(k).lower() for n in expense_keys)
            )
            if opex:
                ratio = opex / egi
                if ratio < 0.35:
                    scan.add(RiskFinding(
                        "expense_ratio_too_low", SEV_INVESTIGATE,
                        f"Expense ratio {ratio:.1%} is below the 35-50% norm — "
                        "suspect understated expenses or deferred maintenance.",
                    ))
                elif ratio > 0.50:
                    scan.add(RiskFinding(
                        "expense_ratio_high", SEV_INFO,
                        f"Expense ratio {ratio:.1%} is above the 35-50% norm.",
                    ))
    else:
        scan.checks_skipped["mgmt_fee"] = "needs t12.lines"
        scan.checks_skipped["reserves"] = "needs t12.lines"

    # --- 5. One-time spikes in monthly T-12 ---------------------------------
    monthly: list[dict] = t12.get("monthly") or []
    if len(monthly) >= 6:
        scan.checks_run.append("one_time_items")
        labels = {k for m in monthly for k in m if _num(m.get(k)) is not None}
        for label in sorted(labels):
            vals = [(_num(m.get(label)) or 0.0) for m in monthly]
            med = median(sorted(vals))
            if med <= 0:
                continue
            peak = max(vals)
            if peak >= _ONE_TIME_SPIKE_FACTOR * med:
                excess = peak - med
                scan.add(RiskFinding(
                    "one_time_spike", SEV_INVESTIGATE,
                    f"'{label}' spikes to {peak:,.0f} in one month vs a "
                    f"{med:,.0f} median — likely one-time; strip ~{excess:,.0f} "
                    "before underwriting the run-rate.",
                    annual_impact=excess,
                ))
    elif monthly:
        scan.checks_skipped["one_time_items"] = "needs >= 6 months of t12.monthly"

    # --- 6. Rent roll vs T-12 collected --------------------------------------
    roll_annual = _num(roll.get("annual_gross_rent"))
    collected = _num(t12.get("collected_rent")) or _line("rental income", "rent income", "gross rent")
    if roll_annual and collected:
        scan.checks_run.append("roll_vs_t12")
        gap = roll_annual - collected
        pct = gap / roll_annual if roll_annual else 0
        if pct >= MATERIAL_PCT:
            scan.add(RiskFinding(
                "roll_vs_t12_gap", SEV_MATERIAL,
                f"Roll annualises to {roll_annual:,.0f} but T-12 collected "
                f"{collected:,.0f} — a {pct:.0%} gap. Either rents were just "
                "pushed or the roll is inflated. Investigate before pricing.",
                annual_impact=gap,
            ))
        elif pct >= INVESTIGATE_PCT:
            scan.add(RiskFinding(
                "roll_vs_t12_gap", SEV_INVESTIGATE,
                f"Roll vs T-12 collected gap {pct:.0%} "
                f"({gap:,.0f}) — above normal vacancy/credit friction.",
                annual_impact=gap,
            ))
    else:
        scan.checks_skipped["roll_vs_t12"] = "needs rent_roll.annual_gross_rent + a T-12 collected-rent line"

    # --- 7. Physical vs economic occupancy -----------------------------------
    phys = _num(roll.get("physical_occupancy"))
    econ = _num(roll.get("economic_occupancy"))
    if phys is not None and econ is not None:
        scan.checks_run.append("occupancy_gap")
        gap = phys - econ
        if gap >= 0.05:
            scan.add(RiskFinding(
                "occupancy_gap", SEV_INVESTIGATE,
                f"Physical occupancy {phys:.0%} vs economic {econ:.0%} — a "
                f"{gap:.0%} gap signals concessions, arrears, or below-market "
                "rents the headline hides.",
            ))
    else:
        scan.checks_skipped["occupancy_gap"] = "needs rent_roll physical + economic occupancy"

    # --- 8. Tenant concentration ---------------------------------------------
    shares = [s for s in (_num(x) for x in roll.get("tenant_shares") or []) if s]
    if shares:
        scan.checks_run.append("tenant_concentration")
        top = max(shares)
        if top > _TENANT_CONCENTRATION_PCT:
            scan.add(RiskFinding(
                "tenant_concentration", SEV_INVESTIGATE,
                f"Largest tenant is {top:.0%} of income (> "
                f"{_TENANT_CONCENTRATION_PCT:.0%} red-flag line) — single-tenant risk.",
            ))

    # --- 9. Expiry clustering --------------------------------------------------
    expiring = roll.get("expiring_rent_by_year") or {}
    total_rent = _num(roll.get("total_annual_rent")) or roll_annual
    if expiring and total_rent:
        scan.checks_run.append("expiry_clustering")
        for year, amt in sorted(expiring.items()):
            share = (_num(amt) or 0) / total_rent
            if share >= _EXPIRY_CLUSTER_PCT:
                scan.add(RiskFinding(
                    "expiry_clustering", SEV_INVESTIGATE,
                    f"{share:.0%} of rent expires in {year} — rollover "
                    "clustering; one bad leasing year hits most of the income.",
                ))

    # --- 10. Verification inputs missing (never silently 'verified') ---------
    docs = {str(d).lower() for d in deal.get("docs_provided") or []}
    if docs:
        scan.checks_run.append("verification_inputs")
        if not any("lease" in d for d in docs):
            scan.add(RiskFinding(
                "leases_not_provided", SEV_INFO,
                "No leases in the package — the roll is UNVERIFIED against the "
                "contracts. The lease wins; mark verification columns accordingly.",
            ))
        if not any("t12" in d or "t-12" in d or "operating" in d for d in docs):
            scan.add(RiskFinding(
                "t12_not_provided", SEV_INFO,
                "No T-12/operating statement — income claims are unverified "
                "against actuals.",
            ))
    if roll and not roll.get("as_at_date"):
        scan.add(RiskFinding(
            "roll_undated", SEV_INFO,
            "Rent roll carries no as-at date — if it's not dated, it's debatable.",
        ))

    return scan


__all__ = ["scan_hidden_risks", "RiskScan", "RiskFinding",
           "SEV_INFO", "SEV_INVESTIGATE", "SEV_MATERIAL"]
