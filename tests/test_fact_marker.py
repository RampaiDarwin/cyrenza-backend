"""Tests for T11.P5 — [FACT:...] marker type + Key Facts appendix.

Covers:
  * FACT grammar: valid / rejected shapes, case-insensitivity on
    fact_id, kind validation.
  * Round-trip: compute_fact_id → build marker → parse → record.
  * MARKER_REGISTRY has three entries after init.
  * Mixed PROV + WEB + FACT document: all three parse into their
    own buckets, all three render into their own appendices,
    ordinal sequences stay independent.
  * Orphan handling works for FACT same as PROV/WEB.
  * Renderer output shapes — DOCX/PDF text pass, Markdown footnotes,
    HTML aside drawer + per-kind data-attrs.
  * web_search knowledgeGraph / answerBox rows carry fact_marker
    alongside citation_marker.
"""

from __future__ import annotations

import pytest

from cyrenza.tools.artifact_synthesis.provenance import (
    FACT_RE,
    MARKER_REGISTRY,
    ORPHAN_SENTINEL,
    SOURCE_TYPE_FACT,
    FactProvenanceRecord,
    compute_fact_id,
    parse_provenance,
    replace_markers,
)


class TestFactGrammar:
    def test_valid_marker_parses(self):
        text = "Per KG [FACT:a1b2c3d4e5f6:google.com:knowledge_graph]."
        m = FACT_RE.search(text)
        assert m is not None
        assert m.group("fact_id") == "a1b2c3d4e5f6"
        assert m.group("source_id") == "google.com"
        assert m.group("kind") == "knowledge_graph"

    def test_answer_box_kind(self):
        text = "[FACT:ffff00001111:sec.gov:answer_box]"
        assert FACT_RE.search(text) is not None

    def test_aggregate_kind(self):
        text = "[FACT:0123456789ab:reuters.com:aggregate]"
        assert FACT_RE.search(text) is not None

    def test_invalid_kind_rejected(self):
        # The grammar enumerates exactly three kinds — anything else
        # must not parse, so the orphan sentinel catches agent
        # fabrication.
        bad = "[FACT:ffff00001111:sec.gov:hallucinated_kind]"
        assert FACT_RE.search(bad) is None

    def test_short_fact_id_rejected(self):
        bad = "[FACT:abc:reuters.com:knowledge_graph]"
        assert FACT_RE.search(bad) is None

    def test_fact_id_case_insensitive(self):
        # Grammar accepts lowercase + uppercase hex equally.
        text = "[FACT:ABCDEFABCDEF:reuters.com:knowledge_graph]"
        assert FACT_RE.search(text) is not None


class TestComputeFactId:
    def test_deterministic(self):
        a = compute_fact_id("The Fed held rates steady at 5.25%.")
        b = compute_fact_id("The Fed held rates steady at 5.25%.")
        assert a == b

    def test_whitespace_normalised(self):
        a = compute_fact_id("The   Fed held  rates steady at 5.25%.")
        b = compute_fact_id("the fed held rates steady at 5.25%.")
        assert a == b

    def test_length_12_hex(self):
        h = compute_fact_id("some fact")
        assert len(h) == 12
        assert all(c in "0123456789abcdef" for c in h)

    def test_empty_returns_empty(self):
        assert compute_fact_id("") == ""
        assert compute_fact_id(None) == ""  # type: ignore[arg-type]


class TestRegistryHasThree:
    def test_three_types_registered(self):
        types = {mt.source_type for mt in MARKER_REGISTRY}
        assert {"vault", "web", "fact"} <= types


class TestParseMixed:
    SAMPLE = (
        "Revenue was $5M [PROV:c1:f-1:5] and margin held at 20% "
        "[PROV:c2:f-1:6]. Per Reuters "
        "[WEB:3f1c3b95dec2:reuters.com:2026-04-18], the Fed held "
        "rates. KG says Alphabet market cap "
        "[FACT:abc123def456:google.com:knowledge_graph] is $2.1T."
    )

    def test_counts_per_bucket(self):
        pmap = parse_provenance(self.SAMPLE)
        assert pmap.vault_count == 2
        assert pmap.web_count == 1
        assert pmap.fact_count == 1
        assert pmap.count == 4

    def test_independent_ordinals(self):
        pmap = parse_provenance(self.SAMPLE)
        assert [r.short_ref() for r in pmap.records] == ["1", "2"]
        assert [r.short_ref() for r in pmap.web_records] == ["W1"]
        assert [r.short_ref() for r in pmap.fact_records] == ["F1"]

    def test_by_marker_indexes_all(self):
        pmap = parse_provenance(self.SAMPLE)
        all_ids = set(pmap.by_marker.keys())
        for r in pmap.records:
            assert r.marker_id in all_ids
        for r in pmap.web_records:
            assert r.marker_id in all_ids
        for r in pmap.fact_records:
            assert r.marker_id in all_ids

    def test_fact_record_source_type(self):
        pmap = parse_provenance(self.SAMPLE)
        assert pmap.fact_records[0].source_type == SOURCE_TYPE_FACT


class TestReplaceMarkers:
    def test_three_types_all_replaced(self):
        sample = (
            "A [PROV:c1:f-1:5] B [WEB:abc123def456:reuters.com:2026-04-18] "
            "C [FACT:ffff00001111:sec.gov:knowledge_graph] D."
        )
        pmap = parse_provenance(sample)
        out = replace_markers(sample, pmap, render_format="test")
        assert "[PROV:" not in out
        assert "[WEB:" not in out
        assert "[FACT:" not in out
        assert "[1]" in out
        assert "[W1]" in out
        assert "[F1]" in out

    def test_orphan_fact_uses_sentinel(self):
        """A fact marker with no matching record renders as the
        sentinel, same policy as vault / web orphans."""
        parsed_text = "[FACT:abc123def456:ok.com:knowledge_graph]"
        rendered_text = (
            parsed_text
            + " [FACT:deadbeefdead:ghost.com:answer_box]"
        )
        pmap = parse_provenance(parsed_text)
        out = replace_markers(rendered_text, pmap, render_format="test")
        assert "[F1]" in out
        assert ORPHAN_SENTINEL in out


class TestRenderedAppendices:
    """Every renderer must emit a "Key Facts" section when fact
    records are present, distinct from vault "Sources" and
    "Web Sources"."""

    SAMPLE = (
        "Alphabet market cap "
        "[FACT:abc123def456:google.com:knowledge_graph] is $2.1T. "
        "Per Reuters [WEB:3f1c3b95dec2:reuters.com:2026-04-18], the "
        "Fed held rates. Internal [PROV:c1:f-1:5] confirms."
    )

    def test_docx_pdf_text_pass_emits_key_facts(self):
        from cyrenza.tools.artifact_renderers._provenance_text import (
            apply_provenance_text_pass,
        )
        out = apply_provenance_text_pass(self.SAMPLE, render_format="docx")
        assert "## Sources" in out
        assert "## Web Sources" in out
        assert "## Key Facts" in out
        assert "knowledge graph" in out  # kind rendered with underscore removed

    def test_markdown_emits_fact_footnotes(self):
        from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec
        out = RENDERERS["markdown"].render(
            RenderSpec(title="Test", content=self.SAMPLE),
        ).decode("utf-8")
        assert "[^f1]" in out
        assert "## Key Facts" in out

    def test_html_emits_fact_drawer(self):
        from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec
        out = RENDERERS["html"].render(
            RenderSpec(title="Test", content=self.SAMPLE),
        ).decode("utf-8")
        assert 'id="key-facts-drawer"' in out
        assert 'data-fact-kind="knowledge_graph"' in out
        assert '<sup class="fact-ref"' in out

    def test_appendix_only_when_facts_present(self):
        """Artifacts without any fact records must NOT grow a Key
        Facts section."""
        from cyrenza.tools.artifact_renderers._provenance_text import (
            apply_provenance_text_pass,
        )
        text = "Just [PROV:c1:f-1:5] and [WEB:abcdef012345:reuters.com:2026-04-18]."
        out = apply_provenance_text_pass(text, render_format="docx")
        assert "## Key Facts" not in out


class TestWebSearchFactEmission:
    """Serper knowledgeGraph + answerBox rows must carry a
    fact_marker alongside the existing citation_marker so agents
    can pick the right grammar per claim type."""

    def test_build_fact_marker_round_trip(self):
        from cyrenza.tools.web_search import _build_fact_marker
        marker = _build_fact_marker(
            "Alphabet market cap is $2.1T",
            "google.com",
            "knowledge_graph",
        )
        assert marker.startswith("[FACT:")
        assert ":google.com:knowledge_graph]" in marker
        # Round-trip parses back cleanly.
        pmap = parse_provenance(marker)
        assert pmap.fact_count == 1

    def test_build_fact_marker_rejects_bad_kind(self):
        from cyrenza.tools.web_search import _build_fact_marker
        assert _build_fact_marker("x", "y.com", "hallucinated") == ""

    def test_build_fact_marker_empty_inputs(self):
        from cyrenza.tools.web_search import _build_fact_marker
        assert _build_fact_marker("", "y.com", "knowledge_graph") == ""
        assert _build_fact_marker("x", "", "knowledge_graph") == ""
