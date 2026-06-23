"""Tests for [WEB:...] provenance (Remediation Phase 3).

Covers:
  * Marker grammar + parser round-trip.
  * Parse with mixed vault + web markers yields correct ordinals in
    their own sequences ([1]..[N], [W1]..[WN]).
  * Quality gate counts a claim cited with [WEB:...] as covered.
  * Renderers split the Sources / Web Sources appendices per format
    and preserve marker ids for FE interactivity.
  * web_search.citation_marker is the shape the parser accepts.
  * URL normalisation (fragment stripped; www/m prefixes dropped)
    produces deterministic url_hash / domain.
"""

from __future__ import annotations

from cyrenza.tools.artifact_synthesis.provenance import (
    ORPHAN_SENTINEL,
    SOURCE_TYPE_VAULT,
    SOURCE_TYPE_WEB,
    WEB_RE,
    compute_url_hash,
    parse_provenance,
    provenance_coverage,
    replace_markers,
)

# ---------------------------------------------------------------------
# Grammar + parser
# ---------------------------------------------------------------------


class TestWebMarkerGrammar:
    def test_valid_marker_parses(self):
        text = "The Fed held steady [WEB:3f1c3b95dec2:reuters.com:2026-04-17]."
        m = WEB_RE.search(text)
        assert m
        assert m.group("url_hash") == "3f1c3b95dec2"
        assert m.group("domain") == "reuters.com"
        assert m.group("date") == "2026-04-17"

    def test_tolerates_interior_whitespace(self):
        text = "[WEB: 3f1c3b95dec2 : reuters.com : 2026-04-17 ]"
        m = WEB_RE.search(text)
        assert m

    def test_rejects_non_iso_date(self):
        bad = "[WEB:3f1c3b95dec2:reuters.com:04/17/2026]"
        assert WEB_RE.search(bad) is None

    def test_rejects_short_url_hash(self):
        bad = "[WEB:abc:reuters.com:2026-04-17]"
        assert WEB_RE.search(bad) is None

    def test_url_hash_accepts_slug_ids(self):
        # 2026-06-10 contract change: url_hash is no longer hex-only.
        # Models legitimately hand-construct WEB markers from findings
        # (no tool result to copy) — slug ids must match so they strip,
        # credit coverage, and render instead of leaking raw. The old
        # test here asserted hex-only rejection of "ZZZZZZZZZZZZ".
        slug = "[WEB:rode-q1-2026:rode.co.za:2026-03-15]"
        m = WEB_RE.search(slug)
        assert m and m.group("url_hash") == "rode-q1-2026"

    def test_rejects_url_hash_with_spaces(self):
        bad = "[WEB:has space:reuters.com:2026-04-17]"
        assert WEB_RE.search(bad) is None

    def test_domain_can_contain_hyphens_and_dots(self):
        text = "[WEB:3f1c3b95dec2:sub-domain.example.co.uk:2026-04-17]"
        m = WEB_RE.search(text)
        assert m
        assert m.group("domain") == "sub-domain.example.co.uk"


# ---------------------------------------------------------------------
# URL hash determinism
# ---------------------------------------------------------------------


class TestUrlHash:
    def test_strips_fragment(self):
        a = compute_url_hash("https://example.com/page")
        b = compute_url_hash("https://example.com/page#anchor")
        c = compute_url_hash("https://example.com/page#foo-bar")
        assert a == b == c

    def test_keeps_query_params(self):
        a = compute_url_hash("https://example.com/search?q=cats")
        b = compute_url_hash("https://example.com/search?q=dogs")
        assert a != b

    def test_12_hex_chars(self):
        h = compute_url_hash("https://example.com/x")
        assert len(h) == 12
        assert all(c in "0123456789abcdef" for c in h)

    def test_empty_url_returns_empty(self):
        assert compute_url_hash("") == ""
        assert compute_url_hash(None) == ""  # type: ignore[arg-type]


# ---------------------------------------------------------------------
# Mixed vault + web parsing
# ---------------------------------------------------------------------


SAMPLE_MIXED = (
    "Revenue was $5M [PROV:c1:f-1:5] and margin held at 20% "
    "[PROV:c2:f-1:6]. Per Reuters "
    "[WEB:3f1c3b95dec2:reuters.com:2026-04-17], the Fed held rates. "
    "Bloomberg [WEB:abc123def456:bloomberg.com:2026-04-16] also "
    "confirmed."
)


class TestParseProvenance:
    def test_parses_both_marker_types(self):
        pmap = parse_provenance(SAMPLE_MIXED)
        assert pmap.vault_count == 2
        assert pmap.web_count == 2
        assert pmap.count == 4

    def test_independent_ordinals(self):
        pmap = parse_provenance(SAMPLE_MIXED)
        vault_ords = [r.ordinal for r in pmap.records]
        web_ords = [r.ordinal for r in pmap.web_records]
        assert vault_ords == [0, 1]  # vault uses its own [1], [2]
        assert web_ords == [0, 1]    # web uses its own [W1], [W2]

    def test_short_ref_prefixes(self):
        pmap = parse_provenance(SAMPLE_MIXED)
        assert pmap.records[0].short_ref() == "1"
        assert pmap.records[1].short_ref() == "2"
        assert pmap.web_records[0].short_ref() == "W1"
        assert pmap.web_records[1].short_ref() == "W2"

    def test_source_type_on_records(self):
        pmap = parse_provenance(SAMPLE_MIXED)
        assert all(r.source_type == SOURCE_TYPE_VAULT for r in pmap.records)
        assert all(r.source_type == SOURCE_TYPE_WEB for r in pmap.web_records)

    def test_by_marker_indexes_both_types(self):
        pmap = parse_provenance(SAMPLE_MIXED)
        # Every record — vault + web — is individually findable.
        for rec in pmap.records:
            assert pmap.get(rec.marker_id) is rec
        for rec in pmap.web_records:
            assert pmap.get(rec.marker_id) is rec

    def test_duplicate_web_marker_collapses(self):
        text = (
            "First [WEB:3f1c3b95dec2:reuters.com:2026-04-17] and "
            "again [WEB:3f1c3b95dec2:reuters.com:2026-04-17]."
        )
        pmap = parse_provenance(text)
        assert pmap.web_count == 1


# ---------------------------------------------------------------------
# Coverage gate accepts either marker type
# ---------------------------------------------------------------------


class TestCoverage:
    def test_web_citation_counts_as_covered(self):
        text = (
            "The Fed held rates at 5.25% "
            "[WEB:3f1c3b95dec2:reuters.com:2026-04-17]. "
            "Treasury yields rose 12bps "
            "[WEB:abc123def456:bloomberg.com:2026-04-16]."
        )
        cov = provenance_coverage(text)
        assert cov == 1.0

    def test_mixed_vault_and_web_coverage(self):
        text = (
            "Revenue was $5M [PROV:c1:f-1:5]. Per Reuters, 10-year yields "
            "rose 12bps [WEB:3f1c3b95dec2:reuters.com:2026-04-17]."
        )
        cov = provenance_coverage(text)
        assert cov == 1.0

    def test_web_url_hash_not_mistaken_for_numeric(self):
        # If the stripper failed to blank out web markers, the hex
        # characters inside url_hash could be parsed as numeric
        # claims. Confirm that never happens.
        text = "[WEB:1234567890ab:example.com:2026-04-17]"
        cov = provenance_coverage(text)
        assert cov == 1.0  # no numeric claims


# ---------------------------------------------------------------------
# replace_markers with both types
# ---------------------------------------------------------------------


class TestReplaceMarkers:
    def test_default_formatters(self):
        pmap = parse_provenance(SAMPLE_MIXED)
        out = replace_markers(SAMPLE_MIXED, pmap, render_format="test")
        # Vault refs render [1]/[2]; web refs render [W1]/[W2].
        assert "[1]" in out
        assert "[2]" in out
        assert "[W1]" in out
        assert "[W2]" in out
        assert "[PROV:" not in out
        assert "[WEB:" not in out

    def test_orphan_web_marker_uses_sentinel(self):
        """Mirror of the vault-orphan A1 test: a web marker whose
        target is not in pmap must render as the sentinel, not
        silently vanish."""
        parsed_text = "Known [WEB:abc123def456:ok.com:2026-04-17]."
        rendered_text = (
            "Known [WEB:abc123def456:ok.com:2026-04-17] and "
            "ghost [WEB:deadbeefdead:nowhere.com:2026-04-17]."
        )
        pmap = parse_provenance(parsed_text)
        out = replace_markers(rendered_text, pmap, render_format="test")
        assert "[W1]" in out
        assert ORPHAN_SENTINEL in out
        assert "[WEB:deadbeefdead" not in out

    def test_web_formatter_override(self):
        pmap = parse_provenance(SAMPLE_MIXED)
        out = replace_markers(
            SAMPLE_MIXED, pmap,
            formatter=lambda r: f"(v{r.ordinal + 1})",
            web_formatter=lambda r: f"(w{r.ordinal + 1})",
            render_format="test",
        )
        assert "(v1)" in out and "(v2)" in out
        assert "(w1)" in out and "(w2)" in out


# ---------------------------------------------------------------------
# Renderers
# ---------------------------------------------------------------------


def _render(fmt: str, content: str) -> str:
    from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec
    return RENDERERS[fmt].render(
        RenderSpec(title="Test", content=content),
    ).decode("utf-8")


class TestRendererSplit:
    def test_markdown_produces_both_sections(self):
        out = _render("markdown", SAMPLE_MIXED)
        assert "## Sources" in out
        assert "## Web Sources" in out
        assert "[^p1]" in out and "[^p2]" in out
        assert "[^w1]" in out and "[^w2]" in out

    def test_html_produces_both_drawers(self):
        out = _render("html", SAMPLE_MIXED)
        assert 'id="provenance-drawer"' in out
        assert 'id="web-sources-drawer"' in out
        assert "reuters.com" in out
        assert "bloomberg.com" in out
        # Marker ids survive so the FE can cross-reference the row
        # in artifact_provenance.
        assert "data-marker-id=" in out

    def test_docx_pdf_text_pass_appends_web_sources(self):
        from cyrenza.tools.artifact_renderers._provenance_text import (
            apply_provenance_text_pass,
        )
        out = apply_provenance_text_pass(SAMPLE_MIXED, render_format="docx")
        assert "## Sources" in out
        assert "## Web Sources" in out
        # Domain + accessed date visible; URL NOT rendered (D3 policy).
        assert "reuters.com (accessed 2026-04-17)" in out
        assert "bloomberg.com (accessed 2026-04-16)" in out

    def test_markdown_web_only_skips_vault_sources_heading(self):
        text = "Claim [WEB:3f1c3b95dec2:reuters.com:2026-04-17]."
        out = _render("markdown", text)
        assert "## Web Sources" in out
        # Vault section must not appear when no vault markers present.
        assert "## Sources" not in out

    def test_markdown_vault_only_skips_web_sources_heading(self):
        text = "Claim [PROV:c1:f-1:5]."
        out = _render("markdown", text)
        assert "## Sources" in out
        assert "## Web Sources" not in out


# ---------------------------------------------------------------------
# web_search output → parser round-trip
# ---------------------------------------------------------------------


class TestWebSearchRoundTrip:
    def test_citation_marker_shape_parses(self):
        from cyrenza.tools.web_search import _build_citation_marker
        marker = _build_citation_marker(
            "https://www.reuters.com/article/fed-rates/",
            "www.reuters.com",
            "2026-04-17",
        )
        assert marker.startswith("[WEB:")
        # Round-trip: parser must accept what builder produces.
        pmap = parse_provenance(marker)
        assert pmap.web_count == 1
        rec = pmap.web_records[0]
        assert rec.domain == "reuters.com"  # www stripped by _etld_plus_one
        assert rec.accessed_date == "2026-04-17"

    def test_empty_url_produces_empty_marker(self):
        from cyrenza.tools.web_search import _build_citation_marker
        assert _build_citation_marker("", "reuters.com", "2026-04-17") == ""

    def test_domain_fallback_from_url_when_domain_missing(self):
        from cyrenza.tools.web_search import _build_citation_marker
        marker = _build_citation_marker(
            "https://example.org/path", "", "2026-04-17",
        )
        assert marker != ""
        pmap = parse_provenance(marker)
        assert pmap.web_count == 1
        assert "example.org" in pmap.web_records[0].domain
