"""PR4.E2 — XLSX renderer applies the provenance text pass.

Pre-fix, an XLSX whose ``spec.content`` (markdown) carried inline
citation markers ([PROV:...] / [WEB:...] / [FACT:...]) shipped them
as literal strings inside cells, while the DOCX/PDF render of the
same artifact replaced them with compact ``[N]`` superscripts.

The fix:
  * Body content runs through ``apply_provenance_text_pass`` →
    markers replaced + Sources / Web Sources / Key Facts appendix
    rows appended.
  * String cells inside ``spec.table_data`` have markers stripped
    via the registry-driven helper (a multi-marker cell would read
    awkwardly as ``[1][W1]`` and the appendix already carries the
    full citation).
"""

from __future__ import annotations

from cyrenza.tools.artifact_renderers.xlsx import (
    XlsxRenderer,
    _strip_markers_in_cells,
)


def test_strip_markers_removes_prov_from_string_cell():
    table = {
        "headers": ["Metric", "Value"],
        "rows": [
            ["Revenue", "$120M [PROV:abc:f-9:7]"],
            ["EBITDA margin", "28% [WEB:abcdef0123:slate:2026-01-02]"],
        ],
    }
    out = _strip_markers_in_cells(table)
    assert out["rows"][0][1] == "$120M"
    assert out["rows"][1][1] == "28%"


def test_strip_markers_is_a_noop_when_no_markers_present():
    table = {"headers": ["A"], "rows": [["plain"]]}
    out = _strip_markers_in_cells(table)
    assert out == table


def test_strip_markers_walks_nested_dicts():
    table = {
        "sheets": [
            {
                "name": "Summary",
                "rows": [["Revenue [PROV:abc:f-9:7]"]],
            }
        ]
    }
    out = _strip_markers_in_cells(table)
    assert out["sheets"][0]["rows"][0][0] == "Revenue"


def test_strip_markers_handles_none():
    assert _strip_markers_in_cells(None) is None


def test_strip_markers_does_not_mutate_input():
    """Caller's input must be intact after the helper returns
    (sanitises a deepcopy, not the original)."""
    table = {"rows": [["[PROV:abc:f-9:7]"]]}
    _strip_markers_in_cells(table)
    assert table["rows"][0][0] == "[PROV:abc:f-9:7]"
