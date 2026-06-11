"""Coverage-measurement fixes (2026-06-10), found live during the Phase 2b
frontier proof: the gate reported 17-20% provenance coverage on a memo
carrying 63 well-formed citations because (1) slug-id WEB/FACT markers
failed the hex-only grammar — neither stripping nor crediting, their
digits leaking as "uncited claims"; (2) [ESTIMATE]/[ASSUMPTION] flags —
which the gate's own error message promises count — credited nothing and
leaked their digits; (3) ZAR amounts ("R185,000,000") mangled into
fragment claims. The more a document cited, the worse it scored.
"""

from __future__ import annotations

from cyrenza.tools.artifact_synthesis.provenance import (
    FACT_RE,
    FLAG_RE,
    WEB_RE,
    numeric_claims,
    provenance_coverage,
)


class TestSlugMarkerGrammar:
    def test_web_slug_and_hex_both_match(self):
        assert WEB_RE.search("[WEB:rode-q1-2026:rode.co.za:2026-03-15]")
        assert WEB_RE.search("[WEB:3f1c3b95dec2:reuters.com:2026-04-17]")

    def test_fact_slug_and_hex_both_match(self):
        assert FACT_RE.search("[FACT:sa-cpi-2026:statssa.gov.za:aggregate]")
        assert FACT_RE.search("[FACT:a1b2c3d4e5f6:google.com:knowledge_graph]")

    def test_slug_web_marker_digits_do_not_leak_as_claims(self):
        text = "the benchmark holds [WEB:rode-q1-2026:rode.co.za:2026-03-15]."
        assert numeric_claims(text) == []

    def test_slug_web_marker_credits_coverage(self):
        text = (
            "cap rate of 8.5% "
            "[WEB:rode-q1-2026:rode.co.za:2026-03-15] per Rode."
        )
        assert provenance_coverage(text) == 1.0


class TestUncertaintyFlags:
    def test_flag_shapes_recognised(self):
        for s in ("[ESTIMATE]", "[UNVERIFIED]",
                  "[ASSUMPTION: 5-year hold, R12m capex]", "[ASSUMPTION]"):
            assert FLAG_RE.search(s), s

    def test_assumption_digits_do_not_leak_as_claims(self):
        text = "capex plan [ASSUMPTION: 5-year hold, R12m capex] proceeds."
        assert numeric_claims(text) == []

    def test_flagged_claim_counts_as_covered(self):
        text = "the price implies a 50-100 bps discount [ESTIMATE]. Done."
        assert provenance_coverage(text) == 1.0

    def test_bare_claim_still_uncovered(self):
        text = "the discount is 50-100 bps versus replacement cost. Done."
        assert provenance_coverage(text) == 0.0


class TestFlagRendering:
    """2026-06-10 (founder question: 'why do [ESTIMATE]/[ASSUMPTION] end up
    in the exported doc?'): flags had gate semantics but no renderer
    treatment — they leaked into finished artifacts as raw bracket tokens.
    Native-footnote formats now render them as footnotes; the legacy text
    pass renders professional parentheticals."""

    CONTENT = (
        "## Returns\n\nNOI is R15.7m [PROV:c1:f1:1]. CPI averaged 5.2% "
        "[ASSUMPTION: SA CPI trailing 12m]. Replacement cost is "
        "R23,000/sqm [ESTIMATE]. Vacancy data [UNVERIFIED]."
    )

    def test_flags_render_as_docx_footnotes(self):
        import io
        import zipfile

        from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec
        blob = RENDERERS["docx"].render(RenderSpec(
            title="T", content=self.CONTENT, sections=None, branding=None,
            charts=[], table_data=None, agent_name="t",
            professional_format=True,
        ))
        z = zipfile.ZipFile(io.BytesIO(blob))
        doc = z.read("word/document.xml").decode("utf-8", "replace")
        foot = z.read("word/footnotes.xml").decode("utf-8", "replace")
        assert doc.count("footnoteReference") == 4  # 1 PROV + 3 flags
        for raw in ("[ESTIMATE]", "[ASSUMPTION", "[UNVERIFIED]"):
            assert raw not in doc, f"{raw} leaked into the document body"
        assert "Assumption — SA CPI trailing 12m." in foot
        assert "Estimate — derived analysis" in foot
        assert "Unverified claim" in foot

    def test_flags_inline_on_legacy_text_pass(self):
        from cyrenza.tools.artifact_renderers._provenance_text import (
            apply_provenance_text_pass,
        )
        out = apply_provenance_text_pass(
            self.CONTENT, render_format="markdown",
        )
        assert "(assumption: SA CPI trailing 12m)" in out
        assert "(estimate)" in out
        assert "(unverified)" in out
        for raw in ("[ESTIMATE]", "[ASSUMPTION", "[UNVERIFIED]"):
            assert raw not in out


class TestCurrencyPrefixedClaims:
    def test_zar_thousands_amount_extracts_whole(self):
        claims = numeric_claims("a purchase price of R185,000,000 was agreed.")
        assert claims == ["R185,000,000"]

    def test_zar_suffixed_amount_extracts_whole(self):
        assert numeric_claims("a R12m capital programme.") == ["R12m"]

    def test_zar_claim_coverable_by_marker(self):
        text = "price of R185,000,000 [PROV:om-001:broker-om:0] agreed."
        assert provenance_coverage(text) == 1.0


class TestXlsxNarrativeFallback:
    """2026-06-10 (four-format audit): content-without-table_data used to
    dump the whole narrative into column A of a sheet named "Sheet" — a
    memo wearing a spreadsheet costume. Markdown narrative now becomes a
    Document workbook (one named sheet per "## section"); truly hollow
    workbooks are rejected by the integrity gate."""

    def test_markdown_content_becomes_named_section_sheets(self):
        import io

        from openpyxl import load_workbook

        from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec
        content = (
            "## Executive Summary\n\nNOI is R15.7m and rising.\n\n"
            "## Risks and Mitigants\n\nAnchor concentration at 28%."
        )
        blob = RENDERERS["xlsx"].render(RenderSpec(
            title="Memo", content=content, sections=None, branding=None,
            charts=[], table_data=None, agent_name="t",
            professional_format=True,
        ))
        wb = load_workbook(io.BytesIO(blob))
        assert "Sheet" not in wb.sheetnames
        assert "Executive Summary" in wb.sheetnames
        assert "Risks and Mitigants" in wb.sheetnames
        ws = wb["Executive Summary"]
        texts = [c.value for row in ws.iter_rows() for c in row if c.value]
        assert any("NOI is R15.7m" in str(t) for t in texts)

    def test_integrity_gate_rejects_hollow_workbook(self):
        import io

        from openpyxl import Workbook

        from cyrenza.tools.artifact_integrity import verify_artifact_produced
        wb = Workbook()  # single default "Sheet", zero cells
        buf = io.BytesIO()
        wb.save(buf)
        check = verify_artifact_produced(
            file_bytes=buf.getvalue(), synthesis_used=False, format="xlsx",
        )
        assert not check.ok
        assert check.reason == "hollow_workbook"

    def test_integrity_gate_accepts_real_workbook(self):
        import io

        from openpyxl import Workbook

        from cyrenza.tools.artifact_integrity import verify_artifact_produced
        wb = Workbook()
        ws = wb.active
        ws.title = "Rent Roll"
        rows = [
            ("Suite", "Tenant", "GLA", "Rent"),
            ("G01", "Anchor", 3200, 592000),
            ("1A", "Meridian", 2100, 346500),
        ]
        for r in rows:
            ws.append(list(r))
        buf = io.BytesIO()
        wb.save(buf)
        check = verify_artifact_produced(
            file_bytes=buf.getvalue(), synthesis_used=False, format="xlsx",
        )
        assert check.ok


class TestFlagRenderingXlsxPptx:
    """2026-06-11 (founder: 'why do we show flags in the final deliverable?'):
    flags are the honesty layer — computed/assumed numbers must be visibly
    distinct from sourced ones — but the raw bracket token must never ship.
    DOCX/PDF/text got the treatment on 2026-06-10; workbook CELLS and slide
    bodies leaked until now."""

    def test_xlsx_cells_render_flags_professionally(self):
        from cyrenza.tools.artifact_renderers._xlsx_chrome import (
            extract_citation_markers,
        )
        stripped, markers = extract_citation_markers(
            "R23,000/sqm [ESTIMATE] vs WALT 4.2y [ASSUMPTION: income-weighted] [PROV:c1:f1:1]"
        )
        assert "[ESTIMATE]" not in stripped and "[ASSUMPTION" not in stripped
        assert "(est.)" in stripped and "(assumption)" in stripped
        assert "[ESTIMATE]" in markers  # full token preserved for the comment
        assert any(m.startswith("[ASSUMPTION") for m in markers)
        assert any(m.startswith("[PROV") for m in markers)

    def test_pptx_slide_bodies_render_flags_professionally(self):
        import io

        from pptx import Presentation

        from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec
        content = (
            "## Returns\n\nNOI R15.7m [PROV:c1:f1:1]. Replacement cost "
            "R23,000/sqm [ESTIMATE]. CPI 5.2% [ASSUMPTION: SA trailing]."
        )
        blob = RENDERERS["pptx"].render(RenderSpec(
            title="T", content=content, sections=None, branding=None,
            charts=[], table_data=None, agent_name="t",
            professional_format=True,
        ))
        p = Presentation(io.BytesIO(blob))
        all_text = "\n".join(
            sh.text_frame.text for sl in p.slides for sh in sl.shapes
            if sh.has_text_frame
        )
        assert "[ESTIMATE]" not in all_text and "[ASSUMPTION" not in all_text
        assert "(est.)" in all_text


class TestPptxDeckAssembly:
    """2026-06-11 — corrected-instrument regression. The four-format audit
    (2026-06-10) reported PPTX as hollow (empty titles, no Sources slide);
    that finding was a measurement error — the probe checked the layout
    title PLACEHOLDER while the builder renders titles as branded
    text-boxes on the title bar. The deck was never broken. This test uses
    the right instrument so the claim stays locked."""

    def test_sections_input_produces_fully_assembled_deck(self):
        import io

        from pptx import Presentation

        from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec
        secs = [
            {"title": "Executive Summary", "content":
                "NOI R15.7m [PROV:c1:f1:1] and rising."},
            {"title": "Risks and Mitigants", "content":
                "Anchor concentration 28% [PROV:c2:f1:2]."},
        ]
        content = "\n\n".join(
            f"## {s['title']}\n\n{s['content']}" for s in secs)
        blob = RENDERERS["pptx"].render(RenderSpec(
            title="Deck Probe", content=content, sections=secs,
            branding=None, charts=[], table_data=None, agent_name="t",
            professional_format=False,
        ))
        p = Presentation(io.BytesIO(blob))
        slide_texts = [
            " ".join(sh.text_frame.text for sh in sl.shapes
                     if sh.has_text_frame)
            for sl in p.slides
        ]
        all_text = " ".join(slide_texts)
        # Every slide carries visible text (no hollow slides)...
        assert all(t.strip() for t in slide_texts)
        # ...section headings render...
        assert any("Executive Summary" in t for t in slide_texts)
        assert any("Risks and Mitigants" in t for t in slide_texts)
        # ...the Sources appendix slide exists, and no raw markers leak.
        assert "Sources" in all_text
        assert "[PROV:" not in all_text


class TestTableAwareWordFloors:
    """2026-06-11 (real-memo density finding, 19 vs 9 numeric tokens per
    100 words): prose-counted word floors push the model toward paragraphs
    where a professional sets a table. A section carrying a real markdown
    table clears its floor at half the declared min_words."""

    def _result_with_section(self, body: str):
        from types import SimpleNamespace

        from cyrenza.tools.artifact_synthesis.quality_gate import (
            _per_section_floor_failures,
        )
        from cyrenza.tools.artifact_synthesis.spec import SynthesizedSection

        class _SecSpec:
            heading = "Sensitivity Analysis"
            required = True
            min_words = 80

        spec = SimpleNamespace(resolved_template=(_SecSpec(),))
        result = SimpleNamespace(sections=[
            SynthesizedSection(heading="Sensitivity Analysis", body=body),
        ])
        return _per_section_floor_failures(result, spec)

    TABLE_BODY = (
        "The scenario grid below stresses rate, income, and exit "
        "assumptions; the tipping point sits at the combined case.\n\n"
        "| Scenario | DSCR | LTV |\n|---|---|---|\n"
        "| Base | 1.30x | 60% |\n| Rate +200bps | 1.08x | 60% |\n"
        "| NOI -10% | 1.13x | 60% |\n"
    )

    def test_table_section_clears_floor_at_half(self):
        failures = self._result_with_section(self.TABLE_BODY)
        assert failures == []  # ~30 words but the table carries it

    def test_prose_section_keeps_full_floor(self):
        failures = self._result_with_section(
            "A short prose paragraph without any table at all."
        )
        assert len(failures) == 1
        heading, wc, required = failures[0]
        assert required == 80  # full floor for prose
