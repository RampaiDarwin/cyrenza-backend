"""Verification regression corpus — the compounding-depth moat (#2).

Every fabrication / numeric drift / orphaned citation the verification gates
catch is encoded here as a permanent case. The harness
(``tests/test_verification_regression.py``) re-runs every case in CI and asserts
the gate STILL catches it — so a gate can never silently weaken, and the set of
failure modes Cyrenza is hardened against only grows. A generation-first
competitor never accumulates this, because it never points the model at its own
output and watches it fail; the corpus is the moat that compounds the more deals
we verify.

THE PROTOCOL — when a real fabrication/drift/orphan is caught in the wild (a
bake, a pilot, a demo), add it here as a case with ``provenance`` naming where
it came from. Negative controls (``expect_caught=False``) lock in that the gate
does NOT false-fire on the legitimate near-miss. Keep the corpus honest: every
case must run purely (no live LLM / Weaviate). PROV/FIRM resolution cases that
need real Weaviate live in the ``real_db`` suite, not here.

Each case is a dict:
    name           unique id, ``<gate>:<short-label>``
    gate           "tie_out" | "cross_deliverable" | "orphan"
    expect_caught  True if the gate must flag it; False for a clean control
    provenance     where this case came from (a real catch, or "synthetic")
    ...            gate-specific inputs (see ``run_case``)
"""

from __future__ import annotations

from typing import Any

# ---------------------------------------------------------------------------
# The corpus. Grow it — every real catch becomes a permanent regression guard.
# ---------------------------------------------------------------------------
VERIFICATION_CASES: list[dict[str, Any]] = [
    # --- within-deliverable numeric tie-out (scan_tie_out) -----------------
    {
        "name": "tie_out:dropped_noi",
        "gate": "tie_out",
        "expect_caught": True,
        "provenance": "synthetic — synthesis omits an agent-computed figure",
        "key_metrics": [{"name": "In-place NOI", "value": "R11.6m"}],
        "content": "The memo describes the asset and the market but never states the NOI.",
    },
    {
        "name": "tie_out:drifted_cap_rate",
        "gate": "tie_out",
        "expect_caught": True,
        "provenance": "synthetic — synthesis drifts the cap rate (5.2% -> 5.75%)",
        "key_metrics": [{"name": "Going-in cap", "value": "5.2%"}],
        "content": "On the rent-roll NOI the going-in cap rate is 5.75%.",
    },
    {
        "name": "tie_out:borrower_stated_unsourced",
        "gate": "tie_out",
        "expect_caught": True,
        "provenance": (
            "pattern of a real catch — a borrower-stated figure the agent "
            "computed never lands in the delivered memo body"
        ),
        "key_metrics": [{"name": "DSCR", "value": "1.21x"}],
        "content": "Coverage is adequate at the quoted rate. (no DSCR figure stated)",
    },
    {
        "name": "tie_out:clean_control",
        "gate": "tie_out",
        "expect_caught": False,
        "provenance": "negative control — every figure present (reformatted)",
        "key_metrics": [{"name": "In-place NOI", "value": "R11.6m"},
                        {"name": "Going-in cap", "value": "5.2%"}],
        "content": "NOI of 11,600,000 at a 5.2% going-in cap underpins the value.",
    },
    # --- cross-deliverable tie-out (compare_registers) ---------------------
    {
        "name": "cross_deliverable:noi_divergence_blocking",
        "gate": "cross_deliverable",
        "expect_caught": True,
        "blocking": True,
        "provenance": "synthetic — memo NOI (R12.4m) != rent-roll NOI (R11.6m), same deal",
        "this": [{"name": "In-place NOI", "value": "R12.4m"}],
        "siblings": [("Rent Roll", [{"name": "Net Operating Income", "value": "R11.6m"}])],
    },
    {
        "name": "cross_deliverable:reconciles_control",
        "gate": "cross_deliverable",
        "expect_caught": False,
        "blocking": True,
        "provenance": "negative control — the same NOI across deliverables",
        "this": [{"name": "In-place NOI", "value": "R11.6m"}],
        "siblings": [("Rent Roll", [{"name": "Net Operating Income", "value": "R11.6m"}])],
    },
    # --- orphaned citation marker (scan_orphan_sentinels) ------------------
    {
        "name": "orphan:sentinel_rendered",
        "gate": "orphan",
        "expect_caught": True,
        "provenance": "synthetic — a citation marker rendered as the orphan sentinel",
        "render_format": "md",
    },
    {
        "name": "orphan:clean_control",
        "gate": "orphan",
        "expect_caught": False,
        "provenance": "negative control — clean rendered bytes",
        "render_format": "md",
    },
]


def run_case(case: dict[str, Any]) -> bool:
    """Dispatch a case to its gate; return True if the gate flagged it."""
    gate = case["gate"]
    if gate == "tie_out":
        from cyrenza.tools.artifact_synthesis.tie_out import scan_tie_out
        return bool(scan_tie_out(case["key_metrics"], case["content"]))
    if gate == "cross_deliverable":
        from cyrenza.tools.artifact_synthesis.tie_out import compare_registers, extract_figure_register
        this = extract_figure_register(case["this"])
        siblings = [(t, extract_figure_register(km)) for t, km in case["siblings"]]
        return bool(compare_registers(this, siblings, blocking=case.get("blocking", False)))
    if gate == "orphan":
        from cyrenza.tools._orphan_scan import scan_orphan_sentinels
        from cyrenza.tools.artifact_synthesis.provenance import ORPHAN_SENTINEL
        if case["expect_caught"]:
            body = ("memo body " + ORPHAN_SENTINEL + " more text").encode("utf-8")
        else:
            body = b"a clean rendered memo body with no orphaned markers"
        return bool(scan_orphan_sentinels(body, render_format=case["render_format"]))
    raise ValueError(f"unknown gate in corpus case: {gate!r}")


GATES = {"tie_out", "cross_deliverable", "orphan"}

__all__ = ["VERIFICATION_CASES", "run_case", "GATES"]
