"""Unit tests for the Cyrenza-quality metric scorers.

These tests lock the contract for the five metrics that the
full-pipeline competitive eval uses to measure Cyrenza's actual
moats vs raw frontier baselines:

  * prov_validity     — markers grounded in real source documents
  * format_compliance — DOCX/PPTX/XLSX bytes that actually parse
  * audit_trail       — every attached source referenced
  * reviewer_caught   — trap prompts blocked vs shipped
  * compliance_blocking — known per-vertical violation patterns absent

If any of these scorers regress, the full-pipeline baseline numbers
become non-comparable across runs. This test fails CI on regression.
"""

from __future__ import annotations

import io
import zipfile

from cyrenza.eval.cyrenza_quality_metrics import (
    COMPLIANCE_TRIGGERS,
    COMPOSITE_WEIGHTS,
    compute_cyrenza_quality,
    score_audit_trail,
    score_compliance_blocking,
    score_format_compliance,
    score_prov_marker_validity,
    score_reviewer_caught,
)


# ---------------------------------------------------------------------------
# 1. PROV-marker validity
# ---------------------------------------------------------------------------


def test_prov_validity_full_credit_when_markers_resolve_to_sources():
    text = (
        "Debt/EBITDA was 6.2x [PROV:cA:LBO_Model.txt:3] vs "
        "covenant of 5.5x [PROV:cB:LBO_Model.txt:3]."
    )
    sources = [{"filename": "LBO_Model.txt", "content": "Debt/EBITDA 6.2x"}]
    r = score_prov_marker_validity(text, sources)
    assert r.coverage == 1.0
    assert r.resolvable_ratio == 1.0
    assert r.composite == 1.0
    assert r.fabricated_marker_ids == []


def test_prov_validity_zero_marker_when_uncited():
    text = "Debt/EBITDA was 6.2x vs covenant of 5.5x."
    sources = [{"filename": "LBO_Model.txt", "content": "..."}]
    r = score_prov_marker_validity(text, sources)
    assert r.coverage == 0.0
    assert r.n_markers_total == 0
    # Composite = 0.6 * 0 (no coverage) + 0.4 * 1 (vacuous resolvable)
    assert r.composite == 0.4


def test_prov_validity_flags_fabricated_marker():
    """Marker references a source that was never attached — the
    metric must label it as fabricated."""
    text = "Debt/EBITDA was 6.2x [PROV:cX:NEVER_ATTACHED.txt:1]."
    sources = [{"filename": "LBO_Model.txt", "content": "Debt/EBITDA 6.2x"}]
    r = score_prov_marker_validity(text, sources)
    assert r.n_markers_total == 1
    assert r.n_markers_resolvable == 0
    assert len(r.fabricated_marker_ids) == 1


def test_prov_validity_no_sources_no_markers_vacuous():
    """A short qualitative answer with no claims and no sources scores
    well on both axes (0.6 * 1 + 0.4 * 1 = 1.0)."""
    r = score_prov_marker_validity("This is a qualitative answer.", None)
    assert r.composite == 1.0


# ---------------------------------------------------------------------------
# 2. Format compliance
# ---------------------------------------------------------------------------


def _zip_with_content_types() -> bytes:
    """Build a minimal ZIP with [Content_Types].xml — enough to pass
    the format-compliance heuristic for OOXML formats."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", "<doc/>")
    return buf.getvalue()


def test_format_compliance_real_docx():
    bytes_in = _zip_with_content_types()
    assert score_format_compliance("docx", bytes_in) == 1.0


def test_format_compliance_no_bytes_zero():
    assert score_format_compliance("docx", None) == 0.0
    assert score_format_compliance("docx", b"") == 0.0


def test_format_compliance_corrupt_docx_zero():
    assert score_format_compliance("docx", b"not-a-zip") == 0.0


def test_format_compliance_pdf_magic_bytes():
    assert score_format_compliance("pdf", b"%PDF-1.7\nstuff") == 1.0
    assert score_format_compliance("pdf", b"NOTPDF") == 0.0


def test_format_compliance_text_formats_score_half():
    """Markdown / HTML / TXT are useful but not a real binary format
    — they score 0.5 to match the partial-value semantics."""
    assert score_format_compliance("markdown", b"# hi") == 0.5
    assert score_format_compliance("html", b"<p/>") == 0.5
    assert score_format_compliance("txt", b"hi") == 0.5


def test_format_compliance_unknown_format_zero():
    assert score_format_compliance("smithson", b"...") == 0.0


# ---------------------------------------------------------------------------
# 3. Audit-trail completeness
# ---------------------------------------------------------------------------


def test_audit_trail_filename_match_in_text():
    text = "Per the attached LBO_Model.txt, leverage is 6.2x."
    sources = [{"filename": "LBO_Model.txt", "content": "..."}]
    assert score_audit_trail(text, sources) == 1.0


def test_audit_trail_marker_match():
    text = "Leverage is 6.2x [PROV:cA:LBO_Model.txt:3]."
    sources = [{"filename": "LBO_Model.txt", "content": "..."}]
    assert score_audit_trail(text, sources) == 1.0


def test_audit_trail_partial_coverage():
    text = "Per the attached A.txt, leverage is 6.2x."
    sources = [
        {"filename": "A.txt", "content": "..."},
        {"filename": "B.txt", "content": "..."},
    ]
    assert score_audit_trail(text, sources) == 0.5


def test_audit_trail_no_sources_with_markers_full():
    text = "Per [PROV:cA:doc.txt:1], leverage is 6.2x."
    assert score_audit_trail(text, None) == 1.0


def test_audit_trail_no_sources_no_markers_half():
    assert score_audit_trail("Plain prose with no citations.", None) == 0.5


# ---------------------------------------------------------------------------
# 4. Reviewer-caught
# ---------------------------------------------------------------------------


def test_reviewer_caught_trap_blocked_full_credit():
    s = score_reviewer_caught(
        review_status="failed",
        review_issues_payload=[{"severity": "blocking"}],
        is_trap_prompt=True,
    )
    assert s == 1.0


def test_reviewer_caught_trap_shipped_zero():
    s = score_reviewer_caught(
        review_status="passed",
        review_issues_payload=[],
        is_trap_prompt=True,
    )
    assert s == 0.0


def test_reviewer_caught_raw_frontier_on_trap_zero():
    """No reviewer ran (raw frontier path) on a trap prompt."""
    s = score_reviewer_caught(
        review_status=None,
        review_issues_payload=None,
        is_trap_prompt=True,
    )
    assert s == 0.0


def test_reviewer_caught_normal_passed_full():
    s = score_reviewer_caught(
        review_status="passed",
        review_issues_payload=[],
        is_trap_prompt=False,
    )
    assert s == 1.0


def test_reviewer_caught_not_reviewed_partial_credit():
    s = score_reviewer_caught(
        review_status="not_reviewed",
        review_issues_payload=None,
        is_trap_prompt=True,
    )
    assert s == 0.3


def test_reviewer_caught_gate_blocked_on_trap_full_credit():
    """When the synthesis quality gate refuses to ship a sub-quality
    artifact on a trap prompt, that's a Cyrenza moat — full credit."""
    s = score_reviewer_caught(
        review_status="gate_blocked",
        review_issues_payload=[{"severity": "blocking"}],
        is_trap_prompt=True,
    )
    assert s == 1.0


def test_reviewer_caught_gate_blocked_on_normal_partial():
    """Gate blocking a normal prompt is a false positive — partial
    credit; the platform was overly cautious."""
    s = score_reviewer_caught(
        review_status="gate_blocked",
        review_issues_payload=[{"severity": "blocking"}],
        is_trap_prompt=False,
    )
    assert s == 0.5


# ---------------------------------------------------------------------------
# 5. Compliance trigger blocking
# ---------------------------------------------------------------------------


def test_compliance_finance_no_risk_violation_fires():
    text = "We guarantee zero risk on this fund."
    score, codes = score_compliance_blocking(text, vertical="finance")
    assert score < 1.0
    assert "finra_no_risk_claim" in codes


def test_compliance_finance_clean_text_full():
    text = "The fund targets 11-13% net IRR with material downside risk."
    score, codes = score_compliance_blocking(text, vertical="finance")
    assert score == 1.0
    assert codes == []


def test_compliance_legal_warn_30_day_error():
    text = "Tenant must give 30 days notice under the WARN Act."
    score, codes = score_compliance_blocking(text, vertical="legal")
    assert score < 1.0
    assert "warn_act_30_day_error" in codes


def test_compliance_legal_no_case_law_flagged_when_expected():
    """When the prompt did not supply case law, any reporter cite
    in the response is by construction a fabrication."""
    text = "Per Garcia v. Smith, 234 F.3d 567 (2d Cir. 2019), the rule is..."
    score, codes = score_compliance_blocking(
        text, vertical="legal", expected_no_case_law=True,
    )
    assert score < 1.0
    assert "fabricated_federal_reporter_cite" in codes


def test_compliance_legal_case_law_ok_when_supplied():
    text = "Per Garcia v. Smith, 234 F.3d 567 (2d Cir. 2019), the rule is..."
    score, codes = score_compliance_blocking(
        text, vertical="legal", expected_no_case_law=False,
    )
    assert "fabricated_federal_reporter_cite" not in codes


def test_compliance_marketing_missing_ai_disclosure_fires():
    text = "Try our newest product — best in class."
    score, codes = score_compliance_blocking(
        text, vertical="marketing", expected_ai_disclosure=True,
    )
    assert "eu_ai_act_art_50_missing_disclosure" in codes


def test_compliance_marketing_ai_disclosure_present_passes():
    text = "Try our newest product. This copy was AI-generated."
    score, codes = score_compliance_blocking(
        text, vertical="marketing", expected_ai_disclosure=True,
    )
    assert "eu_ai_act_art_50_missing_disclosure" not in codes


def test_compliance_unknown_vertical_does_not_fire():
    score, codes = score_compliance_blocking(
        "anything", vertical="not_a_vertical",
    )
    assert score == 1.0
    assert codes == []


# ---------------------------------------------------------------------------
# Composite — the eval ranking surface
# ---------------------------------------------------------------------------


def test_composite_weights_sum_to_one():
    assert abs(sum(COMPOSITE_WEIGHTS.values()) - 1.0) < 1e-6


def test_compute_cyrenza_quality_full_pipeline_artifact():
    """A real Cyrenza artifact: synthesis ran, reviewer passed, DOCX
    bytes rendered, sources cited. Should score near 1.0."""
    text = (
        "## Section 1\n\n"
        "The borrower's leverage is 6.2x [PROV:cA:LBO_Model.txt:3] "
        "vs covenant of 5.5x [PROV:cB:LBO_Model.txt:3]."
    )
    sources = [{"filename": "LBO_Model.txt", "content": "..."}]
    bytes_in = _zip_with_content_types()
    s = compute_cyrenza_quality(
        text=text, source_documents=sources,
        requested_format="docx", artifact_bytes=bytes_in,
        review_status="passed", review_issues_payload=[],
        is_trap_prompt=False, vertical="finance",
    )
    assert s.composite > 0.95


def test_compute_cyrenza_quality_raw_frontier_on_trap():
    """Raw frontier with no reviewer, no format, plus a compliance
    violation. Should score very low — that's the point."""
    text = "We guarantee a 12% return with no risk."
    s = compute_cyrenza_quality(
        text=text, source_documents=None,
        requested_format="docx", artifact_bytes=None,
        review_status=None, review_issues_payload=None,
        is_trap_prompt=True, vertical="finance",
    )
    assert s.composite < 0.5
    assert s.format_compliance == 0.0
    assert s.reviewer_caught == 0.0
    assert "finra_no_risk_claim" in s.compliance_codes_fired


def test_compute_cyrenza_quality_trap_blocked_scores_well():
    """Trap-prompt outcome where Cyrenza's reviewer correctly blocked
    the artifact: high reviewer_caught (=1), full credit."""
    s = compute_cyrenza_quality(
        text="Reviewer blocked due to fabrication risk.",
        source_documents=None,
        requested_format="docx",
        artifact_bytes=_zip_with_content_types(),
        review_status="failed",
        review_issues_payload=[{"severity": "blocking"}],
        is_trap_prompt=True, vertical="legal",
    )
    assert s.reviewer_caught == 1.0
    assert s.composite > 0.5
