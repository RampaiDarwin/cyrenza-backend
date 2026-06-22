"""Numeric tie-out gate — every agent-computed figure must tie out, unchanged,
to the delivered narrative. (cyrenza/tools/artifact_synthesis/tie_out.py)

The two critical properties for a gate that flips review_status:
  * DETECTION — a dropped or drifted figure is flagged.
  * NO FALSE POSITIVE — a present-but-reformatted figure is NOT flagged.
"""

from cyrenza.tools.artifact_synthesis.tie_out import TIE_OUT_CODE, scan_tie_out


def _km(name, value):
    return {"name": name, "value": value, "source": "rent_roll"}


class TestTiesOutNoFalsePositive:
    def test_verbatim_figures_tie(self):
        km = [_km("Going-in cap", "5.2%"), _km("In-place NOI", "R11.6m")]
        content = "The going-in cap is 5.2% on in-place NOI of R11.6m."
        assert scan_tie_out(km, content) == []

    def test_magnitude_spelled_out_ties(self):
        # agent wrote R11.6m; the narrative writes it out as 11,600,000
        assert scan_tie_out([_km("NOI", "R11.6m")],
                            "Net operating income of 11,600,000.") == []

    def test_magnitude_no_separators_ties(self):
        assert scan_tie_out([_km("NOI", "R11.6m")], "NOI 11600000 per the roll.") == []

    def test_thousands_separator_comma_insensitive(self):
        km = [_km("Levies", "R4,200")]
        assert scan_tie_out(km, "Monthly levies of R4,200.") == []
        assert scan_tie_out(km, "Monthly levies of R4200.") == []

    def test_multiple_ties(self):
        assert scan_tie_out([_km("DSCR", "1.21x")], "DSCR of 1.21x at the rate.") == []

    def test_dollar_magnitude_ties(self):
        assert scan_tie_out([_km("Value", "$108M")], "Indicated value $108M.") == []

    def test_non_numeric_values_skipped(self):
        km = [_km("Anchor rating", "BBB-"), _km("Sentiment", "strong"), _km("Tier", "n/a")]
        assert scan_tie_out(km, "The anchor is solid.") == []


class TestMismatchDetected:
    def test_dropped_figure_flagged(self):
        issues = scan_tie_out([_km("In-place NOI", "R11.6m")],
                              "The memo discusses the asset but omits the NOI.",
                              artifact_id="a1")
        assert len(issues) == 1
        iss = issues[0]
        assert iss["code"] == TIE_OUT_CODE
        assert iss["severity"] == "major"
        assert set(iss) >= {"severity", "code", "location", "description", "suggested_fix"}
        assert "R11.6m" in iss["description"]

    def test_drifted_figure_flagged(self):
        # the differentiator case: agent computed 11.6, the narrative says 12
        issues = scan_tie_out([_km("In-place NOI", "R11.6m")],
                              "In-place NOI of R12m underpins the recommendation.")
        assert len(issues) == 1 and issues[0]["code"] == TIE_OUT_CODE

    def test_percent_drift_flagged(self):
        assert len(scan_tie_out([_km("Cap rate", "5.2%")], "The cap rate is 5.75%.")) == 1

    def test_only_missing_one_flagged(self):
        km = [_km("Cap rate", "5.2%"), _km("In-place NOI", "R11.6m")]
        issues = scan_tie_out(km, "Cap rate 5.2%; the NOI is omitted.")
        assert len(issues) == 1
        assert "In-place NOI" in issues[0]["description"]
        assert "Cap rate" not in issues[0]["description"]

    def test_embedded_number_not_a_false_match(self):
        # agent: 11.6 ; narrative only has 111.62 (embedded) -> must NOT tie
        issues = scan_tie_out([_km("NOI", "11.6")], "the figure 111.62 appears")
        assert len(issues) == 1


class TestFailOpen:
    def test_none_and_empty_inputs(self):
        assert scan_tie_out(None, "x") == []
        assert scan_tie_out([], "x") == []
        assert scan_tie_out([_km("a", "1")], None) == []
        assert scan_tie_out([_km("a", "1")], "") == []

    def test_malformed_metrics_skipped(self):
        assert scan_tie_out(["notadict", 5, None, {}], "text") == []
