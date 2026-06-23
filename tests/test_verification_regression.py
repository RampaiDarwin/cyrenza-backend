"""Verification regression harness — re-runs the verification corpus and
asserts every caught failure STAYS caught and every clean control stays clean.

This is the compounding-depth moat (#2): a gate can never silently weaken
without failing CI, and the set of failure modes Cyrenza is hardened against
only grows. See ``tests/verification_corpus.py`` for the cases + the protocol
to add a real catch.
"""

import pytest

from tests.verification_corpus import GATES, VERIFICATION_CASES, run_case


@pytest.mark.parametrize("case", VERIFICATION_CASES, ids=lambda c: c["name"])
def test_verification_case(case):
    caught = run_case(case)
    verb = "missed (regression!)" if case["expect_caught"] else "false-fired on"
    assert caught is case["expect_caught"], (
        f"{case['name']}: gate {verb} this case "
        f"(provenance: {case['provenance']})"
    )


def test_corpus_covers_every_gate_both_ways():
    # Each gate must carry at least one caught case AND one clean control, so
    # the corpus guards both detection and no-false-positive for every gate.
    for gate in GATES:
        cases = [c for c in VERIFICATION_CASES if c["gate"] == gate]
        assert cases, f"{gate}: no cases in the corpus"
        assert any(c["expect_caught"] for c in cases), f"{gate}: no positive (caught) case"
        assert any(not c["expect_caught"] for c in cases), f"{gate}: no negative control"


def test_every_case_has_provenance():
    # The protocol: every case names where it came from (a real catch or synthetic).
    for c in VERIFICATION_CASES:
        assert c.get("provenance"), f"{c['name']}: missing provenance"
