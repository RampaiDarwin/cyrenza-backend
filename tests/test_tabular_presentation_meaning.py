from types import SimpleNamespace as Row

import pytest

from cyrenza.cre.tabular_terms import format_tabular_value
from cyrenza.tools.tabular import _tabular_presentation


@pytest.mark.parametrize("value,kind,config,expected", [
    (5416.666666666667, "money", {"currency": "USD"}, "USD 5,416.67"),
    (0.065, "percent", {}, "6.50%"),
    (1.25, "ratio", {}, "1.25x"),
    (12400, "area", {"unit": "sf"}, "12,400 sf"),
    (5000, "number", {}, "5,000"),
    ("2029-03-31", "date", {}, "31 Mar 2029"),
    ("Company 123", "text", {}, "Company 123"),
    (float("nan"), "number", {}, "Not established"),
])
def test_professional_display_preserves_meaning(value, kind, config, expected):
    assert format_tabular_value(value, kind, config) == expected


def test_comparison_preview_keeps_the_subject_and_formats_without_changing_value():
    cell = Row(row_id="alpha", column_id="cost", value=5416.666666666667, display_value="5416.666666666667")
    result = _tabular_presentation(work=None,
        review=Row(id="table", title="Lenders", purpose="Compare costs", row_subject_type="loan_proposal", version=1),
        columns=[Row(id="cost", key="monthly_cost", label="Monthly cost", data_type="money", format_config={"currency": "USD"})],
        rows=[Row(id="alpha", label="Alpha Bank")], cells=[cell])
    assert result["columns"][0] == {"key": "__subject", "label": "Loan proposal"}
    assert result["rows"][0]["values"] == {"__subject": "Alpha Bank", "monthly_cost": "USD 5,416.67"}
    assert cell.value == 5416.666666666667


def test_subject_cannot_be_lost_to_the_public_column_limit():
    columns = [Row(id=f"col-{n}", key=f"field_{n}", label=f"Field {n}",
        data_type="text", format_config={}) for n in range(20)]
    result = _tabular_presentation(work=None,
        review=Row(id="table", title="Many fields", purpose="Inspect", row_subject_type="tenant", version=1),
        columns=columns, rows=[Row(id="first", label="Tenant A")], cells=[])
    assert len(result["columns"]) == 12
    assert result["columns"][0]["key"] == "__subject"
    assert result["rows"][0]["values"]["__subject"] == "Tenant A"
