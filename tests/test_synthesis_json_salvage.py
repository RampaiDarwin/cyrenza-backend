"""Synthesis JSON parser — truncation / unclosed-fence salvage.

A model that hits max_tokens (or forgets the closing ``` fence) leaves an
open ```json with an unbalanced object. Pre-fix this hard-failed the whole
synthesis; now it salvages the section objects that completed before the
cutoff. Reproduces the exact qwen2.5-on-Ollama failure shape observed live.
"""
from __future__ import annotations

from cyrenza.tools.artifact_synthesis.synthesizer import (
    _parse_synthesis_json,
    _salvage_truncated_sections,
)

# Opening ```json fence, two COMPLETE section objects, then a third truncated
# mid-body — exactly what qwen2.5 produced when the token cap cut it off.
TRUNCATED_FENCED = (
    '```json\n{\n'
    '  "title": "Project Atlas — Senior Credit Facility",\n'
    '  "sections": [\n'
    '    {"heading": "Transaction Summary", "body": "Recommends a $75M unitranche facility."},\n'
    '    {"heading": "Covenant Package", "body": "DSCR 1.35x vs the 1.20x covenant; cushion present."},\n'
    '    {"heading": "Recovery Analysis", "body": "Under the downside case, recovery clears at'
)


def test_salvage_recovers_complete_sections_from_truncated_fenced_output():
    data = _parse_synthesis_json(TRUNCATED_FENCED)
    assert data["title"] == "Project Atlas — Senior Credit Facility"
    headings = [s["heading"] for s in data["sections"]]
    # The two complete sections are recovered; the truncated third is dropped.
    assert headings == ["Transaction Summary", "Covenant Package"]
    assert "DSCR" in data["sections"][1]["body"]


def test_salvage_helper_returns_none_without_sections():
    assert _salvage_truncated_sections("just prose, no json here") is None
    assert _salvage_truncated_sections('```json\n{"title": "X"}') is None


def test_normal_fenced_json_still_parses_unchanged():
    raw = '```json\n{"title": "T", "sections": [{"heading": "H", "body": "B"}]}\n```'
    data = _parse_synthesis_json(raw)
    assert data["title"] == "T"
    assert data["sections"][0]["heading"] == "H"


def test_unfenced_complete_json_still_parses_unchanged():
    raw = '{"title": "T", "sections": [{"heading": "H", "body": "B"}]}'
    data = _parse_synthesis_json(raw)
    assert data["sections"][0]["body"] == "B"
