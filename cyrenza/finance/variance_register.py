"""The structured variance / tie-out register — the deal desk's verification core.

The 2026-06-29 capability diagnosis found the "variance register" existed only in
marketing copy: cross-document divergences were free-text warnings, never a
structured artifact. This module makes it real, deterministically — no LLM.

The master reconciliation it encodes (the founder's deal-desk spec, verbatim
rules):

  1. Rent roll vs T-12   — annualised roll rent vs actually-collected income.
     A gap is EXPECTED (vacancy, credit loss); beyond the threshold (~5-8%) it
     must be investigated (recent rent pushes, juiced occupancy, or a lie).
  2. Rent roll vs leases — every line on the roll vs the signed contract.
     THE LEASE WINS. Any mismatch goes on the register.
  3. Roll/T-12 vs OM     — the broker's headline claims vs the hard data.
     Material misstatement destroys credibility -> retrade.

Every finding carries its dollar impact and, where it touches income, the
value-at-cap impact — because Value = NOI / cap, a $5,000 income error at a 5%
cap is $100,000 of price (the amplification rule).

Pure functions over plain data. Sources are identified by canonical names
("rent_roll", "t12", "lease", "om", "memo"). Currency-agnostic.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Severity(str, Enum):
    OK = "ok"                    # within tolerance — recorded, not flagged
    INVESTIGATE = "investigate"  # beyond threshold — needs an explanation
    MATERIAL = "material"        # large enough to move price / kill trust


# Default thresholds from the spec: <5% is normal friction; 5-8% investigate;
# beyond ~8% (or any lease contradiction) is material.
INVESTIGATE_PCT = 0.05
MATERIAL_PCT = 0.08

# Source precedence — when two sources disagree, the more authoritative wins.
# The signed lease beats everything; actuals (T-12) beat the roll; the roll
# beats our derived memo; and the broker's OM — marketing, "every number a
# claim to be verified" — ranks dead last.
_PRECEDENCE = ("lease", "t12", "rent_roll", "memo", "om")


@dataclass
class VarianceItem:
    """One reconciliation finding — a single figure two+ sources disagree on."""
    label: str                        # e.g. "annual_rental_income", "unit_101_monthly_rent"
    values: dict[str, float]          # source -> value, e.g. {"rent_roll": 1_500_000, "t12": 1_260_000}
    severity: Severity
    delta_abs: float                  # max - min across sources
    delta_pct: float                  # delta_abs / authoritative value
    authoritative_source: str         # per precedence — "the lease wins"
    authoritative_value: float
    dollar_impact: float              # signed: claimed - authoritative (overstatement > 0)
    value_at_cap_impact: float | None # dollar_impact / cap, when income-like + cap given
    note: str = ""

    def to_row(self) -> dict:
        """Renderer-ready row (tables in memos / XLSX)."""
        return {
            "label": self.label,
            **{f"{k}": v for k, v in self.values.items()},
            "delta": round(self.delta_abs, 2),
            "delta_pct": round(self.delta_pct, 4),
            "severity": self.severity.value,
            "authoritative": f"{self.authoritative_source}={self.authoritative_value}",
            "dollar_impact": round(self.dollar_impact, 2),
            "value_at_cap_impact": (
                round(self.value_at_cap_impact, 2)
                if self.value_at_cap_impact is not None else None
            ),
            "note": self.note,
        }


@dataclass
class VarianceRegister:
    """The full tie-out list for a deal."""
    items: list[VarianceItem] = field(default_factory=list)
    cap_rate: float | None = None

    @property
    def flagged(self) -> list[VarianceItem]:
        return [i for i in self.items if i.severity is not Severity.OK]

    @property
    def material(self) -> list[VarianceItem]:
        return [i for i in self.items if i.severity is Severity.MATERIAL]

    @property
    def ties_out(self) -> bool:
        """True when nothing needs investigation — 'totals must tie'."""
        return not self.flagged

    def total_value_at_cap_impact(self) -> float:
        return sum(i.value_at_cap_impact or 0.0 for i in self.items)

    def summary(self) -> dict:
        return {
            "figures_checked": len(self.items),
            "ok": len(self.items) - len(self.flagged),
            "investigate": sum(1 for i in self.items if i.severity is Severity.INVESTIGATE),
            "material": len(self.material),
            "ties_out": self.ties_out,
            "total_value_at_cap_impact": round(self.total_value_at_cap_impact(), 2),
            "cap_rate": self.cap_rate,
        }

    def to_rows(self) -> list[dict]:
        # Worst first — the register is a punch list, not an appendix.
        order = {Severity.MATERIAL: 0, Severity.INVESTIGATE: 1, Severity.OK: 2}
        return [i.to_row() for i in sorted(
            self.items, key=lambda i: (order[i.severity], -abs(i.dollar_impact)))]


def _authoritative(values: dict[str, float]) -> tuple[str, float]:
    """Pick the winning source by precedence; unknown sources rank last."""
    def rank(src: str) -> int:
        try:
            return _PRECEDENCE.index(src)
        except ValueError:
            return len(_PRECEDENCE)
    src = min(values, key=lambda s: (rank(s), s))
    return src, values[src]


def reconcile_figure(
    label: str,
    values: dict[str, float],
    *,
    income_like: bool = False,
    cap_rate: float | None = None,
    investigate_pct: float = INVESTIGATE_PCT,
    material_pct: float = MATERIAL_PCT,
    note: str = "",
) -> VarianceItem:
    """Reconcile one figure across sources into a register item.

    ``dollar_impact`` is signed against the authoritative value: the largest
    claimed value minus the authoritative one, so an inflated roll or OM shows a
    positive overstatement. ``value_at_cap_impact`` applies the amplification
    rule for income-like figures when a cap rate is supplied.
    """
    if len(values) < 2:
        raise ValueError(f"reconcile_figure('{label}') needs >= 2 sources, got {list(values)}")
    auth_src, auth_val = _authoritative(values)
    hi, lo = max(values.values()), min(values.values())
    delta = hi - lo
    base = abs(auth_val) if auth_val else (abs(hi) or 1.0)
    pct = delta / base
    claimed = max(values.items(), key=lambda kv: abs(kv[1] - auth_val))
    dollar_impact = claimed[1] - auth_val
    if pct >= material_pct:
        sev = Severity.MATERIAL
    elif pct >= investigate_pct:
        sev = Severity.INVESTIGATE
    else:
        sev = Severity.OK
    vac_impact = None
    if income_like and cap_rate:
        vac_impact = dollar_impact / cap_rate
    return VarianceItem(
        label=label, values=dict(values), severity=sev,
        delta_abs=delta, delta_pct=pct,
        authoritative_source=auth_src, authoritative_value=auth_val,
        dollar_impact=dollar_impact, value_at_cap_impact=vac_impact, note=note,
    )


def build_register(
    figures: list[dict],
    *,
    cap_rate: float | None = None,
    investigate_pct: float = INVESTIGATE_PCT,
    material_pct: float = MATERIAL_PCT,
) -> VarianceRegister:
    """Build the register from a list of figure specs:

        {"label": "annual_rental_income",
         "values": {"rent_roll": 1_500_000, "t12": 1_260_000, "om": 1_550_000},
         "income_like": true,            # optional
         "note": "roll dated 2026-05-31"} # optional

    Deterministic; raises ValueError on malformed input (the calculator adapter
    converts that into a guiding tool error).
    """
    reg = VarianceRegister(cap_rate=cap_rate)
    for f in figures:
        if not isinstance(f, dict) or "label" not in f or "values" not in f:
            raise ValueError("each figure needs {'label', 'values': {source: number}}")
        reg.items.append(reconcile_figure(
            str(f["label"]),
            {str(k): float(v) for k, v in f["values"].items()},
            income_like=bool(f.get("income_like", False)),
            cap_rate=cap_rate,
            investigate_pct=investigate_pct,
            material_pct=material_pct,
            note=str(f.get("note", "")),
        ))
    return reg


__all__ = [
    "Severity", "VarianceItem", "VarianceRegister",
    "reconcile_figure", "build_register",
    "INVESTIGATE_PCT", "MATERIAL_PCT",
]
