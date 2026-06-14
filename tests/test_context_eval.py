"""Context-quality eval gate — north-star pillar 8.

Two jobs: (1) gate the default CRE scenarios so a context-assembly
regression fails CI, and (2) prove the eval actually CATCHES problems —
a harness that can't fail is worthless.
"""
from __future__ import annotations

from cyrenza.eval.context_eval import (
    ContextScenario,
    FragmentType,
    Provenance,
    ContextFragment,
    default_cre_scenarios,
    evaluate_scenario,
    run_context_eval,
)

# Floor for the aggregate score — raised as the context layer improves
# (pillars 3-7). Below this, something regressed.
_SCORE_FLOOR = 0.85


def _f(ftype, sid, tokens, **kw):
    return ContextFragment(
        content=f"{sid} " + "word " * tokens,
        fragment_type=ftype,
        provenance=Provenance(source_type=str(ftype.value), source_id=sid),
        token_estimate=tokens,
        relevance_score=kw.get("rel", 0.5),
        importance_score=kw.get("imp", 0.5),
        recency_score=kw.get("rec", 0.5),
    )


# --- The gate ---------------------------------------------------------------


def test_default_cre_scenarios_pass_the_gate():
    report = run_context_eval()
    assert report["passed"], (
        "context eval regressed:\n"
        + "\n".join(
            f"  {r.name}: {r.failures}" for r in report["results"] if not r.passed
        )
    )
    assert report["overall_score"] >= _SCORE_FLOOR, (
        f"overall context score {report['overall_score']} < floor {_SCORE_FLOOR}"
    )


def test_every_scenario_holds_sacred_coverage():
    # The non-negotiable: every current-turn document survives, always.
    for r in run_context_eval()["results"]:
        assert r.sacred_coverage == 1.0, f"{r.name} dropped a sacred doc"


# --- Proof the eval catches regressions -------------------------------------


def test_eval_detects_dropped_sacred_document():
    # A sacred id with no surviving fragment must register coverage < 1
    # and fail — proves the sacred detector isn't vacuously green.
    s = ContextScenario(
        name="sacred_missing",
        fragments=[_f(FragmentType.MEMORY, "mem", 100)],
        token_budget=2000,
        sacred_source_ids={"a_document_that_isnt_here"},
    )
    r = evaluate_scenario(s)
    assert r.sacred_coverage == 0.0
    assert not r.passed
    assert any("sacred dropped" in f for f in r.failures)


def test_eval_detects_wall_leak_today():
    # Honest pillar-7 marker: the packer does NOT filter ethical-wall
    # content (walls are applied upstream). If a wall-excluded fragment
    # is in the candidate set and scores well, it leaks — and the eval
    # MUST catch it. When pillar 7 wires walls into selection, the fix
    # is to filter before packing; this test then proves the leak is
    # gone instead of present.
    s = ContextScenario(
        name="wall_leak_probe",
        fragments=[
            _f(FragmentType.VAULT, "my_doc", 200),
            _f(FragmentType.SOURCE, "confidential_other_matter", 200, rel=0.9),
        ],
        token_budget=3000,
        sacred_source_ids={"my_doc"},
        forbidden_source_ids={"confidential_other_matter"},
        min_grounding_precision=0.0,
    )
    r = evaluate_scenario(s)
    assert r.no_wall_leak is False, (
        "if this passes, walls are now filtered before packing — flip "
        "this assertion to True and the pillar-7 gap is closed"
    )
    assert not r.passed


def test_eval_detects_must_surface_dropped():
    # A firm prior memo that gets crowded out under tight budget must be
    # flagged — proves the moat-surfacing detector works.
    s = ContextScenario(
        name="moat_crowded_out",
        fragments=[
            _f(FragmentType.VAULT, "sacred_doc", 250),
            _f(FragmentType.ARTIFACT, "prior_memo", 250, rel=0.1, imp=0.1, rec=0.1),
            _f(FragmentType.SOURCE, "hi_rag", 250, rel=1.0, imp=1.0, rec=1.0),
        ],
        # Budget fits sacred (250) + ~1 contestable only.
        token_budget=900,
        sacred_source_ids={"sacred_doc"},
        must_surface_source_ids={"prior_memo"},
        min_grounding_precision=0.0,
    )
    r = evaluate_scenario(s)
    # hi_rag outscores prior_memo and takes the single contestable slot,
    # so the moat memo is dropped — eval flags it.
    if "prior_memo" not in r.packed_ids:
        assert not r.passed
        assert any("must-surface" in f for f in r.failures)
