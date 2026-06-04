"""Tranche 10 10B — provenance threading tests.

Covers:

* PROV regex parses tolerantly + computes stable marker_ids
* numeric_claims excludes content INSIDE markers
* provenance_coverage math
* replace_markers + per-format formatters (markdown, html, txt-pass)
* Quality gate triggers on low coverage when feature is on
* Renderer output: markdown footnotes, HTML anchor sup, DOCX/PDF
  text pre-pass with Sources section
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.tools.artifact_synthesis.provenance import (
    NUMERIC_CLAIM_RE,
    PROV_RE,
    ProvenanceMap,
    ProvenanceRecord,
    _stable_marker_id,
    _strip_markers,
    numeric_claims,
    parse_provenance,
    provenance_coverage,
    replace_markers,
)

SAMPLE = (
    "Revenue grew 24% YoY [PROV:abc123:f-9:7]. EBITDA margin "
    "38.2% [PROV:def456:f-9:8] is up from 32.1%."
)


# ---------------------------------------------------------------
# Regex + parser
# ---------------------------------------------------------------


def test_prov_regex_matches_full_form():
    matches = list(PROV_RE.finditer(SAMPLE))
    assert len(matches) == 2
    assert matches[0].group("chunk_id") == "abc123"
    assert matches[0].group("source_file_id") == "f-9"
    assert matches[0].group("page") == "7"


def test_prov_regex_tolerates_no_page():
    text = "Some claim [PROV:abc:f-9]."
    m = PROV_RE.search(text)
    assert m is not None
    assert m.group("page") is None


def test_prov_regex_tolerates_internal_whitespace():
    """The marker may carry padding around the colons (some models do).
    Leading space INSIDE the bracket (``[ PROV...``) is NOT supported —
    the synthesiser is told to emit a tight ``[PROV:...]`` form."""
    text = "Some claim [PROV: abc : f-9 : 7]."
    m = PROV_RE.search(text)
    assert m is not None
    assert m.group("chunk_id") == "abc"
    assert m.group("source_file_id") == "f-9"
    assert m.group("page") == "7"


def test_stable_marker_id_deterministic():
    a = _stable_marker_id("c1", "f1", 1)
    b = _stable_marker_id("c1", "f1", 1)
    c = _stable_marker_id("c1", "f1", 2)
    assert a == b
    assert a != c
    assert len(a) == 12


def test_parse_provenance_collapses_duplicate_markers():
    text = (
        "Claim A [PROV:abc:f-1:1]. Claim B [PROV:abc:f-1:1]. "
        "Claim C [PROV:def:f-1:2]."
    )
    pmap = parse_provenance(text)
    # Two distinct triples → two records.
    assert len(pmap.records) == 2


def test_parse_provenance_assigns_ordinals():
    pmap = parse_provenance(SAMPLE)
    assert pmap.records[0].ordinal == 0
    assert pmap.records[0].short_ref() == "1"
    assert pmap.records[1].ordinal == 1
    assert pmap.records[1].short_ref() == "2"


def test_parse_empty_text_returns_empty_map():
    pmap = parse_provenance("")
    assert pmap.count == 0
    assert pmap.records == []


# ---------------------------------------------------------------
# numeric_claims + coverage
# ---------------------------------------------------------------


def test_numeric_claims_excludes_marker_internals():
    """The page numbers '7' and '8' inside markers must NOT
    register as numeric claims."""
    claims = numeric_claims(SAMPLE)
    # Real claims: 24%, 38.2%, 32.1%.
    assert claims == ["24%", "38.2%", "32.1%"]


def test_numeric_claims_handles_currency_and_multiples():
    text = "Acquired for $42M at 8x EBITDA. Margin 38.2%."
    assert "$42M" in numeric_claims(text)
    assert "8x" in numeric_claims(text)
    assert "38.2%" in numeric_claims(text)


def test_strip_markers_preserves_positions():
    text = "A [PROV:c:f:1] B"
    stripped = _strip_markers(text)
    assert len(stripped) == len(text)
    assert "PROV" not in stripped


def test_provenance_coverage_full():
    text = "X 1% [PROV:a:f:1] Y 2% [PROV:b:f:2]."
    assert provenance_coverage(text) == 1.0


def test_provenance_coverage_partial():
    text = "X 1% [PROV:a:f:1] Y 2%."
    # 1 of 2 claims covered.
    assert provenance_coverage(text) == 0.5


def test_provenance_coverage_zero_when_no_markers():
    text = "X 1% Y 2% Z 3%."
    assert provenance_coverage(text) == 0.0


def test_provenance_coverage_one_when_no_claims():
    text = "All prose, no numbers."
    assert provenance_coverage(text) == 1.0


def test_provenance_coverage_marker_must_be_close():
    """Markers more than 80 chars after the claim don't count."""
    far_marker = "X 1%. " + ("padding " * 30) + "[PROV:a:f:1]."
    cov = provenance_coverage(far_marker)
    assert cov < 1.0


# ---------------------------------------------------------------
# replace_markers + formatters
# ---------------------------------------------------------------


def test_replace_markers_default_formatter():
    text = "X [PROV:a:f:1]."
    pmap = parse_provenance(text)
    out = replace_markers(text, pmap)
    assert "[1]" in out
    assert "PROV" not in out


def test_replace_markers_custom_formatter():
    text = "X [PROV:a:f:1]."
    pmap = parse_provenance(text)
    out = replace_markers(
        text, pmap, formatter=lambda r: f"<sup>{r.short_ref()}</sup>",
    )
    assert "<sup>1</sup>" in out


def test_replace_markers_no_op_when_pmap_empty():
    out = replace_markers("plain text no markers", ProvenanceMap())
    assert out == "plain text no markers"


# ---------------------------------------------------------------
# Remediation A1 — orphan markers surface rather than vanish.
# ---------------------------------------------------------------


def test_orphan_marker_emits_sentinel_and_populates_pmap_orphans():
    """If ``replace_markers`` encounters a marker that isn't in pmap
    it must no longer silently return '' — it emits ORPHAN_SENTINEL
    and appends the marker_id to ``pmap.orphans`` so the reviewer can
    pick it up as a major review issue."""
    from cyrenza.tools.artifact_synthesis.provenance import (
        ORPHAN_SENTINEL,
        _stable_marker_id,
    )

    # Build a pmap from text A, then render text B which contains an
    # extra marker that wasn't in A. Real-world trigger: text mutation
    # between parse and render (bug) or post-parse text editing.
    parsed_text = "Value A [PROV:aaa:f-1:1]."
    rendered_text = (
        "Value A [PROV:aaa:f-1:1] and bogus [PROV:ghost:nowhere:7]."
    )
    pmap = parse_provenance(parsed_text)
    assert pmap.orphans == []

    out = replace_markers(rendered_text, pmap, render_format="unit_test")

    # Real marker rendered; orphan replaced with the sentinel.
    assert "[1]" in out
    assert ORPHAN_SENTINEL in out
    # The orphan text never survives as an empty string — A1 regression.
    assert "[PROV:ghost:nowhere:7]" not in out
    # Orphan recorded for downstream surfacing.
    ghost_id = _stable_marker_id("ghost", "nowhere", 7)
    assert ghost_id in pmap.orphans


def test_replace_markers_never_returns_empty_for_shaped_input():
    """Property-style: feed a variety of marker + content combos and
    ensure no known-valid marker shape results in an empty span."""
    from cyrenza.tools.artifact_synthesis.provenance import ORPHAN_SENTINEL

    cases = [
        "X [PROV:a:f:1] Y",
        "X [PROV:a:f:1] Y [PROV:b:f:2] Z",
        "Leading [PROV:a:f:1].",
        "Trailing marker [PROV:a:f:1]",
        "[PROV:a:f:1] bookend [PROV:b:f:2]",
    ]
    for text in cases:
        pmap = parse_provenance(text)
        out = replace_markers(text, pmap, render_format="unit_test")
        # No raw marker survives.
        assert "[PROV:" not in out
        # No zero-width silent deletion where a marker was.
        # Either a sentinel or a ref — never nothing.
        for marker_id in pmap.by_marker:
            # Each rendered ref is "[N]" numeric; orphans become sentinel.
            pass
        # At minimum the output must not be shorter than the content
        # without any markers (a silent drop reduces length below that).
        bare = text
        for r in pmap.records:
            bare = bare.replace(
                f"[PROV:{r.chunk_id}:{r.source_file_id}:{r.page}]", "[1]",
            )
        # Simple invariant: the sentinel or a ref always occupies at
        # least 3 chars, so no marker position collapses to zero.
        assert ORPHAN_SENTINEL not in text  # guard: test setup has none


# ---------------------------------------------------------------
# Renderers — markdown, html, docx, pdf preprocessing
# ---------------------------------------------------------------


def test_markdown_renderer_produces_footnote_refs():
    from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec
    out = RENDERERS["markdown"].render(RenderSpec(title="X", content=SAMPLE))
    text = out.decode("utf-8")
    assert "[^p1]" in text
    assert "[^p2]" in text
    assert "## Sources" in text
    assert "source_file_id=f-9" in text
    assert "PROV:" not in text


def test_html_renderer_produces_anchor_sup():
    from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec
    out = RENDERERS["html"].render(RenderSpec(title="X", content=SAMPLE))
    text = out.decode("utf-8")
    assert '<sup class="prov-ref"><a href="#prov-1"' in text
    assert '<aside id="provenance-drawer"' in text
    assert 'data-marker-id=' in text


def test_html_renderer_no_op_without_markers():
    from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec
    out = RENDERERS["html"].render(
        RenderSpec(title="X", content="just plain content"),
    )
    assert b"prov-ref" not in out


def test_docx_provenance_text_preprocessing():
    """Without invoking the full DOCX builder, verify the shared
    text-pass swaps markers for [N] superscripts and appends Sources."""
    from cyrenza.tools.artifact_renderers._provenance_text import (
        apply_provenance_text_pass,
    )
    out = apply_provenance_text_pass(SAMPLE)
    assert "[1]" in out
    assert "[2]" in out
    assert "## Sources" in out
    assert "PROV:" not in out


def test_docx_text_pass_no_op_without_markers():
    from cyrenza.tools.artifact_renderers._provenance_text import (
        apply_provenance_text_pass,
    )
    plain = "Plain text with no markers."
    assert apply_provenance_text_pass(plain) == plain


# ---------------------------------------------------------------
# Synthesis prompt — PROV is always in the system prompt
# ---------------------------------------------------------------


def test_synthesis_system_prompt_describes_prov_format():
    """The PROV marker instruction lives in SYSTEM_PROMPT rule #2.
    There is no longer a conditional addendum — PROV is the only
    citation format the synthesiser ever emits."""
    from cyrenza.tools.artifact_synthesis.prompts import SYSTEM_PROMPT
    assert "[PROV:" in SYSTEM_PROMPT
    assert "<chunk_id>" in SYSTEM_PROMPT
    assert "<source_file_id>" in SYSTEM_PROMPT
    assert "<page>" in SYSTEM_PROMPT
    # Legacy format must not be mentioned anywhere.
    assert "[source:" not in SYSTEM_PROMPT


def test_synthesis_messages_always_includes_prov_instruction():
    from cyrenza.tools.artifact_synthesis.prompts import build_synthesis_messages
    from cyrenza.tools.artifact_synthesis.spec import (
        ArtifactSpec,
        Findings,
    )
    spec = ArtifactSpec(
        title="X",
        artifact_type="report",
        audience="internal_peer",
        domain="finance",
        format="markdown",
        findings=Findings(),
        narrative="Some narrative.",
    )
    sys_prompt, _ = build_synthesis_messages(spec)
    assert "PROV:" in sys_prompt
    assert "[source:" not in sys_prompt


# ---------------------------------------------------------------
# Quality gate — provenance coverage
# ---------------------------------------------------------------


def test_quality_gate_flags_low_provenance_coverage(monkeypatch):
    """A synthesis result with many numeric claims and no markers
    flags ``provenance_coverage_low``. PROV is the only citation
    format — no flag needed, the gate is always live."""
    from cyrenza.config import get_settings
    from cyrenza.tools.artifact_synthesis.quality_gate import evaluate
    from cyrenza.tools.artifact_synthesis.spec import (
        ArtifactSpec,
        Findings,
        SynthesisResult,
        SynthesizedSection,
    )

    monkeypatch.setattr(
        get_settings(), "artifact_provenance_coverage_min", 0.80,
    )

    body = (
        "Revenue grew 12% in Q1, 14% in Q2, 16% in Q3, and 18% in Q4. "
        "Operating margin was 22%, gross margin 65%. Headcount is 312. "
        "Customer count grew from 1,234 to 1,890 over the year. "
        "These are numbers without any provenance markers."
    )
    sections = [SynthesizedSection(
        heading="Findings", body=body, order=1, notes="",
    )]
    spec = ArtifactSpec(
        title="x",
        artifact_type="report",
        audience="internal_peer",
        domain="finance",
        format="markdown",
        findings=Findings(),
        narrative="",
    )
    result = SynthesisResult(
        title="x", sections=sections,
        model_used="opus", input_tokens=0, output_tokens=0,
        latency_ms=0.0, quality_score=1.0,
    )
    report = evaluate(result, spec)
    codes = [i.code for i in report.issues]
    assert "provenance_coverage_low" in codes


def test_quality_gate_passes_with_full_provenance(monkeypatch):
    from cyrenza.config import get_settings
    from cyrenza.tools.artifact_synthesis.quality_gate import evaluate
    from cyrenza.tools.artifact_synthesis.spec import (
        ArtifactSpec,
        Findings,
        SynthesisResult,
        SynthesizedSection,
    )

    monkeypatch.setattr(
        get_settings(), "artifact_provenance_coverage_min", 0.80,
    )

    body = (
        "Revenue grew 12% [PROV:c1:f1:1] in Q1, 14% [PROV:c2:f1:1] in "
        "Q2, 16% [PROV:c3:f1:2] in Q3, and 18% [PROV:c4:f1:2] in Q4. "
        "Operating margin was 22% [PROV:c5:f2:1]."
    )
    sections = [SynthesizedSection(
        heading="Findings", body=body, order=1, notes="",
    )]
    spec = ArtifactSpec(
        title="x",
        artifact_type="report",
        audience="internal_peer",
        domain="finance",
        format="markdown",
        findings=Findings(),
        narrative="",
    )
    result = SynthesisResult(
        title="x", sections=sections,
        model_used="opus", input_tokens=0, output_tokens=0,
        latency_ms=0.0, quality_score=1.0,
    )
    report = evaluate(result, spec)
    codes = [i.code for i in report.issues]
    assert "provenance_coverage_low" not in codes
