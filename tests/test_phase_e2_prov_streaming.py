"""Phase E2 — inline PROV markers in streaming chat.

Covers:

* ``ProvStreamBuffer`` — clean text + citation extraction across
  arbitrary chunk boundaries; dedup; incomplete-marker flushing.
* ``context.format_context_structured`` — ``[SRC:...]`` tags appear on
  citable fragments only.
* ``prompt.build_system_prompt`` — the inline-citations rule is
  injected into every agent's system prompt.
* ``events.message_delta`` — carries the aggregated citation list
  when provided.
"""

from __future__ import annotations

import json

from cyrenza.pipeline.context import (
    ContextFragment,
    FragmentType,
    Provenance,
    _src_tag,
    format_context_structured,
)
from cyrenza.pipeline.events import StopReason, message_delta
from cyrenza.pipeline.prompt import build_system_prompt
from cyrenza.pipeline.prov_streaming import (
    InlineCitation,
    ProvStreamBuffer,
    StreamCitationBuffer,
)
from cyrenza.tools.artifact_synthesis.provenance import (
    _stable_fact_marker_id,
    _stable_marker_id,
    _stable_web_marker_id,
)

# ---------------------------------------------------------------
# ProvStreamBuffer
# ---------------------------------------------------------------


def test_buffer_passes_through_plain_text_unchanged():
    buf = ProvStreamBuffer()
    clean, cites = buf.feed("Revenue grew 24% YoY. Margin held flat.")
    assert clean == "Revenue grew 24% YoY. Margin held flat."
    assert cites == []
    flushed, _ = buf.flush()
    assert flushed == ""


def test_buffer_replaces_complete_marker_with_ordinal_superscript():
    buf = ProvStreamBuffer()
    clean, cites = buf.feed("Revenue grew 24% [PROV:abc:f-9:7].")
    assert clean == "Revenue grew 24% [^1]."
    assert len(cites) == 1
    assert cites[0].ordinal == 1
    assert cites[0].chunk_id == "abc"
    assert cites[0].source_file_id == "f-9"
    assert cites[0].page == 7
    # Stable marker id matches the synthesis-side hasher.
    assert cites[0].marker_id == _stable_marker_id("abc", "f-9", 7)


def test_buffer_handles_marker_split_across_chunks():
    """The provider may flush a chunk mid-marker. The buffer must
    hold the tail until the closing bracket arrives."""
    buf = ProvStreamBuffer()
    clean1, cites1 = buf.feed("Revenue grew 24% [PROV:abc:")
    # Entire pending marker held back — only the pre-marker text flows.
    # The whitespace before the held-back fragment is pulled into the
    # pending buffer too (so a stripped decoration marker takes its
    # adjacent space with it); it reappears ahead of the resolved
    # citation on the next chunk.
    assert clean1 == "Revenue grew 24%"
    assert cites1 == []
    clean2, cites2 = buf.feed("f-9:7]. Next sentence.")
    assert clean2 == " [^1]. Next sentence."
    assert len(cites2) == 1
    assert cites2[0].chunk_id == "abc"


def test_buffer_dedupes_repeated_markers_to_same_ordinal():
    buf = ProvStreamBuffer()
    clean, cites = buf.feed(
        "Fact A [PROV:abc:f-9:1]. Fact B [PROV:abc:f-9:1]."
    )
    assert clean == "Fact A [^1]. Fact B [^1]."
    assert len(cites) == 1  # only the first occurrence emits a new citation


def test_buffer_assigns_distinct_ordinals_to_distinct_markers():
    buf = ProvStreamBuffer()
    clean, cites = buf.feed(
        "Fact A [PROV:abc:f-9:1]. Fact B [PROV:def:f-9:2]."
    )
    assert clean == "Fact A [^1]. Fact B [^2]."
    assert [c.ordinal for c in cites] == [1, 2]
    assert {c.chunk_id for c in cites} == {"abc", "def"}


def test_buffer_strips_decoration_marker_server_side():
    """A complete [ESTIMATE] decoration marker is stripped server-side
    (2026-05 cleanup) so it never reaches the FE — it does not emit a
    citation and leaves no bracket behind in the visible text."""
    buf = ProvStreamBuffer()
    clean, cites = buf.feed("Revenue grew 24% [ESTIMATE]")
    assert clean == "Revenue grew 24% "
    assert cites == []


def test_buffer_flush_returns_incomplete_marker_as_raw_text():
    """If the stream dies mid-marker, we must surface the raw tail
    rather than silently dropping user-visible tokens."""
    buf = ProvStreamBuffer()
    clean, _ = buf.feed("Truncated claim [PROV:abc:")
    # Whitespace ahead of the held fragment is held with it, so it
    # surfaces alongside the raw tail on flush rather than in `clean`.
    assert clean == "Truncated claim"
    flushed, _ = buf.flush()
    assert flushed == " [PROV:abc:"


def test_buffer_feeds_across_many_small_chunks():
    """Simulate a byte-at-a-time provider — every boundary should be safe."""
    buf = ProvStreamBuffer()
    text = "Margin was 32.1% [PROV:xyz:f-2:3] in Q3."
    clean_total = ""
    cites_total: list[InlineCitation] = []
    for ch in text:
        clean, new = buf.feed(ch)
        clean_total += clean
        cites_total.extend(new)
    flushed, late = buf.flush()
    clean_total += flushed
    cites_total.extend(late)
    assert clean_total == "Margin was 32.1% [^1] in Q3."
    assert len(cites_total) == 1
    assert cites_total[0].chunk_id == "xyz"


def test_buffer_citations_as_dicts_preserves_order():
    buf = ProvStreamBuffer()
    buf.feed("[PROV:a:f:1] [PROV:b:f:2] [PROV:a:f:1] [PROV:c:f:3]")
    dicts = buf.citations_as_dicts()
    assert [d["ordinal"] for d in dicts] == [1, 2, 3]
    assert [d["chunk_id"] for d in dicts] == ["a", "b", "c"]


def test_buffer_empty_feed_is_noop():
    buf = ProvStreamBuffer()
    clean, cites = buf.feed("")
    assert clean == ""
    assert cites == []


def test_prov_stream_buffer_is_stream_citation_buffer_alias():
    """Back-compat: the original Phase E2 class name resolves to the
    multi-kind buffer. Existing call sites keep working after the
    rename."""
    assert ProvStreamBuffer is StreamCitationBuffer


# ---------------------------------------------------------------
# StreamCitationBuffer — WEB + FACT + mixed-kind coverage
# ---------------------------------------------------------------


def test_buffer_handles_web_marker_as_prefixed_superscript():
    """WEB markers render as [^WN] so they don't collide with PROV
    [^N] in the visible text — matches the artifact convention."""
    buf = StreamCitationBuffer()
    clean, cites = buf.feed(
        "Fed held rates [WEB:a1b2c3d4e5f6:reuters.com:2026-04-18]."
    )
    assert clean == "Fed held rates [^W1]."
    assert len(cites) == 1
    assert cites[0].kind == "web"
    assert cites[0].ordinal == 1
    assert cites[0].url_hash == "a1b2c3d4e5f6"
    assert cites[0].domain == "reuters.com"
    assert cites[0].accessed_date == "2026-04-18"
    assert cites[0].marker_id == _stable_web_marker_id(
        "a1b2c3d4e5f6", "reuters.com", "2026-04-18",
    )


def test_buffer_handles_fact_marker_as_prefixed_superscript():
    """FACT markers render as [^FN] — third ordinal stream, distinct
    from PROV and WEB."""
    buf = StreamCitationBuffer()
    clean, cites = buf.feed(
        "Population 8.2M [FACT:deadbeef1234:example.com:knowledge_graph]."
    )
    assert clean == "Population 8.2M [^F1]."
    assert len(cites) == 1
    assert cites[0].kind == "fact"
    assert cites[0].ordinal == 1
    assert cites[0].fact_id == "deadbeef1234"
    assert cites[0].source_id == "example.com"
    assert cites[0].kind_subtype == "knowledge_graph"
    assert cites[0].marker_id == _stable_fact_marker_id(
        "deadbeef1234", "example.com", "knowledge_graph",
    )


def test_buffer_mixes_three_kinds_with_independent_ordinal_sequences():
    """PROV / WEB / FACT each maintain their own 1-indexed ordinal —
    the artifact pipeline does the same so chat and artifacts render
    identically."""
    buf = StreamCitationBuffer()
    clean, cites = buf.feed(
        "See [PROV:abc:f-9:1], then [WEB:aabbccddeeff:reuters.com:2026-01-01] "
        "and [PROV:def:f-9:2], plus [FACT:cafebabe1234:example.com:answer_box]."
    )
    assert clean == "See [^1], then [^W1] and [^2], plus [^F1]."
    kinds = [c.kind for c in cites]
    ordinals = [c.ordinal for c in cites]
    assert kinds == ["prov", "web", "prov", "fact"]
    assert ordinals == [1, 1, 2, 1]


def test_buffer_citations_as_dicts_includes_kind_and_source_type():
    """The wire / persisted shape must carry a discriminator so the
    FE can pick the right card renderer. Each kind only emits its
    own fields — no mystery zero-values."""
    buf = StreamCitationBuffer()
    buf.feed("[PROV:abc:f-9:1]")
    buf.feed(" [WEB:aabbccddeeff:reuters.com:2026-01-01]")
    buf.feed(" [FACT:cafebabe1234:example.com:answer_box]")
    dicts = buf.citations_as_dicts()
    assert [d["kind"] for d in dicts] == ["prov", "web", "fact"]
    assert [d["source_type"] for d in dicts] == ["vault", "web", "fact"]
    # PROV-only fields
    assert dicts[0]["chunk_id"] == "abc"
    assert "url_hash" not in dicts[0]
    # WEB-only fields
    assert dicts[1]["url_hash"] == "aabbccddeeff"
    assert dicts[1]["trust_tier"] == 1  # reuters.com is tier-1 by default
    assert "chunk_id" not in dicts[1]
    # FACT-only fields
    assert dicts[2]["fact_id"] == "cafebabe1234"
    assert dicts[2]["kind_subtype"] == "answer_box"
    assert "chunk_id" not in dicts[2]
    assert "url_hash" not in dicts[2]


def test_buffer_holds_incomplete_web_marker_across_chunk_boundary():
    """Same chunk-boundary guarantee as PROV — WEB markers must not
    leak half-rendered into the client."""
    buf = StreamCitationBuffer()
    clean1, cites1 = buf.feed("Fed held rates [WEB:aabbccdd")
    assert clean1 == "Fed held rates"
    assert cites1 == []
    clean2, cites2 = buf.feed("eeff:reuters.com:2026-01-01].")
    assert clean2 == " [^W1]."
    assert len(cites2) == 1
    assert cites2[0].domain == "reuters.com"


def test_buffer_holds_incomplete_fact_marker_across_chunk_boundary():
    """FACT markers get the same mid-stream hold."""
    buf = StreamCitationBuffer()
    clean1, cites1 = buf.feed("Population 8.2M [FACT:deadbeef")
    assert clean1 == "Population 8.2M"
    clean2, cites2 = buf.feed("1234:example.com:aggregate].")
    assert clean2 == " [^F1]."
    assert cites2[0].kind_subtype == "aggregate"


def test_buffer_holds_bare_open_bracket_that_might_be_any_kind():
    """A trailing '[' alone could grow into any of the three
    grammars. The buffer holds it until the next chunk clarifies."""
    buf = StreamCitationBuffer()
    clean1, _ = buf.feed("Fact is [")
    # The bare '[' is held — could become [PROV, [WEB, or [FACT. The
    # space ahead of it is held with it and returns on the next chunk.
    assert clean1 == "Fact is"
    clean2, cites = buf.feed("WEB:aabbccddeeff:foo.com:2026-01-01] ok.")
    assert clean2 == " [^W1] ok."
    assert cites[0].kind == "web"


def test_buffer_does_not_hold_unrelated_bracket_prefixes():
    """[note, [citation-needed] — neither matches an incomplete citation
    marker prefix nor a stripped decoration marker, so they flow through
    without latency and unchanged."""
    for raw in ("See [note",
                "Finally [citation-needed]"):
        fresh = StreamCitationBuffer()
        clean, cites = fresh.feed(raw)
        assert clean == raw
        assert cites == []


def test_buffer_holds_incomplete_decoration_marker_prefix():
    """[ESTIMATE (incomplete) IS a decoration-marker prefix the 2026-05
    cleanup strips server-side, so it is held back (with its leading
    space) rather than flowing through — it could still close into a
    full [ESTIMATE] that must never reach the FE."""
    fresh = StreamCitationBuffer()
    clean, cites = fresh.feed("Price [ESTIMATE")
    assert clean == "Price"
    assert cites == []


def test_buffer_dedupes_across_kinds_by_tuple_key():
    """Different kinds might in principle produce the same 12-char
    marker_id prefix. The buffer's dedup key is (kind, marker_id) so
    the collision doesn't merge a PROV into a WEB slot."""
    buf = StreamCitationBuffer()
    # Craft a case where both are separately first-seen.
    buf.feed("[PROV:abc:f-9:1] [WEB:aabbccddeeff:foo.com:2026-01-01]")
    cits = buf.citations
    assert len(cits) == 2
    assert {c.kind for c in cits} == {"prov", "web"}


def test_buffer_flush_incomplete_web_marker_surfaces_as_raw_text():
    """Mirror of the PROV flush test — a truncated WEB marker gets
    surfaced rather than silently dropped."""
    buf = StreamCitationBuffer()
    clean, _ = buf.feed("Source [WEB:aabbccdd")
    assert clean == "Source"
    flushed, _ = buf.flush()
    assert flushed == " [WEB:aabbccdd"


def test_buffer_citation_tokens_for_orphan_check_groups_by_kind():
    """The orphan-check helper must expose the raw identifiers so
    stream.py can cross-check them against tool-result captures."""
    buf = StreamCitationBuffer()
    buf.feed("[PROV:abc:f-9:1] [WEB:aabbccddeeff:foo.com:2026-01-01] "
             "[FACT:deadbeef1234:foo.com:knowledge_graph]")
    toks = buf.citation_tokens_for_orphan_check()
    assert toks["prov"] == {"abc"}
    assert toks["web"] == {"aabbccddeeff"}
    assert toks["fact"] == {"deadbeef1234"}


# ---------------------------------------------------------------
# Context fragment tagging
# ---------------------------------------------------------------


def _frag(source_type: str, *, chunk_id="cid", document_id="did",
          content="the content", ftype=FragmentType.SOURCE) -> ContextFragment:
    return ContextFragment(
        content=content,
        fragment_type=ftype,
        provenance=Provenance(
            source_type=source_type,
            source_id=chunk_id,
            document_id=document_id,
            chunk_id=chunk_id,
        ),
    )


def test_src_tag_emitted_for_rag_fragment():
    f = _frag("rag", chunk_id="abc-123", document_id="file-7")
    assert _src_tag(f.provenance) == "[SRC:abc-123:file-7:0]"


def test_src_tag_emitted_for_vault_rag_fragment():
    f = _frag("vault_rag", chunk_id="v1", document_id="file-2")
    assert _src_tag(f.provenance) == "[SRC:v1:file-2:0]"


def test_src_tag_skipped_for_non_citable_source_types():
    for st in ("identity", "workspace", "memory", "conversation",
               "vault", "vault_summary", "artifact", "inline"):
        f = _frag(st)
        assert _src_tag(f.provenance) == "", f"expected no tag for {st}"


def test_src_tag_skipped_when_chunk_id_has_unsafe_chars():
    bad = Provenance(
        source_type="rag",
        source_id="abc",
        document_id="file-1",
        chunk_id="has spaces",
    )
    assert _src_tag(bad) == ""


def test_src_tag_skipped_when_document_id_missing():
    bad = Provenance(
        source_type="rag",
        source_id="abc",
        document_id="",
        chunk_id="abc",
    )
    assert _src_tag(bad) == ""


def test_format_context_structured_appends_src_tags_to_rag_chunks():
    frags = [
        _frag("rag", chunk_id="c1", document_id="f1", content="Revenue fact."),
        _frag("rag", chunk_id="c2", document_id="f1", content="Margin fact."),
    ]
    rendered = format_context_structured(frags)
    assert "## RELEVANT KNOWLEDGE" in rendered
    assert "Revenue fact.\n[SRC:c1:f1:0]" in rendered
    assert "Margin fact.\n[SRC:c2:f1:0]" in rendered


def test_format_context_structured_omits_src_for_non_citable_fragments():
    frags = [
        ContextFragment(
            content="User is an employment lawyer.",
            fragment_type=FragmentType.IDENTITY,
            provenance=Provenance(source_type="identity", source_id="u1"),
        ),
    ]
    rendered = format_context_structured(frags)
    assert "[SRC:" not in rendered


# ---------------------------------------------------------------
# System prompt injection
# ---------------------------------------------------------------


def test_build_system_prompt_includes_inline_citations_rule():
    spec = {
        "agent_id": "test-agent",
        "system_prompt": "You are a test agent.",
        "tools": [],
    }
    prompt = build_system_prompt(spec)
    assert "## INLINE CITATIONS" in prompt
    assert "[PROV:<chunk_id>:<source_file_id>:<page>]" in prompt
    assert "[SRC:...]" in prompt
    # Fabrication ban must be explicit — this is the trust-critical line.
    assert "VERBATIM" in prompt
    assert "fabricated" in prompt.lower()


# ---------------------------------------------------------------
# message_delta carries citations
# ---------------------------------------------------------------


def test_message_delta_includes_citations_when_present():
    cites = [
        {"ordinal": 1, "marker_id": "abc", "chunk_id": "c1",
         "source_file_id": "f1", "page": 0},
    ]
    evt = message_delta(
        stream_id="s1", stop_reason=StopReason.END_TURN,
        input_tokens=10, output_tokens=20, citations=cites,
    )
    assert evt.data["citations"] == cites
    sse_bytes = evt.to_sse()
    payload = json.loads(sse_bytes.decode().split("data: ")[1].strip())
    assert payload["citations"][0]["chunk_id"] == "c1"


def test_message_delta_omits_citations_when_none_or_empty():
    evt = message_delta(
        stream_id="s1", stop_reason=StopReason.END_TURN,
        input_tokens=10, output_tokens=20,
    )
    assert "citations" not in evt.data
    evt2 = message_delta(
        stream_id="s1", stop_reason=StopReason.END_TURN,
        input_tokens=10, output_tokens=20, citations=[],
    )
    assert "citations" not in evt2.data
