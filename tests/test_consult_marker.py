"""Agent Network Effects — CONSULT marker + provenance tests.

Covers the PR-3 deliverable from the plan at
``~/.claude/plans/typed-sniffing-shore.md``:

1. ``CONSULT_RE`` parses well-formed and malformed markers correctly.
2. ``parse_provenance()`` populates ``consultation_records``.
3. ``provenance_coverage()`` counts consultation markers toward coverage.
4. ``replace_markers()`` renders ``[C1]``, ``[C2]`` in order; orphans
   produce the ``[?]`` sentinel.
5. ``_build_consultation_detail`` joins ``ctx.tool_results_this_turn``
   (keyed as ``agent_consultation``) correctly.
6. End-to-end: synthesized text with CONSULT marker → rendered artifact
   has ``## Consulted Specialists`` appendix + transitive PROV/WEB
   surfaces so receiver evidence stays visible.
7. Cross-tenant isolation (marker_id depends only on the triple, so
   the renderer safely renders whatever is in pmap — the tenant gate
   lives at context-assembly time, exercised in test_delegate_agent_v2).
8. Quality-gate coverage counts a numeric claim followed by a CONSULT
   marker the same as one followed by PROV / WEB / FACT.
9. Orphan sentinel path — unknown consultation_id renders ``[?]`` and
   ticks the orphan counter.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from cyrenza.tools.artifact_synthesis.provenance import (
    CONSULT_RE,
    ConsultationProvenanceRecord,
    ORPHAN_SENTINEL,
    SOURCE_TYPE_CONSULTATION,
    _stable_consult_marker_id,
    parse_provenance,
    provenance_coverage,
    replace_markers,
)


CID_A = "a1b2c3d4e5f6"
CID_B = "0f1e2d3c4b5a"


# ---------------------------------------------------------------
# 1. Regex
# ---------------------------------------------------------------


def test_consult_regex_matches_well_formed():
    text = f"Coverage insufficient [CONSULT:{CID_A}:cre-investment-memo:credit-risk]."
    m = CONSULT_RE.search(text)
    assert m is not None
    assert m.group("consultation_id") == CID_A
    assert m.group("from_agent") == "cre-investment-memo"
    assert m.group("to_agent") == "credit-risk"


def test_consult_regex_tolerates_interior_whitespace():
    """Models occasionally emit ``[CONSULT: id : from : to ]`` — tolerated."""
    text = f"[CONSULT: {CID_A} : analyst : valuation-analysis ]"
    m = CONSULT_RE.search(text)
    assert m is not None
    assert m.group("consultation_id") == CID_A
    assert m.group("from_agent") == "analyst"
    assert m.group("to_agent") == "valuation-analysis"


def test_consult_regex_rejects_wrong_length_consultation_id():
    """The id must be exactly 12 hex chars — shorter / longer / non-hex
    strings are rejected rather than half-parsed (plan requires strict
    match so the orphan sentinel path fires on malformed shapes)."""
    for bad in [
        f"[CONSULT:{CID_A[:11]}:from:to]",           # too short
        f"[CONSULT:{CID_A}abcd:from:to]",            # too long
        "[CONSULT:notHexValue!!:from:to]",           # non-hex
        "[CONSULT::from:to]",                        # empty id
        f"[CONSULT:{CID_A}:from]",                   # missing to_agent
        f"[CONSULT:{CID_A}:from:to:extra]",          # too many fields
    ]:
        assert CONSULT_RE.search(bad) is None, f"should not match: {bad!r}"


def test_consult_regex_allows_slug_charset_in_agents():
    """Agent slugs come from YAML filenames: lowercase alphanumerics +
    dashes + underscores."""
    text = f"[CONSULT:{CID_A}:sys_reviewer-legal:contract-review_v2]"
    m = CONSULT_RE.search(text)
    assert m is not None
    assert m.group("from_agent") == "sys_reviewer-legal"
    assert m.group("to_agent") == "contract-review_v2"


# ---------------------------------------------------------------
# 2. Parse into ProvenanceMap
# ---------------------------------------------------------------


def test_parse_provenance_populates_consultation_records():
    text = (
        f"DSCR ratio gated by sweep clause [CONSULT:{CID_A}:cre-memo:credit-risk]. "
        f"Valuation range bounded [CONSULT:{CID_B}:cre-memo:valuation-analysis]."
    )
    pmap = parse_provenance(text)
    assert pmap.consultation_count == 2
    assert pmap.count == 2  # no vault/web/fact markers present
    rec0, rec1 = pmap.consultation_records
    assert isinstance(rec0, ConsultationProvenanceRecord)
    assert rec0.consultation_id == CID_A
    assert rec0.from_agent == "cre-memo"
    assert rec0.to_agent == "credit-risk"
    assert rec0.ordinal == 0
    assert rec0.source_type == SOURCE_TYPE_CONSULTATION
    assert rec0.short_ref() == "C1"
    assert rec1.consultation_id == CID_B
    assert rec1.ordinal == 1
    assert rec1.short_ref() == "C2"


def test_parse_provenance_dedups_repeated_consult_marker():
    """Same triple appearing twice collapses onto a single record."""
    text = (
        f"First claim [CONSULT:{CID_A}:analyst:credit-risk], and again "
        f"later [CONSULT:{CID_A}:analyst:credit-risk]."
    )
    pmap = parse_provenance(text)
    assert pmap.consultation_count == 1
    assert pmap.consultation_records[0].ordinal == 0


def test_parse_provenance_by_marker_includes_consultation():
    text = f"[CONSULT:{CID_A}:a:b]"
    pmap = parse_provenance(text)
    expected = _stable_consult_marker_id(CID_A, "a", "b")
    assert expected in pmap.by_marker
    assert pmap.by_marker[expected].source_type == SOURCE_TYPE_CONSULTATION
    assert pmap.get(expected) is pmap.consultation_records[0]


def test_parse_provenance_consult_ordinals_independent_of_other_types():
    """Plan: independent ordinal sequence — ``[1]`` for vault, ``[W1]``
    for web, ``[F1]`` for fact, ``[C1]`` for consultation."""
    text = (
        "Vault claim [PROV:chunk-0:file-9:1] and web claim "
        "[WEB:abc123def456:reuters.com:2026-04-18] and "
        f"fact [FACT:aaaaaaaaaaaa:sec.gov:knowledge_graph] and "
        f"consult [CONSULT:{CID_A}:analyst:credit-risk] and "
        f"consult2 [CONSULT:{CID_B}:analyst:valuation-analysis]"
    )
    pmap = parse_provenance(text)
    assert pmap.vault_count == 1 and pmap.records[0].ordinal == 0
    assert pmap.web_count == 1 and pmap.web_records[0].ordinal == 0
    assert pmap.fact_count == 1 and pmap.fact_records[0].ordinal == 0
    assert pmap.consultation_count == 2
    assert pmap.consultation_records[0].ordinal == 0
    assert pmap.consultation_records[1].ordinal == 1


# ---------------------------------------------------------------
# 3 + 8. provenance_coverage counts CONSULT toward coverage
# ---------------------------------------------------------------


def test_provenance_coverage_counts_consultation_markers():
    """A numeric claim followed (within 80 chars) by ``[CONSULT:...]``
    is considered covered — same treatment as PROV / WEB / FACT."""
    text = (
        f"The DSCR is 1.25x [CONSULT:{CID_A}:analyst:credit-risk] at the "
        f"trigger. Revenue grew 24% [CONSULT:{CID_B}:analyst:valuation-analysis]."
    )
    assert provenance_coverage(text) == 1.0


def test_provenance_coverage_unmarked_claim_remains_uncovered():
    text = (
        f"First claim 24% [CONSULT:{CID_A}:analyst:credit-risk]. "
        f"Second claim 18% with no citation whatsoever even at the end."
    )
    cov = provenance_coverage(text)
    assert 0.0 < cov < 1.0


def test_provenance_coverage_consult_satisfies_mixed_claims():
    """Mixed CONSULT + PROV + WEB all count toward coverage."""
    text = (
        "Revenue grew 24% [PROV:a:f-9:7]. EBITDA 38.2% "
        "[WEB:abc123def456:reuters.com:2026-04-18]. "
        f"DSCR 1.25x [CONSULT:{CID_A}:analyst:credit-risk]."
    )
    assert provenance_coverage(text) == 1.0


# ---------------------------------------------------------------
# 4 + 9. replace_markers → [C1] + orphan sentinel
# ---------------------------------------------------------------


def test_replace_markers_renders_sequential_c_refs():
    text = (
        f"First [CONSULT:{CID_A}:analyst:credit-risk] then "
        f"second [CONSULT:{CID_B}:analyst:valuation-analysis]."
    )
    pmap = parse_provenance(text)
    out = replace_markers(text, pmap, render_format="unit_test")
    assert "[C1]" in out
    assert "[C2]" in out
    # Order preserved.
    assert out.index("[C1]") < out.index("[C2]")
    # No raw marker survives.
    assert "[CONSULT:" not in out


def test_replace_markers_orphan_consult_emits_sentinel():
    """Render text contains a CONSULT triple that was not in the parse
    source — must render as ``[?]`` sentinel and land in pmap.orphans."""
    parsed_text = f"Known claim [CONSULT:{CID_A}:analyst:credit-risk]."
    render_text = (
        f"Known claim [CONSULT:{CID_A}:analyst:credit-risk] and "
        f"unknown [CONSULT:{CID_B}:analyst:ghost-agent]."
    )
    pmap = parse_provenance(parsed_text)
    assert pmap.orphans == []

    out = replace_markers(render_text, pmap, render_format="unit_test")
    assert "[C1]" in out
    assert ORPHAN_SENTINEL in out
    # Raw orphan marker must not leak through.
    assert f"[CONSULT:{CID_B}" not in out
    # Orphan recorded for downstream surfacing.
    ghost_id = _stable_consult_marker_id(CID_B, "analyst", "ghost-agent")
    assert ghost_id in pmap.orphans


def test_replace_markers_custom_consultation_formatter():
    """Callers (HTML renderer, markdown) can supply their own formatter."""
    text = f"[CONSULT:{CID_A}:analyst:credit-risk]"
    pmap = parse_provenance(text)
    out = replace_markers(
        text, pmap,
        consultation_formatter=lambda rec: f"<consult#{rec.ordinal + 1}>",
        render_format="unit_test",
    )
    assert out == "<consult#1>"


# ---------------------------------------------------------------
# 5. _build_consultation_detail joins turn log under "agent_consultation"
# ---------------------------------------------------------------


def _make_ctx_with_consult(rows):
    return SimpleNamespace(tool_results_this_turn={"agent_consultation": rows})


def test_build_consultation_detail_joins_rich_payload():
    from cyrenza.tools._artifact_persistence import (
        _build_consultation_detail,
    )

    rows = [{
        "consultation_id": CID_A,
        "from_agent": "cre-investment-memo",
        "to_agent": "credit-risk",
        "sub_question": "Is DSCR sweep clause active under stress?",
        "answer_summary": "Yes — below 1.25x triggers cash sweep.",
        "confidence": 0.85,
        "caveats": ["lender-specific"],
        "receiver_sources": ["WEB:abc123"],
        "expected_answer_shape": "verdict",
        "duration_ms": 251,
        "tokens_used": 210,
        "status": "completed",
    }]
    ctx = _make_ctx_with_consult(rows)
    rec = ConsultationProvenanceRecord(
        marker_id="mid1",
        consultation_id=CID_A,
        from_agent="cre-investment-memo",
        to_agent="credit-risk",
        ordinal=0,
    )
    detail = _build_consultation_detail(ctx=ctx, consult_rec=rec)

    assert detail["consultation_id"] == CID_A
    assert detail["from_agent"] == "cre-investment-memo"
    assert detail["to_agent"] == "credit-risk"
    assert detail["sub_question"].startswith("Is DSCR")
    assert detail["answer_summary"].endswith("cash sweep.")
    assert detail["confidence"] == 0.85
    assert detail["caveats"] == ["lender-specific"]
    assert detail["receiver_sources"] == ["WEB:abc123"]
    assert detail["expected_answer_shape"] == "verdict"
    assert detail["duration_ms"] == 251
    assert detail["tokens_used"] == 210
    assert detail["status"] == "completed"


def test_build_consultation_detail_missing_turn_log_is_minimal():
    """No ``agent_consultation`` key on ctx → detail still contains the
    three marker-derived fields (consultation_id, from_agent, to_agent),
    renderer falls back to the compact attribution."""
    from cyrenza.tools._artifact_persistence import (
        _build_consultation_detail,
    )

    ctx = SimpleNamespace(tool_results_this_turn={})
    rec = ConsultationProvenanceRecord(
        marker_id="mid2",
        consultation_id=CID_A,
        from_agent="analyst",
        to_agent="valuation-analysis",
        ordinal=0,
    )
    detail = _build_consultation_detail(ctx=ctx, consult_rec=rec)
    assert detail == {
        "consultation_id": CID_A,
        "from_agent": "analyst",
        "to_agent": "valuation-analysis",
    }


def test_build_consultation_detail_ignores_non_matching_ids():
    """Turn log rows with different consultation_ids must not bleed
    into the joined detail."""
    from cyrenza.tools._artifact_persistence import (
        _build_consultation_detail,
    )

    rows = [
        {"consultation_id": CID_B, "sub_question": "other question"},
    ]
    ctx = _make_ctx_with_consult(rows)
    rec = ConsultationProvenanceRecord(
        marker_id="mid3",
        consultation_id=CID_A,
        from_agent="analyst",
        to_agent="credit-risk",
        ordinal=0,
    )
    detail = _build_consultation_detail(ctx=ctx, consult_rec=rec)
    assert "sub_question" not in detail
    assert detail["consultation_id"] == CID_A


# ---------------------------------------------------------------
# 6. End-to-end: renderer produces "## Consulted Specialists" + transitive sources
# ---------------------------------------------------------------


def test_markdown_renderer_consulted_specialists_appendix_and_transitive_sources():
    from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec

    content = (
        "Analysis depends on the DSCR calculation "
        f"[CONSULT:{CID_A}:cre-investment-memo:credit-risk]. The "
        "stress case references the Fed's stance "
        "[WEB:abc123def456:reuters.com:2026-04-18]. The comparable "
        "transaction is anchored at [PROV:chunk-7:file-22:3]."
    )
    consultation_metadata = {
        CID_A: {
            "sub_question": "Is the DSCR sweep active at 1.25x?",
            "confidence": 0.85,
            "duration_ms": 251,
            "caveats": ["lender-specific"],
            "receiver_sources": ["WEB:abc123def456"],
        },
    }
    spec = RenderSpec(
        title="CRE Investment Memo",
        content=content,
        consultation_metadata=consultation_metadata,
    )
    out = RENDERERS["markdown"].render(spec).decode("utf-8")

    # Appendix header present.
    assert "## Consulted Specialists" in out
    # Consultation footnote anchored.
    assert "[^c1]" in out
    # Transitive evidence stays visible — vault + web appendices
    # render alongside the consulted-specialists section.
    assert "## Sources" in out
    assert "## Web Sources" in out
    # Sub-question excerpt + duration + confidence badge made it
    # into the consulted-specialists body.
    assert "cre-investment-memo" in out  # requested-by label
    assert "credit-risk" in out           # attribution
    assert "DSCR sweep" in out            # sub_question excerpt
    assert "251ms" in out
    assert "confidence 0.85" in out
    assert "1 caveat" in out


def test_provenance_text_pass_consulted_specialists_section():
    """The DOCX/PDF shared text pass emits the same appendix structure."""
    from cyrenza.tools.artifact_renderers._provenance_text import (
        apply_provenance_text_pass,
    )

    content = (
        f"Analysis relies on sibling [CONSULT:{CID_A}:cre-memo:credit-risk]."
    )
    metadata = {
        CID_A: {
            "sub_question": "Is DSCR sweep active?",
            "confidence": 0.9,
            "duration_ms": 180,
            "caveats": [],
        },
    }
    out = apply_provenance_text_pass(
        content,
        render_format="docx",
        consultation_metadata=metadata,
    )
    assert "## Consulted Specialists" in out
    assert "[C1] credit-risk (requested by cre-memo)" in out
    assert 'Is DSCR sweep active?' in out
    assert "180ms" in out
    assert "confidence 0.90" in out


def test_html_renderer_emits_consultation_superscript_and_drawer():
    from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec

    content = (
        f"Depends on sibling's view [CONSULT:{CID_A}:cre-memo:credit-risk]."
    )
    metadata = {
        CID_A: {
            "sub_question": "Is DSCR sweep active?",
            "confidence": 0.9,
            "duration_ms": 180,
            "caveats": [],
        },
    }
    spec = RenderSpec(
        title="CRE Memo",
        content=content,
        consultation_metadata=metadata,
    )
    out = RENDERERS["html"].render(spec).decode("utf-8")

    # Inline consultation marker uses the dedicated superscript class.
    assert 'class="consult-ref"' in out
    # A drawer / aside surfaces the attribution for hover UI.
    assert 'consulted-specialists-drawer' in out


# ---------------------------------------------------------------
# 7. Cross-tenant isolation surface — the marker_id hash does not
#    depend on tenant_id; isolation lives at context-assembly time
#    (covered in test_delegate_agent_v2). Here we only assert the
#    renderer safely passes through whatever the caller gave it —
#    it is not a tenant-data leak source.
# ---------------------------------------------------------------


def test_consult_marker_id_deterministic_independent_of_tenant():
    """Same triple hashes identically in any process — that's
    intentional. Tenant scoping is enforced BEFORE the marker ever
    reaches the renderer (delegate_agent only writes a marker for
    consultations it created in this request's tenant scope)."""
    m1 = _stable_consult_marker_id(CID_A, "analyst", "credit-risk")
    m2 = _stable_consult_marker_id(CID_A, "analyst", "credit-risk")
    assert m1 == m2
    # Different pair → different marker_id.
    m3 = _stable_consult_marker_id(CID_A, "analyst", "valuation-analysis")
    assert m1 != m3


# ---------------------------------------------------------------
# 9. Orphan counter ticks with the correct marker_type label.
# ---------------------------------------------------------------


def test_orphan_consult_ticks_counter_with_consultation_label(monkeypatch):
    """Orphan CONSULT marker must call the metric helper with
    ``marker_type='consultation'`` so dashboards can slice orphan rates
    by source type."""
    ticks: list[dict] = []

    def _fake_tick(*, format, marker_type):
        ticks.append({"format": format, "marker_type": marker_type})

    # Patch the metrics surface imported lazily inside _tick_orphan.
    import cyrenza.observability.metrics as metrics_mod

    monkeypatch.setattr(
        metrics_mod, "record_artifact_prov_marker_orphan", _fake_tick,
    )

    render_text = f"Orphan [CONSULT:{CID_A}:analyst:ghost-agent]."
    # Empty pmap — every CONSULT marker is orphan.
    from cyrenza.tools.artifact_synthesis.provenance import ProvenanceMap
    empty = ProvenanceMap()
    # replace_markers short-circuits when pmap is fully empty; give it
    # one vault record so the per-type sub functions still fire.
    from cyrenza.tools.artifact_synthesis.provenance import ProvenanceRecord
    empty.records.append(ProvenanceRecord(
        marker_id="dummy", chunk_id="c", source_file_id="f", page=0,
    ))
    empty.by_marker = {"dummy": empty.records[0]}

    out = replace_markers(render_text, empty, render_format="docx")
    assert ORPHAN_SENTINEL in out
    assert any(
        t["marker_type"] == "consultation" and t["format"] == "docx"
        for t in ticks
    ), f"expected consultation orphan tick, got {ticks}"
