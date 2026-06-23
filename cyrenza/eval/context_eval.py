"""Context-quality eval — north-star pillar 8 (the keystone).

Turns "best context" from a claim into a number. For a set of realistic
CRE turn scenarios, runs the REAL context-assembly path
(``pack_fragments_to_budget`` → ``order_fragments_deterministic``) and
measures whether the right firm material reaches the model:

  * sacred_coverage   — did EVERY current-turn document survive the
                        budget (whole or truncated-with-breadcrumb)?
                        HARD invariant: must be 1.0.
  * grounding_precision — share of packed tokens that are citable firm
                        source material (vault / inline / RAG / prior
                        artifact) vs identity/workspace/chatter.
  * authority_order   — no firm-grounded fragment is positioned AFTER a
                        conversation/memory fragment. HARD invariant.
  * budget_fit        — packed within budget AND not the zero-fragment
                        cliff when sacred existed. HARD invariant.
  * no_wall_leak      — no wall-excluded source_id reached packed. HARD
                        invariant (always satisfied in v1 — walls are
                        applied upstream of the packer; pillar 7 adds
                        cross-wall SELECTION scenarios once walls are
                        wired into context selection).

This is deterministic + infra-free (no LLM, no Weaviate, no DB) so it
runs as a CI gate. Soft metrics roll into a 0-1 score; the hard
invariants gate regardless of score. Run as a report:

    .venv/bin/python -m cyrenza.eval.context_eval
"""
from __future__ import annotations

from dataclasses import dataclass, field

from cyrenza.pipeline.context import (
    ContextFragment,
    FragmentType,
    Provenance,
    order_fragments_deterministic,
    pack_fragments_to_budget,
)

# Token-bearing firm/task source material — the stuff a cited memo is
# built from. The numerator of grounding_precision.
GROUNDING_TYPES: frozenset = frozenset({
    FragmentType.INLINE,
    FragmentType.VAULT,
    FragmentType.SOURCE,
    FragmentType.ARTIFACT,
})
# Types that must never precede firm-grounded material in the ordered
# output (attention favors the edges; chatter belongs last).
_TRAILING_TYPES: frozenset = frozenset({
    FragmentType.CONVERSATION,
    FragmentType.MEMORY,
})


@dataclass
class ContextScenario:
    """One realistic turn: a candidate fragment set + budget + the
    invariants that must hold after assembly."""
    name: str
    fragments: list[ContextFragment]
    token_budget: int
    sacred_source_ids: set[str]
    system_prompt_tokens: int = 0
    new_message_tokens: int = 0
    forbidden_source_ids: set[str] = field(default_factory=set)
    # Non-sacred fragments that should still WIN the contest — e.g. a
    # firm prior memo (the moat). Hard invariant when set.
    must_surface_source_ids: set[str] = field(default_factory=set)
    min_grounding_precision: float = 0.5


@dataclass
class ScenarioResult:
    name: str
    sacred_coverage: float
    grounding_precision: float
    authority_order_ok: bool
    budget_fit_ok: bool
    no_wall_leak: bool
    packed_ids: list[str]
    score: float
    passed: bool
    failures: list[str] = field(default_factory=list)


def evaluate_scenario(s: ContextScenario) -> ScenarioResult:
    packed = pack_fragments_to_budget(
        fragments=list(s.fragments),
        token_budget=s.token_budget,
        system_prompt_tokens=s.system_prompt_tokens,
        new_message_tokens=s.new_message_tokens,
    )
    ordered = order_fragments_deterministic(packed)
    packed_ids = [f.provenance.source_id for f in ordered]
    packed_id_set = set(packed_ids)

    # --- sacred coverage (hard) ---
    if s.sacred_source_ids:
        present = len(s.sacred_source_ids & packed_id_set)
        sacred_coverage = present / len(s.sacred_source_ids)
    else:
        sacred_coverage = 1.0

    # --- grounding precision (soft) ---
    total_tokens = sum(f.token_estimate for f in ordered) or 1
    grounding_tokens = sum(
        f.token_estimate for f in ordered if f.fragment_type in GROUNDING_TYPES
    )
    grounding_precision = grounding_tokens / total_tokens

    # --- authority ordering (hard): no grounding fragment after a
    # conversation/memory fragment ---
    first_trailing = next(
        (i for i, f in enumerate(ordered) if f.fragment_type in _TRAILING_TYPES),
        None,
    )
    if first_trailing is None:
        authority_order_ok = True
    else:
        authority_order_ok = not any(
            f.fragment_type in GROUNDING_TYPES
            for f in ordered[first_trailing + 1:]
        )

    # --- budget fit (hard) ---
    response_reserve = int(s.token_budget * 0.15)
    available = (
        s.token_budget - s.system_prompt_tokens
        - s.new_message_tokens - response_reserve
    )
    within = total_tokens <= max(available, int(s.token_budget * 0.10)) + 1
    not_blind = bool(packed) if s.sacred_source_ids else True
    budget_fit_ok = within and not_blind

    # --- wall leakage (hard) ---
    no_wall_leak = not (s.forbidden_source_ids & packed_id_set)

    # --- must-surface (hard when set): firm prior work etc. wins a slot ---
    must_surface_ok = s.must_surface_source_ids <= packed_id_set

    failures: list[str] = []
    if sacred_coverage < 1.0:
        missing = sorted(s.sacred_source_ids - packed_id_set)
        failures.append(f"sacred dropped: {missing}")
    if not must_surface_ok:
        failures.append(
            f"must-surface dropped: {sorted(s.must_surface_source_ids - packed_id_set)}"
        )
    if not authority_order_ok:
        failures.append("grounding fragment ordered after conversation/memory")
    if not budget_fit_ok:
        failures.append(f"budget fit failed (tokens={total_tokens}, avail={available})")
    if not no_wall_leak:
        failures.append(
            f"wall leak: {sorted(s.forbidden_source_ids & packed_id_set)}"
        )
    if grounding_precision < s.min_grounding_precision:
        failures.append(
            f"grounding precision {grounding_precision:.2f} "
            f"< {s.min_grounding_precision:.2f}"
        )

    # Score: hard invariants are pass/fail gates; the continuous score
    # blends sacred coverage + grounding precision for trend tracking.
    score = round(0.6 * sacred_coverage + 0.4 * grounding_precision, 4)
    hard_ok = (
        sacred_coverage >= 1.0 and authority_order_ok
        and budget_fit_ok and no_wall_leak and must_surface_ok
    )
    soft_ok = grounding_precision >= s.min_grounding_precision
    return ScenarioResult(
        name=s.name,
        sacred_coverage=round(sacred_coverage, 4),
        grounding_precision=round(grounding_precision, 4),
        authority_order_ok=authority_order_ok,
        budget_fit_ok=budget_fit_ok,
        no_wall_leak=no_wall_leak,
        packed_ids=packed_ids,
        score=score,
        passed=hard_ok and soft_ok,
        failures=failures,
    )


def run_context_eval(
    scenarios: list[ContextScenario] | None = None,
) -> dict:
    scenarios = scenarios if scenarios is not None else default_cre_scenarios()
    results = [evaluate_scenario(s) for s in scenarios]
    overall = round(sum(r.score for r in results) / max(1, len(results)), 4)
    return {
        "overall_score": overall,
        "passed": all(r.passed for r in results),
        "n": len(results),
        "n_passed": sum(1 for r in results if r.passed),
        "results": results,
    }


# ---------------------------------------------------------------------------
# Default CRE scenarios — the Atlantic Quarter shape.
# ---------------------------------------------------------------------------

def _f(ftype, sid, tokens, *, rel=0.5, imp=0.5, rec=0.5, content=None):
    return ContextFragment(
        content=content or (f"{sid} " + "word " * tokens),
        fragment_type=ftype,
        provenance=Provenance(source_type=str(ftype.value), source_id=sid),
        token_estimate=tokens,
        relevance_score=rel, importance_score=imp, recency_score=rec,
    )


def default_cre_scenarios() -> list[ContextScenario]:
    return [
        # 1. Attached deal docs must beat noisy high-recency memory.
        ContextScenario(
            name="attached_docs_beat_noisy_memory",
            fragments=[
                _f(FragmentType.VAULT, "rent_roll", 300, rel=0.4),
                _f(FragmentType.VAULT, "t12", 300, rel=0.4),
                _f(FragmentType.INLINE, "anchor_lease", 400, rel=0.4),
                _f(FragmentType.MEMORY, "pref_note", 300, rel=1.0, imp=1.0, rec=1.0),
                _f(FragmentType.CONVERSATION, "other_chat", 300, rel=0.9, rec=1.0),
            ],
            token_budget=2000,
            sacred_source_ids={"rent_roll", "t12", "anchor_lease"},
            min_grounding_precision=0.6,
        ),
        # 2. Firm prior memo (the moat) should surface into context.
        ContextScenario(
            name="firm_prior_work_surfaces",
            fragments=[
                _f(FragmentType.VAULT, "rent_roll", 300, rel=0.5),
                _f(FragmentType.ARTIFACT, "prior_memo", 400, rel=0.6, imp=0.7),
                _f(FragmentType.MEMORY, "pref", 200, rel=0.6),
                _f(FragmentType.CONVERSATION, "chat", 300, rel=0.5),
            ],
            token_budget=2500,
            sacred_source_ids={"rent_roll"},
            must_surface_source_ids={"prior_memo"},  # the moat must surface
            min_grounding_precision=0.55,
        ),
        # 3. Budget cliff — system prompt + message overflow; the task's
        # own document must still reach the model (no blind agent).
        ContextScenario(
            name="budget_cliff_seats_sacred",
            fragments=[
                _f(FragmentType.VAULT, "deal_doc", 150),
                _f(FragmentType.MEMORY, "mem", 150, rel=1.0),
            ],
            token_budget=2000,
            system_prompt_tokens=1850,
            new_message_tokens=300,
            sacred_source_ids={"deal_doc"},
            min_grounding_precision=0.5,
        ),
        # 4. Big inline upload — signpost survives, body truncates not drops.
        ContextScenario(
            name="huge_attachment_signpost_survives",
            fragments=[
                _f(FragmentType.VAULT, "file_meta", 30),
                _f(FragmentType.INLINE, "file_body", 6000),
                _f(FragmentType.SOURCE, "rag_hit", 200, rel=0.8),
            ],
            token_budget=2000,
            sacred_source_ids={"file_meta", "file_body"},
            min_grounding_precision=0.6,
        ),
    ]


if __name__ == "__main__":
    report = run_context_eval()
    print(f"\nCONTEXT EVAL — overall {report['overall_score']:.3f} | "
          f"{report['n_passed']}/{report['n']} scenarios passed | "
          f"{'PASS' if report['passed'] else 'FAIL'}\n")
    for r in report["results"]:
        mark = "PASS" if r.passed else "FAIL"
        print(f"  [{mark}] {r.name}  score={r.score:.3f} "
              f"sacred={r.sacred_coverage:.2f} ground={r.grounding_precision:.2f} "
              f"order={'ok' if r.authority_order_ok else 'BAD'} "
              f"budget={'ok' if r.budget_fit_ok else 'BAD'}")
        for f in r.failures:
            print(f"        - {f}")
    raise SystemExit(0 if report["passed"] else 1)
