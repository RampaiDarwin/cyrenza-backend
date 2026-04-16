"""Phase 5 — full-response memory extraction.

Verifies the `_build_extraction_text` helper replaces the pre-Phase-5
`accumulated_text[:4000]` truncation. Long responses are digested via a
cheap LLM; short responses pass through verbatim; LLM failure falls back
to a much larger window than the old 4 KB.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest


class TestBuildExtractionText:
    @pytest.mark.asyncio
    async def test_short_response_passed_verbatim(self):
        from cyrenza.memory.store import _build_extraction_text

        asst = "Short assistant response mentioning Acme Corp and $1.2M revenue."
        result = await _build_extraction_text(
            user_message="What's up?",
            assistant_text=asst,
        )
        assert asst in result
        assert "User: What's up?" in result
        # No "digest" marker on short content.
        assert "digest" not in result.lower()

    @pytest.mark.asyncio
    async def test_long_response_uses_digest(self):
        from cyrenza.memory.store import _build_extraction_text

        asst = "Fact about Acme Corp. " * 3000  # ~60 KB

        fake_digest = "Acme Corp — IRR 22%, FY24 revenue $45M [source: Q3]."
        with patch(
            "cyrenza.memory.store._summarize_assistant_for_extraction",
            new=AsyncMock(return_value=fake_digest),
        ):
            out = await _build_extraction_text(
                user_message="Summarize it",
                assistant_text=asst,
            )

        assert fake_digest in out
        assert "digest of" in out.lower()
        # Digest output must be much smaller than the original.
        assert len(out) < 20_000

    @pytest.mark.asyncio
    async def test_summarization_failure_falls_back_to_truncation(self):
        """Must NOT fall back to 4 KB — the whole point of Phase 5 is that
        the minimum window is much larger."""
        from cyrenza.memory.store import _build_extraction_text

        asst = "a" * 30_000

        with patch(
            "cyrenza.memory.store._summarize_assistant_for_extraction",
            new=AsyncMock(side_effect=RuntimeError("llm down")),
        ):
            out = await _build_extraction_text(
                user_message="msg",
                assistant_text=asst,
            )

        # Expect the fallback window (15 KB), not the legacy 4 KB.
        assert "truncated" in out.lower()
        # There must be substantially more than 4 KB of content.
        assert out.count("a") >= 14_000

    @pytest.mark.asyncio
    async def test_digest_empty_triggers_fallback(self):
        from cyrenza.memory.store import _build_extraction_text

        with patch(
            "cyrenza.memory.store._summarize_assistant_for_extraction",
            new=AsyncMock(return_value="   "),  # empty digest
        ):
            out = await _build_extraction_text(
                user_message="m",
                assistant_text="b" * 30_000,
            )
        assert "truncated" in out.lower()


class TestStreamPyNoLongerTruncates:
    def test_4000_truncation_removed(self):
        """Source-level invariant: `accumulated_text[:4000]` must not appear
        in the memory-extraction call site of stream.py."""
        src = Path("cyrenza/pipeline/stream.py").read_text()
        # Locate the extract_and_store_memories call site.
        start = src.index("extract_and_store_memories")
        end = start + 2000
        chunk = src[start:end]
        assert "[:4000]" not in chunk, (
            "stream.py still hard-truncates the assistant text to 4000 chars; "
            "Phase 5 requires _build_extraction_text"
        )
        assert "_build_extraction_text" in chunk
