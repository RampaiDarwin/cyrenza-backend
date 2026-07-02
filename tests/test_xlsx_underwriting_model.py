"""The underwriting-model workbook engine — live formulas, not static tables.

The F-grade gap from the capability diagnosis: Cyrenza shipped the memo, never
the model. These tests assert the workbook is a real model: named assumption
cells, formula cells that reference them (mirroring cyrenza.finance.
cre_underwriting definitions), and a live sensitivity grid — so changing an
assumption in Excel re-prices the deal.
"""
import io

import pytest
from openpyxl import load_workbook

from cyrenza.tools.artifact_renderers._xlsx_model import (
    _ASSUMPTIONS,
    _MODEL_NAMES,
    build_underwriting_model,
)


def _load(inputs=None):
    return load_workbook(io.BytesIO(build_underwriting_model(inputs)))


def test_workbook_shape_and_names():
    wb = _load()
    assert wb.sheetnames == ["Assumptions", "Model", "Sensitivity"]
    names = set(wb.defined_names)
    # every assumption and every model row is a defined name
    for _, name, _, _, _ in _ASSUMPTIONS:
        assert name in names
    for name in _MODEL_NAMES:
        assert name in names


def test_inputs_override_lands_in_named_cell():
    wb = _load({"purchase_price": 15_000_000, "min_dscr": 1.30})
    ws = wb["Assumptions"]
    row_pp = 4 + [k for _, _, k, _, _ in _ASSUMPTIONS].index("purchase_price")
    row_dscr = 4 + [k for _, _, k, _, _ in _ASSUMPTIONS].index("min_dscr")
    assert ws.cell(row=row_pp, column=2).value == 15_000_000
    assert ws.cell(row=row_dscr, column=2).value == 1.30


def test_unknown_input_raises_never_silently_ignored():
    with pytest.raises(ValueError, match="Unknown model inputs"):
        build_underwriting_model({"purchace_price": 1})  # typo must be loud


def test_model_formulas_mirror_the_library():
    """The formula text encodes the same math as cre_underwriting — the
    library and the workbook cannot drift apart silently."""
    m = _load()["Model"]
    formulas = {m.cell(row=r, column=1).value: m.cell(row=r, column=2).value
                for r in range(3, 3 + len(_MODEL_NAMES))}
    # NOI = EGI - opex (net_operating_income)
    assert formulas["Net Operating Income"] == "=EGI-TotalOpex"
    # EGI = GPR + other - vacancy (effective_gross_income)
    assert formulas["Effective Gross Income"] == (
        "=GPR_Annual+OtherIncome-(GPR_Annual*VacancyRate)")
    # mortgage constant = 12 x monthly payment factor (mortgage_constant)
    assert formulas["Mortgage constant (annual)"] == (
        "=PMT(IntRate/12,AmortYears*12,-1)*12")
    # the three lender tests + min-of-three (size_loan)
    assert formulas["LTV test loan"] == "=MaxLTV*PurchasePrice"
    assert formulas["DSCR test loan"] == "=(NOI/MinDSCR)/MortgageConstant"
    assert formulas["Debt-yield test loan"] == "=NOI/MinDebtYield"
    assert formulas["Max loan (binding test)"] == "=MIN(LTVLoan,DSCRLoan,DYLoan)"
    assert formulas["Binding constraint"].startswith('=INDEX({"LTV","DSCR","Debt yield"}')
    # value, coverage at max, equity, cash-on-cash
    assert formulas["Implied value at cap"] == "=NOI/CapRate"
    assert formulas["DSCR at max loan"] == "=NOI/DebtService"
    assert formulas["Debt yield at max loan"] == "=NOI/MaxLoan"
    assert formulas["Cash-on-cash (year 1)"] == "=(NOI-DebtService)/Equity"


def test_sensitivity_grid_is_live():
    s = _load()["Sensitivity"]
    assert s["B4"].value == "=(NOI*(1+B$3))/$A4"     # top-left grid cell
    assert s["F8"].value == "=(NOI*(1+F$3))/$A8"     # bottom-right grid cell
    assert s["A5"].value.startswith("=CapRate")       # row headers derive from the named cap
    assert s["B3"].value == pytest.approx(-0.10)      # NOI-delta column header


def test_assumption_cells_are_inputs_not_formulas():
    ws = _load()["Assumptions"]
    for i in range(len(_ASSUMPTIONS)):
        v = ws.cell(row=4 + i, column=2).value
        assert not (isinstance(v, str) and v.startswith("=")), (
            "assumptions must be values the analyst can type over")
