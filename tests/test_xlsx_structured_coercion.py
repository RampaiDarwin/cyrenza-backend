"""2026-06-11 — founder catch: a rent-roll 'workbook' shipped as 42 rows of
chat narration ('Now let me compute…') in column A, with the real markdown
tables trapped as strings inside cells. Deliverables are authored from
structure; the coercion ladder upgrades or refuses."""

from cyrenza.tools.create_artifact import (
    _coerce_xlsx_table_data,
    _markdown_tables_to_sheets,
)

BODY = """Now let me compute the expiry profile.

### 1. Normalized Tenancy Schedule

| Suite | Tenant | GLA | Rent |
|---|---|---|---|
| G01 | National Grocer | 3200 | 592000 |
| 1A | Meridian | 2100 | 346500 |

### 2. The Five Numbers

| Metric | Value |
|---|---|
| WALT | 2.56 |
| Occupancy | 91.0% |
"""


class TestMarkdownTableParsing:
    def test_parses_tables_with_heading_names(self):
        sheets = _markdown_tables_to_sheets(BODY)
        assert len(sheets) == 2
        assert sheets[0]["sheet_name"].startswith("Normalized Tenancy")
        assert sheets[0]["headers"] == ["Suite", "Tenant", "GLA", "Rent"]
        assert sheets[0]["rows"][0][1] == "National Grocer"
        assert sheets[1]["sheet_name"].startswith("The Five Numbers")

    def test_narration_never_becomes_rows(self):
        sheets = _markdown_tables_to_sheets(BODY)
        all_cells = " ".join(
            str(c) for s in sheets for r in s["rows"] for c in r
        )
        assert "Now let me" not in all_cells

    def test_no_tables_returns_empty(self):
        assert _markdown_tables_to_sheets("Just prose, no grids.") == []


class TestCoercionLadder:
    def test_real_caller_table_data_wins(self):
        td = {"headers": ["A"], "rows": [[1]]}
        out, err = _coerce_xlsx_table_data(
            table_data=td, findings={"tables": []},
            body_text=BODY, artifact_type="rent_roll_analysis")
        assert err is None and out is td

    def test_findings_tables_upgrade(self):
        out, err = _coerce_xlsx_table_data(
            table_data=None,
            findings={"tables": [{"title": "Schedule",
                                  "headers": ["Suite", "Rent"],
                                  "rows": [["G01", 592000]]}]},
            body_text="", artifact_type="rent_roll_analysis")
        assert err is None
        assert out["sheets"][0]["sheet_name"] == "Schedule"

    def test_markdown_body_upgrade(self):
        out, err = _coerce_xlsx_table_data(
            table_data=None, findings={},
            body_text=BODY, artifact_type="rent_roll_analysis")
        assert err is None and len(out["sheets"]) == 2

    def test_tabular_type_refuses_prose_only(self):
        out, err = _coerce_xlsx_table_data(
            table_data=None, findings={},
            body_text="Pure narration. No grids anywhere.",
            artifact_type="rent_roll_analysis")
        assert err is not None and "not a deliverable" in err

    def test_non_tabular_type_keeps_fallback(self):
        out, err = _coerce_xlsx_table_data(
            table_data=None, findings={},
            body_text="Pure narration.", artifact_type="report")
        assert err is None and out is None
