"""Unit tests for the per-section word-floor walker.

The walker (`_walk_sections`) parses `##`-headed markdown into a
``{section_name: word_count}`` map so the quality-beats harness can
enforce per-section floors in addition to the global word floor.

The canonical failure mode this catches: a 2000-word artifact whose
``Methodology`` section is 150 words. Global floor passes; per-section
floor fails. Aurora-style "looks thorough at a glance, hollow on
read" symptom.
"""
from __future__ import annotations

import pytest

from tests.quality_beats.conftest import (
    _walk_sections,
    assert_beat_quality,
    BeatResult,
)


def _make_result(text: str) -> BeatResult:
    return BeatResult(
        text=text,
        thinking_text="",
        total_tokens_visible=len(text.split()),
        total_tokens_thinking=0,
    )


class TestWalker:
    def test_empty_text(self):
        assert _walk_sections("") == {}

    def test_no_headings_buckets_to_preamble(self):
        out = _walk_sections("Just a paragraph of body text with no headings.")
        assert out == {"__preamble__": 9}

    def test_single_section(self):
        out = _walk_sections(
            "## Executive Summary\n\nOne sentence summary here.\n"
        )
        assert out == {"Executive Summary": 4}

    def test_multi_section(self):
        text = (
            "## Executive Summary\n\nFirst section body.\n\n"
            "## Methodology\n\nSecond section is shorter.\n\n"
            "## Findings\n\nThird body has many words to count cleanly.\n"
        )
        out = _walk_sections(text)
        assert out == {
            "Executive Summary": 3,
            "Methodology": 4,
            "Findings": 8,
        }

    def test_preamble_and_sections(self):
        text = (
            "Lead-in paragraph.\n\n"
            "## Body\n\nBody words here.\n"
        )
        out = _walk_sections(text)
        assert out == {"__preamble__": 2, "Body": 3}


class TestPerSectionFloorAssertion:
    def test_passes_when_all_sections_clear_floor(self):
        text = (
            "## Executive Summary\n\n" + " ".join(["word"] * 20) + "\n\n"
            "## Methodology\n\n" + " ".join(["word"] * 30) + "\n\n"
            "## Findings\n\n" + " ".join(["word"] * 40) + "\n"
        )
        # required_vocab = ["word"] so vocabulary assertion passes
        assert_beat_quality(
            _make_result(text),
            required_vocab=["word"],
            min_words=80,
            min_citation_density=0.0,
            per_section_min_words={
                "Executive Summary": 10,
                "Methodology": 10,
                "Findings": 10,
            },
        )

    def test_fails_when_one_section_below_floor(self):
        text = (
            "## Executive Summary\n\n" + " ".join(["word"] * 20) + "\n\n"
            "## Methodology\n\n" + " ".join(["word"] * 5) + "\n\n"
            "## Findings\n\n" + " ".join(["word"] * 40) + "\n"
        )
        with pytest.raises(AssertionError) as ei:
            assert_beat_quality(
                _make_result(text),
                required_vocab=["word"],
                min_words=60,
                min_citation_density=0.0,
                per_section_min_words={
                    "Executive Summary": 10,
                    "Methodology": 20,
                    "Findings": 10,
                },
            )
        assert "Methodology" in str(ei.value)
        assert "5 words" in str(ei.value)
        assert "floor 20" in str(ei.value)

    def test_fails_when_section_missing_entirely(self):
        text = "## Executive Summary\n\n" + " ".join(["word"] * 50)
        with pytest.raises(AssertionError) as ei:
            assert_beat_quality(
                _make_result(text),
                required_vocab=["word"],
                min_words=50,
                min_citation_density=0.0,
                per_section_min_words={
                    "Executive Summary": 10,
                    "Methodology": 10,
                },
            )
        assert "Methodology" in str(ei.value)
        assert "missing" in str(ei.value).lower()

    def test_case_insensitive_section_matching(self):
        """Section names match case-insensitively so a template with
        'EXECUTIVE SUMMARY' (uppercase) and a renderer that emits
        'Executive Summary' (titlecase) still align."""
        text = (
            "## executive summary\n\n" + " ".join(["w"] * 20) + "\n\n"
            "## METHODOLOGY\n\n" + " ".join(["w"] * 20) + "\n"
        )
        assert_beat_quality(
            _make_result(text),
            required_vocab=["w"],
            min_words=40,
            min_citation_density=0.0,
            per_section_min_words={
                "Executive Summary": 10,
                "Methodology": 10,
            },
        )
