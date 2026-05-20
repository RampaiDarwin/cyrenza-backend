"""Capability 2 — reviewer emits optional conviction/specificity scores.

Verifies the parser tolerates:
  * absence of the new fields (legacy reviewer prompts continue to work)
  * non-integer / out-of-range values (score coerces to None, we don't
    crash on a hallucinated string)
  * all four valid shapes (both scores, one score only, neither score)
and surfaces the rationale when provided.
"""

from __future__ import annotations

from cyrenza.tools.artifact_synthesis.reviewer import _parse_reviewer_output


REVIEWER_MODEL = "claude-opus-4-6"


def test_parser_extracts_both_scores_and_rationales():
    raw = """```json
{
  "passed": true,
  "issues": [],
  "conviction_score": 8,
  "conviction_rationale": "Explicit APPROVE recommendation with DSCR citation.",
  "specificity_score": 9,
  "specificity_rationale": "Every number anchored to a source."
}
```"""
    v = _parse_reviewer_output(raw, reviewer_model=REVIEWER_MODEL)
    assert v.passed
    assert v.conviction_score == 8
    assert v.specificity_score == 9
    assert "APPROVE" in v.conviction_rationale
    assert "anchored" in v.specificity_rationale


def test_parser_tolerates_absent_scores_legacy_shape():
    raw = """```json
{
  "passed": true,
  "issues": []
}
```"""
    v = _parse_reviewer_output(raw, reviewer_model=REVIEWER_MODEL)
    assert v.passed
    assert v.conviction_score is None
    assert v.specificity_score is None
    assert v.conviction_rationale == ""
    assert v.specificity_rationale == ""


def test_parser_tolerates_out_of_range_scores():
    raw = """```json
{
  "passed": true,
  "issues": [],
  "conviction_score": 42,
  "specificity_score": -3
}
```"""
    v = _parse_reviewer_output(raw, reviewer_model=REVIEWER_MODEL)
    # Both out-of-range values coerced to None rather than crashing
    assert v.conviction_score is None
    assert v.specificity_score is None


def test_parser_tolerates_stringy_score_values():
    raw = """```json
{
  "passed": true,
  "issues": [],
  "conviction_score": "high",
  "specificity_score": 7
}
```"""
    v = _parse_reviewer_output(raw, reviewer_model=REVIEWER_MODEL)
    assert v.conviction_score is None
    assert v.specificity_score == 7


def test_scores_payload_is_empty_when_no_scores_set():
    raw = """```json
{"passed": true, "issues": []}
```"""
    v = _parse_reviewer_output(raw, reviewer_model=REVIEWER_MODEL)
    assert v.scores_payload() == {}


def test_scores_payload_carries_rationale_when_present():
    raw = """```json
{
  "passed": true,
  "issues": [],
  "conviction_score": 4,
  "conviction_rationale": "Wishy-washy on the financing decision."
}
```"""
    v = _parse_reviewer_output(raw, reviewer_model=REVIEWER_MODEL)
    payload = v.scores_payload()
    assert payload["conviction_score"] == 4
    assert "Wishy-washy" in payload["conviction_rationale"]
    # specificity was absent, so it's omitted from the payload entirely
    assert "specificity_score" not in payload
