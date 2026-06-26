"""The calculator must evaluate the annotated, spreadsheet-style arithmetic
models actually emit — currency symbols, thousands commas, 'x' for multiply,
unit labels, '//' annotation prefixes — not just clean Python.

Regression for a live Bedrock failure: an underwriting turn died because three
calculator calls like ``// 12 x 2BR @ $829 + 13 x 3BR @ $949`` syntax-errored,
tripping the tool circuit breaker and truncating the whole analysis.
"""
import pytest

from cyrenza.tools.calculator import _normalise_expr, _safe_eval


@pytest.mark.parametrize(
    "expr,expected",
    [
        ("12*829+13*949", 12 * 829 + 13 * 949),                      # clean still works
        ("// 12 x 2BR @ $829 + 13 x 3BR @ $949", 12 * 829 + 13 * 949),  # THE live failure
        ("12 x 2BR @ $895 + 13 x 3BR @ $995", 12 * 895 + 13 * 995),
        ("$1,545,365 - $92,964", 1_545_365 - 92_964),                 # currency + commas
        ("R4,200 * 12", 4200 * 12),                                   # ZAR prefix
        ("267420 / 0.05", 267420 / 0.05),                             # NOI / cap = value
        ("(158410 - 173589)", 158410 - 173589),                      # the NOI gap (negative)
        ("10 ^ 2", 100),                                             # caret power
        ("1,000,000 + 500,000", 1_500_000),
        ("267420 - 17450 - 21000 - 8022.60", 267420 - 17450 - 21000 - 8022.60),
    ],
)
def test_normalised_eval(expr, expected):
    assert _safe_eval(expr) == pytest.approx(expected)


def test_label_line_dropped_math_line_kept():
    # the exact two-line shape the model sent: a prose label, then the math
    expr = (
        "// RENT ROLL — unit-by-unit monthly rents from the actual rent roll\n"
        "// 12 x 2BR @ $829 + 13 x 3BR @ $949"
    )
    assert _safe_eval(expr) == pytest.approx(12 * 829 + 13 * 949)


def test_pure_label_raises_guiding_error():
    with pytest.raises(ValueError, match="PURE arithmetic"):
        _safe_eval("// just a note, no math here")


def test_unparseable_raises_guiding_error():
    with pytest.raises(ValueError, match="PURE arithmetic"):
        _safe_eval("12 +* 3")


def test_normalise_strips_annotations():
    assert _normalise_expr("// 12 x 2BR @ $829 + 13 x 3BR @ $949") == "12 * 829 + 13 * 949"
