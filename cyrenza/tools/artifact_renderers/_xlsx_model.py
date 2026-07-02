"""The underwriting-model workbook engine — live formulas, not static tables.

The capability diagnosis graded document production F on exactly this: Cyrenza
shipped the *memo* but never the *model* — the XLSX renderer emitted formatted
static values, so an analyst couldn't change an assumption and watch the deal
re-price. This module builds a real model:

  * an **Assumptions** sheet where every input is a labeled, *named* cell
  * a **Model** sheet where every figure is a live Excel formula against those
    names — EGI/NOI build, value-at-cap, the three lender tests with
    ``=MIN(...)`` picking max proceeds and INDEX/MATCH naming the binding
    constraint, debt service via ``PMT``, DSCR/debt-yield at the sized loan,
    equity and cash-on-cash
  * a **Sensitivity** sheet — a live two-way grid (cap rate x NOI delta)

Change the vacancy assumption in Excel and the whole deal re-prices. The
formulas encode the same math as :mod:`cyrenza.finance.cre_underwriting`, so
the deterministic library and the workbook can never drift apart silently —
the tests assert the formula text mirrors the library's definitions.

Self-contained; openpyxl only; no LLM, no I/O beyond returned bytes.
"""

from __future__ import annotations

import io
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.workbook.defined_name import DefinedName

_HDR = Font(bold=True, size=11)
_TITLE = Font(bold=True, size=13)
_INPUT_FILL = PatternFill("solid", start_color="FFF6E6")   # inputs: soft amber
_CALC_FILL = PatternFill("solid", start_color="EFF6EF")    # formulas: soft green
_MONEY = "#,##0"
_PCT = "0.00%"
_RATIO = "0.00x"

# (label, name, key, default, number_format)
_ASSUMPTIONS: list[tuple[str, str, str, float, str]] = [
    ("Gross Potential Rent (annual)", "GPR_Annual", "gpr_annual", 267_360, _MONEY),
    ("Other income (annual)", "OtherIncome", "other_income", 0, _MONEY),
    ("Vacancy & credit loss rate", "VacancyRate", "vacancy_rate", 0.05, _PCT),
    ("Property taxes (post-sale basis)", "OpexTaxes", "opex_taxes", 28_350, _MONEY),
    ("Insurance", "OpexInsurance", "opex_insurance", 8_554, _MONEY),
    ("Utilities / water & sewer", "OpexUtilities", "opex_utilities", 37_938, _MONEY),
    ("Repairs & maintenance", "OpexMaintenance", "opex_maintenance", 21_000, _MONEY),
    ("Other operating expenses", "OpexOther", "opex_other", 0, _MONEY),
    ("Management fee (% of EGI)", "MgmtFeeRate", "mgmt_fee_rate", 0.035, _PCT),
    ("Replacement reserves (annual)", "Reserves", "reserves", 8_021, _MONEY),
    ("Purchase price", "PurchasePrice", "purchase_price", 3_150_000, _MONEY),
    ("Going-in cap rate", "CapRate", "cap_rate", 0.05, _PCT),
    ("Max LTV", "MaxLTV", "max_ltv", 0.70, _PCT),
    ("Min DSCR", "MinDSCR", "min_dscr", 1.25, _RATIO),
    ("Min debt yield", "MinDebtYield", "min_debt_yield", 0.11, _PCT),
    ("Interest rate (annual)", "IntRate", "annual_rate", 0.065, _PCT),
    ("Amortization (years)", "AmortYears", "amort_years", 30, "0"),
]

# Model rows: (label, formula, number_format). Formulas reference the defined
# names above and mirror cyrenza.finance.cre_underwriting exactly.
_MODEL_ROWS: list[tuple[str, str, str]] = [
    ("Effective Gross Income",
     "=GPR_Annual+OtherIncome-(GPR_Annual*VacancyRate)", _MONEY),
    ("Management fee", "=EGI*MgmtFeeRate", _MONEY),
    ("Total operating expenses",
     "=OpexTaxes+OpexInsurance+OpexUtilities+OpexMaintenance+OpexOther"
     "+MgmtFee+Reserves", _MONEY),
    ("Net Operating Income", "=EGI-TotalOpex", _MONEY),
    ("Expense ratio (of EGI)", "=TotalOpex/EGI", _PCT),
    ("Implied value at cap", "=NOI/CapRate", _MONEY),
    ("Mortgage constant (annual)", "=PMT(IntRate/12,AmortYears*12,-1)*12", "0.000000"),
    ("LTV test loan", "=MaxLTV*PurchasePrice", _MONEY),
    ("DSCR test loan", "=(NOI/MinDSCR)/MortgageConstant", _MONEY),
    ("Debt-yield test loan", "=NOI/MinDebtYield", _MONEY),
    ("Max loan (binding test)", "=MIN(LTVLoan,DSCRLoan,DYLoan)", _MONEY),
    ("Binding constraint",
     '=INDEX({"LTV","DSCR","Debt yield"},MATCH(MaxLoan,LTVLoan:DYLoan,0))', "@"),
    ("Annual debt service", "=MaxLoan*MortgageConstant", _MONEY),
    ("DSCR at max loan", "=NOI/DebtService", _RATIO),
    ("Debt yield at max loan", "=NOI/MaxLoan", _PCT),
    ("Equity required", "=PurchasePrice-MaxLoan", _MONEY),
    ("Cash-on-cash (year 1)", "=(NOI-DebtService)/Equity", _PCT),
]

# Defined names assigned to the model rows, in order (row label -> name).
_MODEL_NAMES = [
    "EGI", "MgmtFee", "TotalOpex", "NOI", "ExpenseRatio", "ImpliedValue",
    "MortgageConstant", "LTVLoan", "DSCRLoan", "DYLoan", "MaxLoan",
    "BindingConstraint", "DebtService", "DSCRAtMax", "DYAtMax",
    "Equity", "CashOnCash",
]

_SENS_CAP_STEPS = (-0.010, -0.005, 0.0, 0.005, 0.010)   # cap-rate deltas
_SENS_NOI_STEPS = (-0.10, -0.05, 0.0, 0.05, 0.10)        # NOI deltas


def build_underwriting_model(
    inputs: dict[str, Any] | None = None,
    *,
    title: str = "Underwriting Model",
) -> bytes:
    """Build the live underwriting-model workbook; returns XLSX bytes.

    ``inputs`` overrides any assumption by key (see _ASSUMPTIONS); everything
    else keeps its default so a partial payload still yields a working model.
    Unknown keys raise — a silently-ignored assumption is how models lie.
    """
    inputs = dict(inputs or {})
    known = {key for _, _, key, _, _ in _ASSUMPTIONS}
    unknown = set(inputs) - known
    if unknown:
        raise ValueError(f"Unknown model inputs: {sorted(unknown)}; known: {sorted(known)}")

    wb = Workbook()

    # --- Assumptions sheet -------------------------------------------------
    ws = wb.active
    ws.title = "Assumptions"
    ws["A1"] = title
    ws["A1"].font = _TITLE
    ws["A2"] = "Amber cells are inputs — change them and the model re-prices."
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 16
    r = 4
    for label, name, key, default, fmt in _ASSUMPTIONS:
        ws.cell(row=r, column=1, value=label).font = _HDR
        c = ws.cell(row=r, column=2, value=inputs.get(key, default))
        c.number_format = fmt
        c.fill = _INPUT_FILL
        wb.defined_names.add(DefinedName(name, attr_text=f"Assumptions!$B${r}"))
        r += 1
    ws.freeze_panes = "A4"

    # --- Model sheet (live formulas) ---------------------------------------
    m = wb.create_sheet("Model")
    m["A1"] = f"{title} — Live Model"
    m["A1"].font = _TITLE
    m.column_dimensions["A"].width = 30
    m.column_dimensions["B"].width = 18
    r = 3
    for (label, formula, fmt), name in zip(_MODEL_ROWS, _MODEL_NAMES):
        m.cell(row=r, column=1, value=label).font = _HDR
        c = m.cell(row=r, column=2, value=formula)
        c.number_format = fmt
        c.fill = _CALC_FILL
        if name == "BindingConstraint":
            # INDEX/MATCH over the three test-loan cells needs a real range,
            # not a name-of-names: rewrite with the actual cells.
            c.value = (
                f'=INDEX({{"LTV","DSCR","Debt yield"}},'
                f"MATCH(MaxLoan,B{r - 4}:B{r - 2},0))"
            )
            c.alignment = Alignment(horizontal="right")
        wb.defined_names.add(DefinedName(name, attr_text=f"Model!$B${r}"))
        r += 1
    m.freeze_panes = "A3"

    # --- Sensitivity sheet (two-way live grid) ------------------------------
    s = wb.create_sheet("Sensitivity")
    s["A1"] = "Implied value — cap rate x NOI sensitivity"
    s["A1"].font = _TITLE
    s["A3"] = "cap \\ NOI Δ"
    s["A3"].font = _HDR
    s.column_dimensions["A"].width = 14
    for j, nd in enumerate(_SENS_NOI_STEPS, start=2):
        h = s.cell(row=3, column=j, value=nd)
        h.number_format = "+0%;-0%;0%"
        h.font = _HDR
        s.column_dimensions[get_column_letter(j)].width = 14
    for i, cd in enumerate(_SENS_CAP_STEPS, start=4):
        rc = s.cell(row=i, column=1, value=f"=CapRate+{cd}" if cd else "=CapRate")
        rc.number_format = _PCT
        rc.font = _HDR
        for j, nd in enumerate(_SENS_NOI_STEPS, start=2):
            col = get_column_letter(j)
            cell = s.cell(
                row=i, column=j,
                value=f"=(NOI*(1+{col}$3))/$A{i}",
            )
            cell.number_format = _MONEY
            cell.fill = _CALC_FILL

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


__all__ = ["build_underwriting_model"]
