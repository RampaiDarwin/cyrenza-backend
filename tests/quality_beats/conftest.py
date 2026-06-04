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
from collections.abc import Iterable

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
            BlockDelta,
            BlockStart,
            BlockStop,
            MessageEnd,
            get_provider,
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
    per_section_min_words: dict[str, int] | None = None,
) -> None:
    """Assert the beat result meets the shared quality floor.

    ``per_section_min_words`` (2026-05-11): a dict mapping section
    heading (without the leading ``##``) to its own ``min_words``
    floor. When provided, every named section must clear its
    per-section floor IN ADDITION to the global ``min_words``. This
    catches the "shallow filler section" failure mode that a global
    word count alone misses — a 2000-word artifact with a 150-word
    Methodology section was the canonical Aurora-style symptom.

    The section walker is intentionally simple: split the text on
    ``\\n## `` markdown headings and bucket the body between each
    pair of headings under the first heading's name. Sections not
    listed in ``per_section_min_words`` are not enforced.
    """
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

    if per_section_min_words:
        section_counts = _walk_sections(result.text)
        section_failures: list[str] = []
        for heading, floor in per_section_min_words.items():
            # Match case-insensitively and tolerate trailing whitespace
            key = next(
                (k for k in section_counts if k.lower().strip() == heading.lower().strip()),
                None,
            )
            if key is None:
                section_failures.append(
                    f"section '{heading}' missing entirely"
                )
                continue
            actual = section_counts[key]
            if actual < floor:
                section_failures.append(
                    f"section '{heading}': {actual} words (floor {floor})"
                )
        assert not section_failures, (
            "Per-section word floor failures:\n  - "
            + "\n  - ".join(section_failures)
        )


def _walk_sections(text: str) -> dict[str, int]:
    """Return a ``{section_heading: word_count}`` map for the text.

    Section boundaries are ``##`` markdown headings (the canonical
    template_spec shape). Body between two headings is attributed to
    the FIRST heading. Text before the first heading is bucketed
    under ``"__preamble__"`` (rarely useful but kept for parity).
    """
    out: dict[str, int] = {}
    # Split keeping headings as boundary markers
    parts = re.split(r"(?m)^##\s+(.+?)\s*$", text)
    if not parts:
        return out
    # parts[0] is the preamble (text before the first heading)
    preamble = parts[0].strip()
    if preamble:
        out["__preamble__"] = len(preamble.split())
    # Subsequent pairs: (heading_name, body)
    for i in range(1, len(parts), 2):
        heading = parts[i].strip()
        body = parts[i + 1] if i + 1 < len(parts) else ""
        out[heading] = len(body.split())
    return out
