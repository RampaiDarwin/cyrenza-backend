"""Phase 4 — RAG / Weaviate failure-mode fixes.

Covers:
  * Circuit breaker opens after N consecutive failures
  * VectorStoreUnavailable raised when the breaker is open
  * OCR vision cap halts processing at the token budget
  * `require_weaviate_at_startup` setting exists with safe default
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest


class TestCircuitBreakerPrimitive:
    def test_closed_initially(self):
        from cyrenza.rag.vector_store import _CircuitBreaker

        b = _CircuitBreaker(threshold=3, reset_seconds=30)
        assert not b.is_open()

    def test_opens_after_threshold_failures(self):
        from cyrenza.rag.vector_store import _CircuitBreaker

        b = _CircuitBreaker(threshold=3, reset_seconds=30)
        for _ in range(3):
            b.record_failure()
        assert b.is_open()

    def test_success_resets_counter(self):
        from cyrenza.rag.vector_store import _CircuitBreaker

        b = _CircuitBreaker(threshold=3, reset_seconds=30)
        b.record_failure()
        b.record_failure()
        b.record_success()
        # One more failure should NOT be enough now — counter was reset.
        b.record_failure()
        assert not b.is_open()

    def test_reset_window_allows_probe(self):
        """After `reset_seconds` elapse, the breaker half-opens so a single
        probe call can succeed and close it."""
        import time

        from cyrenza.rag.vector_store import _CircuitBreaker

        b = _CircuitBreaker(threshold=2, reset_seconds=0.05)
        b.record_failure()
        b.record_failure()
        assert b.is_open()
        time.sleep(0.06)
        # Probe window — is_open() returns False, allowing the caller one shot.
        assert not b.is_open()


class TestVectorStoreUnavailable:
    def test_is_exception(self):
        from cyrenza.rag.vector_store import VectorStoreUnavailable

        assert issubclass(VectorStoreUnavailable, Exception)

    @pytest.mark.asyncio
    async def test_store_raises_when_breaker_open(self):
        from cyrenza.rag.vector_store import VectorStore, VectorStoreUnavailable

        store = VectorStore()
        # Force open
        for _ in range(store._breaker.threshold):
            store._breaker.record_failure()
        assert store._breaker.is_open()

        with pytest.raises(VectorStoreUnavailable):
            await store.store([], [], "tenant-1")

    @pytest.mark.asyncio
    async def test_store_wraps_weaviate_errors(self):
        """Underlying weaviate errors should surface as VectorStoreUnavailable."""
        from cyrenza.rag.vector_store import VectorStore, VectorStoreUnavailable

        store = VectorStore()
        # Fake a connected client whose batch op raises.
        fake_client = MagicMock()

        def _boom(*a, **kw):
            raise RuntimeError("weaviate nuked")

        fake_collection = MagicMock()
        fake_collection.tenants.exists.return_value = True
        fake_collection.with_tenant.return_value = fake_collection
        fake_collection.batch.dynamic = _boom
        fake_client.collections.get.return_value = fake_collection
        store._client = fake_client

        with pytest.raises(VectorStoreUnavailable):
            await store.store(
                [{"content": "x"}], [[0.1, 0.2]], "tenant-1",
            )


class TestOCRVisionCap:
    @pytest.mark.asyncio
    async def test_cap_stops_processing(self):
        """Once the running token estimate exceeds the cap, remaining pages
        are skipped and the method is flagged as partial."""
        import cyrenza.vault.reader as reader_mod

        # Build a fake PyMuPDF "document" of 6 pages.
        class _Pix:
            def tobytes(self, fmt): return b"PNG"

        class _Page:
            def get_pixmap(self, dpi): return _Pix()

        doc = MagicMock()
        doc.__getitem__ = lambda self, i: _Page()

        # Each page's OCR returns ~30k chars → ~7500 tokens each; cap at
        # 10k tokens will break after the second page.
        with patch.object(reader_mod, "_vision_llm_extract",
                           new=AsyncMock(return_value="x" * 30_000)), \
             patch("cyrenza.config.get_settings") as mock_s:
            mock_settings = MagicMock()
            mock_settings.ocr_vision_llm_fallback = True
            mock_settings.ocr_vision_max_tokens = 10_000
            mock_s.return_value = mock_settings

            parts = await reader_mod._vision_ocr_pdf_pages(doc, range(6))

        # Hit the cap after 1-2 pages (first page alone already at 7500 tokens,
        # second hits 15k > 10k cap).
        assert parts is not None
        # STALE (2026-07): the OCR path now appends a LOUD truncation banner as
        # an extra parts element when it caps (the 2026-07-02 "loud OCR
        # truncation" change), so len(parts) counts content pages PLUS the
        # banner. Assert on content pages (banner excluded) for the cap, and
        # separately assert the banner is present.
        content_pages = [p for p in parts if not p.lstrip().startswith("[EXTRACTION TRUNCATED")]
        banners = [p for p in parts if p.lstrip().startswith("[EXTRACTION TRUNCATED")]
        assert len(content_pages) <= 2, (
            f"expected <=2 content pages processed, got {len(content_pages)}"
        )
        assert banners, "capped OCR must emit a loud truncation banner"
        assert reader_mod._last_extraction_method == "ocr_vision_partial"


class TestSettingsDefaults:
    def test_require_weaviate_defaults_false(self):
        from cyrenza.config import Settings

        s = Settings()
        assert s.require_weaviate_at_startup is False

    def test_ocr_vision_max_tokens_default(self):
        from cyrenza.config import Settings

        s = Settings()
        assert s.ocr_vision_max_tokens == 50_000

    def test_breaker_settings_present(self):
        from cyrenza.config import Settings

        s = Settings()
        assert s.weaviate_breaker_threshold >= 1
        assert s.weaviate_breaker_reset_seconds > 0
