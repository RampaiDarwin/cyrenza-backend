"""Deterministic table normalization for messy CRE spreadsheets.

The fixture mirrors the founder's deal-desk rent-roll example (unit rows,
VACANT line, NNN/Gross, the $27,500/$330,000 totals) plus the classic defects
the diagnosis called out: a title row above the header, merged-cell blanks,
currency strings, an embedded TOTAL row — and a broken-total variant, because
"totals must tie" is the point.
"""
import pytest

from cyrenza.tools.vault.table_normalizer import (
    normalization_applies,
    normalize_table,
    parse_number,
)

MESSY_ROLL = [
    ["Lund Pointe Plaza — Rent Roll as of 5/31/2026", "", "", "", ""],
    ["", "", "", "", ""],
    ["Unit", "Tenant Name", "Sq Ft (GLA)", "Monthly Rent", "Annual Rent"],
    ["100", "MegaBank Corp", "4,500", "$15,000", "$180,000"],
    ["", "MegaBank Corp — storage rider", "0", "$0", "$0"],           # merged-cell continuation
    ["101", "Local Dentist LLC", "2,500", "$7,500", "$90,000"],
    ["102", "VACANT", "1,500", "$0", "$0"],
    ["103", "City Coffeehouse", "1,500", "$5,000", "$60,000"],
    ["", "", "", "", ""],
    ["Total", "", "10,000", "$27,500", "$330,000"],
]


def test_parse_number_cases():
    assert parse_number("$1,450.00") == pytest.approx(1450.0)
    assert parse_number("R4,200") == pytest.approx(4200.0)
    assert parse_number("(1,200)") == pytest.approx(-1200.0)
    assert parse_number("1 450") == pytest.approx(1450.0)
    assert parse_number("ZAR 112 500,50") == pytest.approx(112500.5)
    assert parse_number("R 1.234,56 DR") == pytest.approx(-1234.56)
    assert parse_number("$1,234.56 CR") == pytest.approx(1234.56)
    assert parse_number("-") is None
    assert parse_number("Suite 4B") is None
    assert parse_number("") is None and parse_number(None) is None


def test_header_detected_under_title_rows():
    n = normalize_table(MESSY_ROLL)
    assert n["header_row_index"] == 2
    assert n["headers"][0] == "Unit" and "Monthly Rent" in n["headers"]
    assert "skipped 2 title/preamble row(s)" in n["notes"][0]


def test_merged_cell_forward_fill_and_blank_drop():
    n = normalize_table(MESSY_ROLL)
    assert n["forward_filled"] == 1
    filled = [r for r in n["rows"] if "storage rider" in r[1]]
    assert filled and filled[0][0] == "100"      # inherited unit id
    assert n["dropped_blank"] == 1               # the blank row inside the body
    # (the blank ABOVE the header is consumed by header detection, not dropped)


def test_total_row_separated_and_ties():
    n = normalize_table(MESSY_ROLL)
    assert len(n["totals_rows"]) == 1
    assert all(r[0] != "Total" for r in n["rows"])   # not in the data
    checks = {c["column"]: c for c in n["totals_check"]}
    assert checks["Monthly Rent"]["ties"] is True
    assert checks["Monthly Rent"]["computed"] == pytest.approx(27_500)
    assert checks["Annual Rent"]["ties"] is True
    assert checks["Sq Ft (GLA)"]["ties"] is True


def test_broken_total_is_caught_never_accepted():
    broken = [row[:] for row in MESSY_ROLL]
    broken[-1] = ["Total", "", "10,000", "$29,000", "$330,000"]   # inflated monthly total
    n = normalize_table(broken)
    monthly = next(c for c in n["totals_check"] if c["column"] == "Monthly Rent")
    assert monthly["ties"] is False
    assert monthly["delta"] == pytest.approx(-1_500)              # stated 29k vs computed 27.5k
    assert any("TOTALS DO NOT TIE" in note for note in n["notes"])


def test_stacked_two_row_header_merges():
    grid = [
        ["Unit", "Tenant", "Monthly", "Annual"],
        ["", "Name", "Rent", "Rent"],
        ["100", "MegaBank", "$15,000", "$180,000"],
    ]
    n = normalize_table(grid)
    assert n["merged_header"] is True
    assert n["headers"] == ["Unit", "Tenant Name", "Monthly Rent", "Annual Rent"]
    assert n["row_count"] == 1


def test_clean_table_changes_nothing_worth_attaching():
    clean = [
        ["Unit", "Tenant", "Monthly Rent"],
        ["100", "MegaBank", "$15,000"],
        ["101", "Dentist", "$7,500"],
    ]
    n = normalize_table(clean)
    assert n["header_row_index"] == 0
    assert not normalization_applies(n)          # payload stays raw for clean files


def test_wired_through_csv_parse():
    import asyncio
    from unittest.mock import AsyncMock, patch

    csv_bytes = "\n".join(",".join(r) for r in [
        ['"Deal Roll — May"', "", "", "", ""],
        ["Unit", "Tenant", "SqFt", "Monthly Rent", "Annual Rent"],
        ["100", "MegaBank", "4500", "15000", "180000"],
        ["Total", "", "4500", "15000", "180000"],
    ]).encode()

    from cyrenza.tools.vault import tabular
    with patch.object(tabular, "read_file_bytes", create=True):
        with patch("cyrenza.vault.storage.read_file_bytes", new=AsyncMock(return_value=csv_bytes)):
            res = asyncio.run(tabular.read_tabular(
                storage_path="x.csv", document_type="csv"))
    assert "normalized" in res
    assert res["normalized"]["headers"][0] == "Unit"
    assert res["normalized"]["totals_check"][0]["ties"] is True


def test_narrow_title_row_does_not_truncate_wider_csv_table():
    from cyrenza.tools.vault.tabular import _parse_csv

    csv_bytes = (
        b"Cape Point Centre Rent Roll\n"
        b"Premises,Lessee,GLA,Passing Rental p.m.\n"
        b"G01,Harbour Foods,1250,R225000\n"
    )
    parsed = _parse_csv(csv_bytes, max_rows=100)
    assert len(parsed["headers"]) == 4
    assert parsed["rows"][0] == [
        "Premises", "Lessee", "GLA", "Passing Rental p.m.",
    ]


def test_repeated_header_inside_table_is_removed():
    grid = [
        ["Premises", "Lessee", "Monthly Rent"],
        ["G01", "Harbour Foods", "R225000"],
        ["Premises", "Lessee", "Monthly Rent"],
        ["F02", "Table Mountain Advisory", "R112500"],
    ]
    normalized = normalize_table(grid)
    assert normalized["row_count"] == 2
    assert normalized["dropped_repeated_headers"] == 1
