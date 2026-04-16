"""Shared fixtures and helpers for per-industry quality-beat tests (Tranche 7).

Every quality-beat test follows the same shape:

* Fire a realistic domain prompt through a live model call (Sonnet).
* Capture the visible text response.
* Assert: length floor, domain-vocabulary presence, citation density,
  visible-vs-thinking ratio.

Skipping is centralised — the ``run_beat`` fixture checks for
``ANTHROPIC_API_KEY`` at the environment level and skips the test
cleanly when it's missing. CI only runs these when launched with
``pytest -m quality_beats``.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Iterable

import pytest


@dataclass
class BeatResult:
    text: str
    thinking_text: str
    total_tokens_visible: int
    total_tokens_thinking: int


def _api_key_present() -> bool:
    """Check both OS env and the pydantic settings object (.env) so
    dev boxes that source the key from .env still get the test."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        return True
    try:
        from cyrenza.config import get_settings
        return bool(get_settings().anthropic_api_key)
    except Exception:
        return False


def _beats_enabled() -> bool:
    """Gate on a dedicated env variable so a developer with a key in
    .env doesn't accidentally run these every test cycle — they're
    slow + expensive and opt-in."""
    return os.environ.get("CYRENZA_RUN_QUALITY_BEATS") == "1"


@pytest.fixture
def run_beat():
    """Returns an async callable that fires a real model request and
    returns a :class:`BeatResult`. Skips the test unless
    CYRENZA_RUN_QUALITY_BEATS=1 is set AND an API key is available."""
    if not _beats_enabled():
        pytest.skip(
            "Set CYRENZA_RUN_QUALITY_BEATS=1 to run quality beats. "
            "They issue real model calls and cost ~$0.05 each."
        )
    if not _api_key_present():
        pytest.skip(
            "ANTHROPIC_API_KEY not configured (neither env nor .env). "
            "Quality beats require a live model."
        )

    async def _run(prompt: str, *, model_tier: str = "advanced") -> BeatResult:
        from cyrenza.llm.providers import (
            BlockDelta, BlockStart, BlockStop, MessageEnd, get_provider,
        )
        from cyrenza.llm.registry import resolve_model

        model = resolve_model(model_tier)
        provider = get_provider(model.provider)

        visible_parts: list[str] = []
        thinking_parts: list[str] = []
        input_tokens = 0
        output_tokens = 0
        in_thinking_block = False

        async for event in provider.stream(
            model=model,
            system_prompt=(
                "You are a senior domain specialist. Give a deep, "
                "substantive, numbered analysis with concrete numbers, "
                "frameworks, and citations."
            ),
            messages=[{"role": "user", "content": prompt}],
            tools=None,
            temperature=0.3,
            max_tokens=4000,
        ):
            if isinstance(event, BlockStart):
                in_thinking_block = event.block_type == "thinking"
            elif isinstance(event, BlockStop):
                in_thinking_block = False
            elif isinstance(event, BlockDelta):
                if event.delta_type == "thinking_delta":
                    thinking_parts.append(event.text)
                elif event.delta_type == "text_delta":
                    if in_thinking_block:
                        thinking_parts.append(event.text)
                    else:
                        visible_parts.append(event.text)
            elif isinstance(event, MessageEnd):
                input_tokens = event.input_tokens
                output_tokens = event.output_tokens

        return BeatResult(
            text="".join(visible_parts),
            thinking_text="".join(thinking_parts),
            total_tokens_visible=output_tokens,
            total_tokens_thinking=0,  # provider may not split this; best-effort
        )

    return _run


def assert_beat_quality(
    result: BeatResult,
    *,
    required_vocab: Iterable[str],
    min_words: int = 1500,
    min_citation_density: float = 0.005,  # 1 citation per ~200 words
) -> None:
    """Assert the beat result meets the shared quality floor."""
    words = result.text.split()
    word_count = len(words)
    assert word_count >= min_words, (
        f"Response too thin: {word_count} words (floor {min_words})"
    )

    text_lower = result.text.lower()
    missing = [term for term in required_vocab if term.lower() not in text_lower]
    assert not missing, f"Missing domain vocabulary: {missing}"

    citation_pattern = re.compile(r"\[(?:source|ref|cite)\s*:", re.IGNORECASE)
    citations = len(citation_pattern.findall(result.text))
    density = citations / max(1, word_count)
    assert density >= min_citation_density, (
        f"Citation density too low: {citations} citations / "
        f"{word_count} words = {density:.4f} (floor {min_citation_density})"
    )
