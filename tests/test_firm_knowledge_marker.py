"""firm_knowledge_check ready-to-paste citation marker — 2026-06-13.

The tool used to hand the model artifact_id + qualifier as separate
fields and tell it to *construct* ``[FIRM:id:topic]`` — i.e. transcribe
a 36-char UUID. Two live compounding-demo runs failed exactly there
(the model emitted a near-miss id the resolution gate rejected as
fabricated). web_search never had this problem because it ships a
finished ``citation_marker``; ``_build_firm_marker`` brings FIRM to
parity. These tests pin: every emitted marker satisfies the real
``FIRM_RE`` grammar, and invalid artifact ids are dropped (never a
degenerate marker the model can hallucinate off).
"""
from __future__ import annotations

import pytest

from cyrenza.tools.artifact_synthesis.provenance import FIRM_RE
from cyrenza.tools.firm_knowledge_check import _build_firm_marker

_UUID = "9f263a2a-3849-4c32-aadc-606e67166c73"


def test_explicit_qualifier_builds_valid_marker():
    m = _build_firm_marker(_UUID, "atlantic-quarter", "ignored topic")
    assert m == f"[FIRM:{_UUID}:atlantic-quarter]"
    assert FIRM_RE.fullmatch(m)


def test_empty_qualifier_falls_back_to_topic():
    m = _build_firm_marker(_UUID, "", "Atlantic Quarter credit memo")
    assert FIRM_RE.fullmatch(m), m
    assert _UUID in m


def test_qualifier_bad_chars_are_sanitised():
    # Colons + punctuation are illegal in the qualifier segment; they
    # must be scrubbed so the marker still parses.
    m = _build_firm_marker(_UUID, "deal: rent-cut & DSCR!", "topic")
    assert FIRM_RE.fullmatch(m), m
    assert ":" not in m.split(":", 2)[2]  # nothing illegal after the 2nd colon


def test_long_qualifier_is_clamped_to_grammar():
    m = _build_firm_marker(_UUID, "x" * 200, "topic")
    assert FIRM_RE.fullmatch(m), m


def test_both_qualifier_and_topic_empty_uses_firm_prior():
    m = _build_firm_marker(_UUID, "", "")
    assert m == f"[FIRM:{_UUID}:firm-prior]"
    assert FIRM_RE.fullmatch(m)


@pytest.mark.parametrize("bad_id", ["", "ab", "   ", "has spaces", "has:colon"])
def test_invalid_artifact_id_drops_marker(bad_id):
    assert _build_firm_marker(bad_id, "topic", "topic") == ""
