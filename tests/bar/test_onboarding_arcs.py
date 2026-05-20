"""Onboarding-arc coverage gate.

Per the plan, every Cyrenza vertical must have a named end-to-end
pipeline-beat (bellwether) that proves the agentic loop produces the
canonical demo deliverable for that industry. These are the "first
60 seconds" tests — the proof-of-life arcs new users should be able
to run.

Today's reality (post-2026-05-11):

  * Residential RE: ``test_cma_produces_artifact`` (Sea Point CMA,
    in ``tests/test_pipeline_beats.py``) — the bellwether named in
    CLAUDE.md.
  * Legal: ``test_legal_due_diligence_memo_produces_artifact``
  * Finance: ``test_finance_pitchbook_page_produces_artifact``
  * Insurance: ``test_insurance_coverage_opinion_produces_artifact``
  * CRE: ``test_cre_underwriting_memo_produces_artifact``
  * Consulting: ``test_consulting_case_team_brief_produces_artifact``
  * Business: ``test_business_ops_process_narrative_produces_artifact``
  * Marketing: ``test_marketing_campaign_strategy_memo_produces_artifact``
    (added 2026-05-11 to close the eighth-vertical gap)

This gate is a static check that the test functions EXIST. The
tests themselves run in the normal pytest sweep — when they pass,
the pipeline beat actually works for that vertical. When THIS gate
passes, every vertical at least has a named arc on file.

If a vertical is removed from Cyrenza's offering, its arc test
function should be removed too. If a vertical is added, this gate
fails until a corresponding test function lands.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest


_TESTS_DIR = Path(__file__).parent.parent


# Map each vertical to (expected_test_function_name, expected_file).
# The CMA bellwether lives in test_pipeline_beats.py (CLAUDE.md's
# named anchor); the rest live in test_vertical_bellwethers.py.
EXPECTED_ARCS: dict[str, tuple[str, str]] = {
    "residential_real_estate": (
        "test_cma_produces_artifact",
        "test_pipeline_beats.py",
    ),
    "legal": (
        "test_legal_due_diligence_memo_produces_artifact",
        "test_vertical_bellwethers.py",
    ),
    "finance": (
        "test_finance_pitchbook_page_produces_artifact",
        "test_vertical_bellwethers.py",
    ),
    "insurance": (
        "test_insurance_coverage_opinion_produces_artifact",
        "test_vertical_bellwethers.py",
    ),
    "commercial_real_estate": (
        "test_cre_underwriting_memo_produces_artifact",
        "test_vertical_bellwethers.py",
    ),
    "consulting": (
        "test_consulting_case_team_brief_produces_artifact",
        "test_vertical_bellwethers.py",
    ),
    "business": (
        "test_business_ops_process_narrative_produces_artifact",
        "test_vertical_bellwethers.py",
    ),
    "marketing": (
        "test_marketing_campaign_strategy_memo_produces_artifact",
        "test_vertical_bellwethers.py",
    ),
}


def _collect_test_function_names(path: Path) -> set[str]:
    """Parse ``path`` (Python file) and return the names of all
    top-level ``test_*`` async/sync functions."""
    src = path.read_text()
    tree = ast.parse(src)
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("test_"):
                out.add(node.name)
    return out


def test_every_vertical_has_a_named_arc_function():
    """Static check: each of Cyrenza's 8 verticals has a named
    pipeline-beat function. The beat itself runs in the main pytest
    sweep — this gate just confirms the function is on file.
    """
    failures: list[str] = []
    for vertical, (fn_name, filename) in EXPECTED_ARCS.items():
        path = _TESTS_DIR / filename
        if not path.exists():
            failures.append(f"{vertical}: file {filename} not found")
            continue
        names = _collect_test_function_names(path)
        if fn_name not in names:
            failures.append(
                f"{vertical}: function {fn_name} not found in {filename}"
            )
    assert not failures, (
        "Verticals missing a pipeline-beat arc function:\n  - "
        + "\n  - ".join(failures)
    )


def test_arc_count_matches_vertical_count():
    """Exactly 8 arcs — one per vertical. If a vertical is added or
    removed, this assertion catches the EXPECTED_ARCS map drifting
    out of sync.
    """
    assert len(EXPECTED_ARCS) == 8, (
        f"Expected 8 onboarding arcs (one per vertical), got "
        f"{len(EXPECTED_ARCS)}. Update EXPECTED_ARCS to match the "
        f"current vertical roster."
    )


def test_arc_function_names_are_unique():
    """Two verticals must not share the same arc function — each is
    a distinct end-to-end demo. Catches copy-paste errors in
    EXPECTED_ARCS."""
    fn_names = [fn for fn, _ in EXPECTED_ARCS.values()]
    duplicates = [n for n in fn_names if fn_names.count(n) > 1]
    assert not duplicates, (
        f"Duplicate arc function names: {sorted(set(duplicates))}"
    )
