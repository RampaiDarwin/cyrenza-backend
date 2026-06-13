"""
Context compilation tests — parallel fetch, PII redaction, budget packing,
deterministic ordering, structured formatting.
"""

from __future__ import annotations

import pytest

from cyrenza.pipeline.context import (
    ContextFragment,
    FragmentType,
    PIIType,
    Provenance,
    RedactionPolicy,
    _detect_document_type,
    _estimate_tokens,
    _keyword_relevance,
    _process_inline_files,
    compute_request_hash,
    format_context_structured,
    order_fragments_deterministic,
    pack_fragments_to_budget,
    redact_fragments,
    redact_pii,
)

# =============================================================================
# Token Estimation
# =============================================================================

class TestTokenEstimation:
    def test_estimate_tokens_english(self):
        text = "This is a test sentence with about forty characters."
        tokens = _estimate_tokens(text)
        # ~4 chars per token, 51 chars → ~12-13 tokens
        assert 10 <= tokens <= 15

    def test_estimate_tokens_empty(self):
        assert _estimate_tokens("") == 1  # min 1

    def test_keyword_relevance_high_overlap(self):
        query = "credit risk analysis for corporate borrower"
        content = "This report analyzes the credit risk profile of the corporate borrower including financial ratios"
        score = _keyword_relevance(query, content)
        assert score > 0.5

    def test_keyword_relevance_no_overlap(self):
        query = "credit risk analysis"
        content = "The weather today is sunny with clear skies and mild temperatures"
        score = _keyword_relevance(query, content)
        assert score < 0.3

    def test_keyword_relevance_empty_query(self):
        assert _keyword_relevance("", "some content") == 0.3


# =============================================================================
# PII Redaction
# =============================================================================

class TestPIIRedaction:
    def test_redact_email(self):
        text = "Contact john.doe@example.com for details"
        redacted, count, _ = redact_pii(text)
        assert "[EMAIL_REDACTED]" in redacted
        assert "john.doe@example.com" not in redacted
        assert count == 1

    def test_redact_ssn(self):
        text = "SSN: 123-45-6789"
        redacted, count, _ = redact_pii(text)
        assert "[SSN_REDACTED]" in redacted
        assert "123-45-6789" not in redacted
        assert count == 1

    def test_redact_credit_card_visa(self):
        text = "Card: 4111111111111111"
        redacted, count, _ = redact_pii(text)
        assert "[CARD_REDACTED]" in redacted
        assert "4111111111111111" not in redacted

    def test_redact_credit_card_mastercard(self):
        text = "Card: 5500000000000004"
        redacted, count, _ = redact_pii(text)
        assert "[CARD_REDACTED]" in redacted

    def test_redact_phone(self):
        text = "Call (555) 123-4567"
        redacted, count, _ = redact_pii(text)
        assert "[PHONE_REDACTED]" in redacted
        assert count == 1

    def test_redact_api_key(self):
        text = "Key: sk-abcdefghijklmnopqrstuvwxyz123456789"
        redacted, count, _ = redact_pii(text)
        assert "[KEY_REDACTED]" in redacted

    def test_redact_multiple_types(self):
        text = "Email: test@test.com, SSN: 123-45-6789, Phone: 555-123-4567"
        redacted, count, _ = redact_pii(text)
        assert count >= 3
        assert "test@test.com" not in redacted
        assert "123-45-6789" not in redacted

    def test_redact_preserves_non_pii(self):
        text = "Revenue was $5.2M with EBITDA of $1.1M"
        redacted, count, _ = redact_pii(text)
        assert count == 0
        assert redacted == text

    def test_redaction_policy_disabled(self):
        text = "Email: test@test.com"
        policy = RedactionPolicy(enabled=False)
        redacted, count, _ = redact_pii(text, policy)
        assert count == 0
        assert redacted == text  # Nothing redacted

    def test_redaction_policy_selective(self):
        text = "Email: test@test.com, SSN: 123-45-6789"
        policy = RedactionPolicy(enabled=True, redact_types={PIIType.SSN})
        redacted, count, _ = redact_pii(text, policy)
        assert "test@test.com" in redacted  # Email preserved
        assert "[SSN_REDACTED]" in redacted  # SSN redacted
        assert count == 1

    def test_redact_fragments_applies_to_all(self):
        fragments = [
            ContextFragment(
                content="Contact john@test.com about the deal",
                fragment_type=FragmentType.CONVERSATION,
                provenance=Provenance(source_type="conversation", source_id="1"),
            ),
            ContextFragment(
                content="SSN on file: 123-45-6789",
                fragment_type=FragmentType.SOURCE,
                provenance=Provenance(source_type="rag", source_id="2"),
            ),
        ]
        redacted, total, _ = redact_fragments(fragments)
        assert total >= 2
        assert "[EMAIL_REDACTED]" in redacted[0].content
        assert "[SSN_REDACTED]" in redacted[1].content


# =============================================================================
# Budget Packing
# =============================================================================

class TestBudgetPacking:
    def test_packing_respects_budget(self):
        fragments = [
            ContextFragment(
                content="x" * 400,  # ~100 tokens
                fragment_type=FragmentType.SOURCE,
                provenance=Provenance(source_type="rag", source_id=str(i)),
                relevance_score=0.9 - i * 0.1,
            )
            for i in range(10)
        ]

        packed = pack_fragments_to_budget(
            fragments, token_budget=500, system_prompt_tokens=100, new_message_tokens=50
        )

        total_tokens = sum(f.token_estimate for f in packed)
        # Budget: 500 - 100 - 50 - 75 (15% reserve) = 275 available
        assert total_tokens <= 275
        assert len(packed) < len(fragments)

    def test_packing_truncates_oversized(self):
        # One huge fragment
        huge = ContextFragment(
            content="x" * 40000,  # ~10K tokens
            fragment_type=FragmentType.SOURCE,
            provenance=Provenance(source_type="rag", source_id="big"),
            relevance_score=0.9,
        )

        packed = pack_fragments_to_budget(
            [huge], token_budget=2000, system_prompt_tokens=100, new_message_tokens=50
        )

        assert len(packed) == 1
        assert "[...truncated]" in packed[0].content
        assert packed[0].token_estimate < 2000

    def test_packing_deduplicates(self):
        # Two fragments with identical content
        f1 = ContextFragment(
            content="Identical content here",
            fragment_type=FragmentType.SOURCE,
            provenance=Provenance(source_type="rag", source_id="1"),
        )
        f2 = ContextFragment(
            content="Identical content here",
            fragment_type=FragmentType.SOURCE,
            provenance=Provenance(source_type="vault", source_id="2"),
        )

        packed = pack_fragments_to_budget([f1, f2], token_budget=10000)
        assert len(packed) == 1  # Deduplicated

    def test_packing_highest_score_first(self):
        low = ContextFragment(
            content="low relevance content",
            fragment_type=FragmentType.SOURCE,
            provenance=Provenance(source_type="rag", source_id="low"),
            relevance_score=0.1,
        )
        high = ContextFragment(
            content="high relevance content",
            fragment_type=FragmentType.SOURCE,
            provenance=Provenance(source_type="rag", source_id="high"),
            relevance_score=0.9,
        )

        packed = pack_fragments_to_budget([low, high], token_budget=10000)
        assert packed[0].provenance.source_id == "high"

    def test_packing_empty_returns_empty(self):
        packed = pack_fragments_to_budget([], token_budget=10000)
        assert packed == []


# =============================================================================
# Deterministic Ordering
# =============================================================================

class TestDeterministicOrdering:
    def test_same_input_same_output(self):
        fragments = [
            ContextFragment(
                content=f"Fragment {i}",
                fragment_type=ftype,
                provenance=Provenance(source_type="test", source_id=str(i)),
                relevance_score=0.5,
            )
            for i, ftype in enumerate([
                FragmentType.SOURCE,
                FragmentType.IDENTITY,
                FragmentType.CONVERSATION,
                FragmentType.WORKSPACE,
            ])
        ]

        order1 = order_fragments_deterministic(fragments)
        order2 = order_fragments_deterministic(fragments)

        assert [f.content for f in order1] == [f.content for f in order2]

    def test_type_order_respected(self):
        fragments = [
            ContextFragment(
                content="Source content",
                fragment_type=FragmentType.SOURCE,
                provenance=Provenance(source_type="rag", source_id="1"),
            ),
            ContextFragment(
                content="Identity content",
                fragment_type=FragmentType.IDENTITY,
                provenance=Provenance(source_type="identity", source_id="2"),
            ),
        ]

        ordered = order_fragments_deterministic(fragments)
        # IDENTITY should come before SOURCE in type order
        assert ordered[0].fragment_type == FragmentType.IDENTITY
        assert ordered[1].fragment_type == FragmentType.SOURCE


# =============================================================================
# Structured Formatting
# =============================================================================

class TestStructuredFormatting:
    def test_format_includes_section_headers(self):
        fragments = [
            ContextFragment(
                content="User: John, Role: admin",
                fragment_type=FragmentType.IDENTITY,
                provenance=Provenance(source_type="identity", source_id="1"),
            ),
            ContextFragment(
                content="Workspace: Finance Team, Industry: finance",
                fragment_type=FragmentType.WORKSPACE,
                provenance=Provenance(source_type="workspace", source_id="2"),
            ),
            ContextFragment(
                content="RAG result about credit analysis",
                fragment_type=FragmentType.SOURCE,
                provenance=Provenance(source_type="rag", source_id="3"),
            ),
        ]

        formatted = format_context_structured(fragments)
        assert "## USER CONTEXT" in formatted
        assert "## WORKSPACE CONTEXT" in formatted
        assert "## RELEVANT KNOWLEDGE" in formatted

    def test_format_empty_returns_empty(self):
        assert format_context_structured([]) == ""


# =============================================================================
# Request Hash
# =============================================================================

class TestRequestHash:
    def test_same_params_same_hash(self):
        h1 = compute_request_hash("t1", "w1", "u1", "query", ["f1", "f2"], 10000)
        h2 = compute_request_hash("t1", "w1", "u1", "query", ["f1", "f2"], 10000)
        assert h1 == h2

    def test_different_params_different_hash(self):
        h1 = compute_request_hash("t1", "w1", "u1", "query A", ["f1"], 10000)
        h2 = compute_request_hash("t1", "w1", "u1", "query B", ["f1"], 10000)
        assert h1 != h2

    def test_file_order_doesnt_matter(self):
        h1 = compute_request_hash("t1", "w1", "u1", "q", ["f2", "f1"], 10000)
        h2 = compute_request_hash("t1", "w1", "u1", "q", ["f1", "f2"], 10000)
        assert h1 == h2  # Sorted internally


# =============================================================================
# Provenance
# =============================================================================

class TestProvenance:
    def test_fragment_has_provenance(self):
        f = ContextFragment(
            content="Some content",
            fragment_type=FragmentType.SOURCE,
            provenance=Provenance(
                source_type="rag",
                source_id="chunk-123",
                source_name="Q3_Report.pdf",
                document_id="file-456",
                chunk_id="chunk-123",
                confidence=0.85,
            ),
        )
        assert f.provenance.source_type == "rag"
        assert f.provenance.source_name == "Q3_Report.pdf"
        assert f.provenance.document_id == "file-456"
        assert f.provenance.confidence == 0.85

    def test_composite_score_calculation(self):
        # M3.1 — composite_score scales the base formula
        # (relevance·0.4 + importance·0.35 + recency·0.25) by the fragment's
        # memory-layer weight. 2026-06-13 (north-star pillar 1): firm is
        # now 1.20 (firm work product — the moat — out-weights personal
        # memory in the contestable tier); individual dropped to 1.10.
        f = ContextFragment(
            content="Test",
            fragment_type=FragmentType.SOURCE,
            provenance=Provenance(source_type="test", source_id="1"),
            relevance_score=1.0,
            importance_score=1.0,
            recency_score=1.0,
        )
        assert f.layer == "firm"
        assert f.composite_score == pytest.approx(1.20)  # base 1.0 × firm 1.20

        f2 = ContextFragment(
            content="Test2",
            fragment_type=FragmentType.SOURCE,
            provenance=Provenance(source_type="test", source_id="2"),
            relevance_score=0.0,
            importance_score=0.0,
            recency_score=0.0,
        )
        assert f2.composite_score == 0.0

        # Individual-layer fragments (USER_PROFILE / MEMORY) now carry
        # 1.10 — below firm work product. Firm grounding wins the contest;
        # the user's own documents this turn are handled separately by the
        # sacred tier, not by this weight.
        f3 = ContextFragment(
            content="Profile",
            fragment_type=FragmentType.USER_PROFILE,
            provenance=Provenance(source_type="user_profile", source_id="u1"),
            relevance_score=1.0,
            importance_score=1.0,
            recency_score=1.0,
        )
        assert f3.layer == "individual"
        assert f3.composite_score == pytest.approx(1.10)
        assert f3.composite_score < f.composite_score  # firm beats personal memory


# =============================================================================
# Inline File Processing
# =============================================================================

class TestDocumentTypeDetection:
    def test_pdf_mime(self):
        assert _detect_document_type("application/pdf", "report.pdf") == "pdf"

    def test_docx_mime(self):
        mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        assert _detect_document_type(mime, "doc.docx") == "docx"

    def test_xlsx_mime(self):
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        assert _detect_document_type(mime, "data.xlsx") == "xlsx"

    def test_csv_mime(self):
        assert _detect_document_type("text/csv", "data.csv") == "csv"

    def test_image_mime(self):
        assert _detect_document_type("image/png", "photo.png") == "image"
        assert _detect_document_type("image/jpeg", "photo.jpg") == "image"

    def test_json_mime(self):
        assert _detect_document_type("application/json", "data.json") == "json"

    def test_fallback_to_extension(self):
        assert _detect_document_type("application/octet-stream", "report.pdf") == "pdf"
        assert _detect_document_type("application/octet-stream", "data.xlsx") == "xlsx"

    def test_unknown_falls_to_txt(self):
        assert _detect_document_type("application/octet-stream", "mystery") == "txt"


class TestInlineFileProcessing:
    @pytest.mark.asyncio
    async def test_plain_text_extraction(self):
        """Base64-encoded plain text file is extracted correctly."""
        import base64
        content = "Revenue was $5.2M with EBITDA margin of 22%."
        b64 = base64.b64encode(content.encode()).decode()

        fragments = await _process_inline_files(
            [{"filename": "report.txt", "content_type": "text/plain",
              "content_base64": b64, "size_bytes": len(content)}],
            query="financial analysis",
        )

        # Should have 1 content fragment (no summary for single file)
        content_frags = [f for f in fragments if f.provenance.source_type == "inline"]
        assert len(content_frags) == 1
        assert "Revenue was $5.2M" in content_frags[0].content
        assert content_frags[0].fragment_type == FragmentType.INLINE
        assert content_frags[0].importance_score == 0.9
        assert content_frags[0].recency_score == 1.0

    @pytest.mark.asyncio
    async def test_csv_extraction(self):
        """Base64-encoded CSV file is extracted correctly."""
        import base64
        csv_content = "Name,Amount\nDeal A,500000\nDeal B,1200000"
        b64 = base64.b64encode(csv_content.encode()).decode()

        fragments = await _process_inline_files(
            [{"filename": "deals.csv", "content_type": "text/csv",
              "content_base64": b64, "size_bytes": len(csv_content)}],
            query="deal pipeline",
        )

        content_frags = [f for f in fragments if f.provenance.source_type == "inline"]
        assert len(content_frags) == 1
        assert "Deal A" in content_frags[0].content
        assert "1200000" in content_frags[0].content

    @pytest.mark.asyncio
    async def test_json_extraction(self):
        """Base64-encoded JSON file is extracted and pretty-printed."""
        import base64
        import json
        data = {"company": "Acme Corp", "revenue": 5200000}
        b64 = base64.b64encode(json.dumps(data).encode()).decode()

        fragments = await _process_inline_files(
            [{"filename": "data.json", "content_type": "application/json",
              "content_base64": b64, "size_bytes": 50}],
            query="company info",
        )

        content_frags = [f for f in fragments if f.provenance.source_type == "inline"]
        assert len(content_frags) == 1
        assert "Acme Corp" in content_frags[0].content

    @pytest.mark.asyncio
    async def test_multiple_files_produce_summary(self):
        """Multiple inline files produce individual fragments + a summary."""
        import base64
        files = [
            {"filename": f"file_{i}.txt", "content_type": "text/plain",
             "content_base64": base64.b64encode(f"Content {i}".encode()).decode(),
             "size_bytes": 10}
            for i in range(3)
        ]

        fragments = await _process_inline_files(files, query="test")

        content_frags = [f for f in fragments if f.provenance.source_type == "inline"]
        summary_frags = [f for f in fragments if f.provenance.source_type == "inline_summary"]
        assert len(content_frags) == 3
        assert len(summary_frags) == 1
        assert "3 inline file(s)" in summary_frags[0].content
        assert "3 processed" in summary_frags[0].content

    @pytest.mark.asyncio
    async def test_invalid_base64_produces_error_fragment(self):
        """Invalid base64 content produces an error fragment, not a crash."""
        fragments = await _process_inline_files(
            [{"filename": "bad.txt", "content_type": "text/plain",
              "content_base64": "not-valid-base64!!!", "size_bytes": 10}],
            query="test",
        )

        assert len(fragments) == 1
        assert "failed to decode" in fragments[0].content.lower()
        assert fragments[0].provenance.confidence == 0.0

    @pytest.mark.asyncio
    async def test_empty_content_skipped(self):
        """File with empty content_base64 is skipped."""
        fragments = await _process_inline_files(
            [{"filename": "empty.txt", "content_type": "text/plain",
              "content_base64": "", "size_bytes": 0}],
            query="test",
        )

        assert len(fragments) == 0

    @pytest.mark.asyncio
    async def test_oversized_file_produces_warning(self):
        """File exceeding 10MB limit produces a warning fragment."""
        import base64

        # Create a fake "large" file by patching the constant
        from cyrenza.pipeline import context as ctx_module
        original = ctx_module._MAX_INLINE_FILE_BYTES
        ctx_module._MAX_INLINE_FILE_BYTES = 100  # 100 bytes for testing

        try:
            large_content = "x" * 200
            b64 = base64.b64encode(large_content.encode()).decode()
            fragments = await _process_inline_files(
                [{"filename": "huge.txt", "content_type": "text/plain",
                  "content_base64": b64, "size_bytes": 200}],
                query="test",
            )

            assert len(fragments) == 1
            assert "exceeds" in fragments[0].content.lower()
            assert "skipped" in fragments[0].content.lower()
        finally:
            ctx_module._MAX_INLINE_FILE_BYTES = original

    @pytest.mark.asyncio
    async def test_empty_list_returns_empty(self):
        """Empty inline_files list returns no fragments."""
        fragments = await _process_inline_files([], query="test")
        assert fragments == []

    @pytest.mark.asyncio
    async def test_inline_fragment_type_is_inline(self):
        """All inline file fragments have FragmentType.INLINE."""
        import base64
        b64 = base64.b64encode(b"test content").decode()
        fragments = await _process_inline_files(
            [{"filename": "test.txt", "content_type": "text/plain",
              "content_base64": b64, "size_bytes": 12}],
            query="test",
        )
        for f in fragments:
            assert f.fragment_type == FragmentType.INLINE

    @pytest.mark.asyncio
    async def test_provenance_tracks_source(self):
        """Inline fragments have proper provenance metadata."""
        import base64
        b64 = base64.b64encode(b"analysis data").decode()
        fragments = await _process_inline_files(
            [{"filename": "analysis.csv", "content_type": "text/csv",
              "content_base64": b64, "size_bytes": 13}],
            query="analysis",
        )
        content_frags = [f for f in fragments if f.provenance.source_type == "inline"]
        assert len(content_frags) == 1
        assert content_frags[0].provenance.source_name == "analysis.csv"
        assert content_frags[0].provenance.source_id == "inline_0"


class TestInlineInOrdering:
    def test_inline_appears_before_vault_in_order(self):
        """INLINE fragments appear before VAULT in deterministic ordering."""
        fragments = [
            ContextFragment(
                content="Vault file content",
                fragment_type=FragmentType.VAULT,
                provenance=Provenance(source_type="vault", source_id="1"),
            ),
            ContextFragment(
                content="Inline file content",
                fragment_type=FragmentType.INLINE,
                provenance=Provenance(source_type="inline", source_id="2"),
            ),
        ]

        ordered = order_fragments_deterministic(fragments)
        types = [f.fragment_type for f in ordered]
        assert types.index(FragmentType.INLINE) < types.index(FragmentType.VAULT)

    def test_inline_section_header_in_formatting(self):
        """Formatted output includes INLINE ATTACHMENTS header."""
        fragments = [
            ContextFragment(
                content="Inline CSV data here",
                fragment_type=FragmentType.INLINE,
                provenance=Provenance(source_type="inline", source_id="1"),
            ),
        ]

        formatted = format_context_structured(fragments)
        assert "## INLINE ATTACHMENTS" in formatted
        assert "Inline CSV data here" in formatted


class TestRequestHashConversationIsolation:
    """2026-06-12 — the cache-bleed regression. Compiled context includes
    conversation-sourced fragments, so the hash MUST differ across
    conversations and agents for an otherwise-identical request; pre-fix
    the same query in two conversations within the 30s TTL shared one
    cache entry."""

    _BASE = ("t1", "w1", "u1", "same query", ["f1"], 10000)

    def test_different_conversations_hash_differently(self):
        h1 = compute_request_hash(*self._BASE, conversation_id="conv-a")
        h2 = compute_request_hash(*self._BASE, conversation_id="conv-b")
        assert h1 != h2

    def test_different_agents_hash_differently(self):
        h1 = compute_request_hash(
            *self._BASE, conversation_id="conv-a", agent_id="cre-credit-memo",
        )
        h2 = compute_request_hash(
            *self._BASE, conversation_id="conv-a", agent_id="cre-rent-roll",
        )
        assert h1 != h2

    def test_same_identity_still_deterministic(self):
        h1 = compute_request_hash(
            *self._BASE, conversation_id="conv-a", agent_id="cre-credit-memo",
        )
        h2 = compute_request_hash(
            *self._BASE, conversation_id="conv-a", agent_id="cre-credit-memo",
        )
        assert h1 == h2


class TestCtxCacheJsonRoundTrip:
    """2026-06-12 — pickle retired from the Redis context cache
    (deserialising pickle from a shared store is an RCE primitive if the
    store is compromised). The JSON path must round-trip the full
    CompiledContext shape losslessly."""

    def _compiled(self):
        from cyrenza.pipeline.context import (
            CompiledContext,
            ContextFragment,
            FragmentType,
            Provenance,
        )
        frag = ContextFragment(
            content="Tenant pays R185/m2 with 8% escalations.",
            fragment_type=FragmentType.VAULT,
            provenance=Provenance(
                source_type="vault",
                source_id="file-123",
                source_name="anchor_lease.txt",
                chunk_id="chunk-9",
                confidence=0.92,
            ),
            relevance_score=0.8,
        )
        return CompiledContext(
            fragments=[frag],
            system_context="## CONTEXT\n...",
            total_tokens=1234,
            token_budget=10000,
            pii_redacted_count=2,
            provenance_records=[frag.provenance],
            request_hash="abc123",
            sources_fetched={"vault": 1, "rag": 3},
            degraded_reason=None,
            degraded_detail={"trimmed": 0},
            redaction_report={"email": 2},
        )

    def test_round_trip_preserves_everything(self):
        from cyrenza.pipeline.context import (
            _compiled_from_json,
            _compiled_to_json,
        )
        original = self._compiled()
        restored = _compiled_from_json(_compiled_to_json(original))
        assert restored.system_context == original.system_context
        assert restored.total_tokens == original.total_tokens
        assert restored.sources_fetched == original.sources_fetched
        assert restored.redaction_report == original.redaction_report
        assert len(restored.fragments) == 1
        rf, of = restored.fragments[0], original.fragments[0]
        assert rf.content == of.content
        assert rf.fragment_type == of.fragment_type
        assert rf.provenance.source_id == of.provenance.source_id
        assert rf.provenance.confidence == of.provenance.confidence
        assert rf.content_hash == of.content_hash
        assert restored.provenance_records[0].source_name == "anchor_lease.txt"

    def test_payload_is_plain_json_not_pickle(self):
        import json

        from cyrenza.pipeline.context import _compiled_to_json
        payload = _compiled_to_json(self._compiled())
        # Parseable as JSON and contains no pickle opcodes.
        json.loads(payload)
        assert not payload.startswith("\x80")


# ---------------------------------------------------------------------------
# Sacred tier — context north-star pillars 1-2 (2026-06-13). The documents
# THIS turn is about (INLINE attachments + VAULT references) are seated
# before the scored contest and never lose a budget slot to memory/RAG.
# ---------------------------------------------------------------------------


def _frag(ftype, *, sid, tokens, content=None, rel=0.5, imp=0.5, rec=0.5):
    from cyrenza.pipeline.context import (
        ContextFragment,
        FragmentType,
        Provenance,
    )
    return ContextFragment(
        content=content or (f"{sid} " + "word " * tokens),
        fragment_type=ftype,
        provenance=Provenance(source_type=str(ftype.value), source_id=sid),
        token_estimate=tokens,
        relevance_score=rel, importance_score=imp, recency_score=rec,
    )


class TestSacredTier:
    def test_attached_doc_survives_against_high_score_memory(self):
        from cyrenza.pipeline.context import (
            FragmentType,
            pack_fragments_to_budget,
        )
        # A memory pegged to max score vs a modest-scoring attached doc.
        # Budget only fits one. Pre-fix the memory would win; the sacred
        # tier must seat the attached doc regardless.
        memory = _frag(FragmentType.MEMORY, sid="mem", tokens=120,
                       rel=1.0, imp=1.0, rec=1.0)
        attached = _frag(FragmentType.VAULT, sid="rent_roll", tokens=120,
                         rel=0.3, imp=0.3, rec=0.3)
        packed = pack_fragments_to_budget(
            [memory, attached], token_budget=400,
            system_prompt_tokens=0, new_message_tokens=0,
        )
        ids = {p.provenance.source_id for p in packed}
        assert "rent_roll" in ids, "attached doc must always be seated"

    def test_inline_signpost_survives_when_content_truncates(self):
        from cyrenza.pipeline.context import (
            FragmentType,
            pack_fragments_to_budget,
        )
        # A tiny VAULT metadata signpost + a huge INLINE body. Smallest-
        # first seating guarantees the signpost survives whole; the body
        # truncates with a breadcrumb rather than vanishing.
        signpost = _frag(FragmentType.VAULT, sid="meta", tokens=20)
        big_body = _frag(FragmentType.INLINE, sid="lease_body", tokens=5000)
        packed = pack_fragments_to_budget(
            [big_body, signpost], token_budget=1000,
        )
        ids = {p.provenance.source_id for p in packed}
        assert "meta" in ids
        body = next(p for p in packed if p.provenance.source_id == "lease_body")
        assert "fetch full content with the vault tools" in body.content

    def test_sacred_seated_even_on_budget_cliff(self):
        from cyrenza.pipeline.context import (
            FragmentType,
            pack_fragments_to_budget,
        )
        # System prompt + message exceed the post-reserve budget
        # (available <= 0). Pre-fix this returned [] — the agent went
        # blind. Now the sacred floor still seats the task's document.
        attached = _frag(FragmentType.VAULT, sid="deal_doc", tokens=80)
        memory = _frag(FragmentType.MEMORY, sid="mem", tokens=80, rel=1.0)
        packed = pack_fragments_to_budget(
            [attached, memory], token_budget=1000,
            system_prompt_tokens=950, new_message_tokens=200,
        )
        ids = {p.provenance.source_id for p in packed}
        assert "deal_doc" in ids, "sacred floor must survive the cliff"

    def test_contestable_only_cliff_still_returns_empty(self):
        from cyrenza.pipeline.context import (
            FragmentType,
            pack_fragments_to_budget,
        )
        # No sacred fragments + budget cliff → empty (unchanged behavior).
        mem = _frag(FragmentType.MEMORY, sid="mem", tokens=80)
        packed = pack_fragments_to_budget(
            [mem], token_budget=1000,
            system_prompt_tokens=950, new_message_tokens=200,
        )
        assert packed == []

    def test_contestable_still_packs_by_score_after_sacred(self):
        from cyrenza.pipeline.context import (
            FragmentType,
            pack_fragments_to_budget,
        )
        attached = _frag(FragmentType.VAULT, sid="doc", tokens=50)
        hi = _frag(FragmentType.SOURCE, sid="hi", tokens=100, rel=0.9, imp=0.9, rec=0.9)
        lo = _frag(FragmentType.SOURCE, sid="lo", tokens=100, rel=0.1, imp=0.1, rec=0.1)
        packed = pack_fragments_to_budget(
            [lo, hi, attached], token_budget=600,
        )
        ids = [p.provenance.source_id for p in packed]
        assert "doc" in ids                       # sacred seated
        assert ids.index("hi") < ids.index("lo") if "lo" in ids else True
        assert "hi" in ids                        # higher-scored contestable wins
