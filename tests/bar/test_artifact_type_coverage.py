"""Gate — Per-artifact-type coverage.

"All deliverables must win" only operationalises if every artifact_type
in the catalog is held to the bar — not just every agent. An agent
might pass the smoke + discipline gates while a SECONDARY artifact
in its ``produces:`` list (the one not exercised by its 5 smoke
prompts) has no coverage.

This gate closes that gap:

  1. Every artifact_type any agent declares in ``produces:`` must
     have a corresponding ``template_spec`` YAML in
     ``cyrenza/tools/artifact_synthesis/template_specs/``. (The
     existing ``test_agent_produces_resolves.py`` covers this — we
     re-assert here so the per-artifact contract is a single
     coherent gate.)

  2. Every artifact_type must have at least one golden-prompt
     fixture (smoke-tagged) that lists it as the
     ``expected_artifact_type``. Without this, the artifact type
     exists in the catalog but never gets EXERCISED end-to-end by
     any test — silent dead-letter.

  3. No generic fallback types (``brief``, ``proposal``, ``memo``,
     ``report``, ``analysis``, ``plan``) appear in any production
     agent's ``produces:`` list. Generic fallbacks flatten the
     domain-specific structure that the artifact synthesis engine
     would otherwise pick from the per-type template_spec.

When you add a new artifact_type to an agent's ``produces:``, this
gate fails until: (a) a template_spec exists for it, and (b) at
least one smoke prompt references it as expected_artifact_type.

The exercise gate (#2) is what makes "all 248 deliverables must
win" measurable — every type has a test that actually runs.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml


_ROOT = Path(__file__).parent.parent.parent
_DEFS = _ROOT / "cyrenza" / "agents" / "definitions"
_TEMPLATES = _ROOT / "cyrenza" / "tools" / "artifact_synthesis" / "template_specs"
_DATASETS = _ROOT / "cyrenza" / "eval" / "datasets"
_SKIP_DIRS = {"_archetype_references", "_archive_history", "_archived", "_defaults"}

# Generic types that should NEVER appear in a production agent's
# produces list. They flatten the domain-specific section structure
# the synthesis engine would otherwise pick from per-type templates.
GENERIC_FALLBACK_TYPES: frozenset[str] = frozenset({
    "report",
    "memo",
    "analysis",
    "brief",
    "plan",
    "proposal",
})


def _iter_production_agents() -> list[dict]:
    out: list[dict] = []
    for p in _DEFS.rglob("*.yaml"):
        if any(part in _SKIP_DIRS for part in p.parts):
            continue
        if "_system" in p.parts:
            continue
        try:
            spec = yaml.safe_load(p.read_text())
        except Exception:
            continue
        if not isinstance(spec, dict):
            continue
        aid = spec.get("agent_id")
        if not aid or aid.startswith("system-reviewer"):
            continue
        out.append(spec)
    return out


def _all_declared_artifact_types() -> set[str]:
    """Union of every artifact_type any production agent declares."""
    out: set[str] = set()
    for spec in _iter_production_agents():
        for pt in spec.get("produces") or []:
            if isinstance(pt, str) and pt.strip():
                out.add(pt.strip())
    return out


def _all_template_spec_types() -> set[str]:
    """Every artifact_type that has a template_spec YAML file."""
    return {p.stem for p in _TEMPLATES.glob("*.yaml")}


def _smoke_prompt_artifact_types() -> set[str]:
    """Every artifact_type referenced as ``expected_artifact_type`` in
    a smoke-tagged dataset prompt."""
    out: set[str] = set()
    for p in _DATASETS.glob("*.yaml"):
        try:
            spec = yaml.safe_load(p.read_text())
        except Exception:
            continue
        if not isinstance(spec, dict):
            continue
        for prompt in spec.get("prompts") or []:
            if not isinstance(prompt, dict):
                continue
            tags = prompt.get("tags") or []
            if "smoke_test" not in tags:
                continue
            t = prompt.get("expected_artifact_type")
            if isinstance(t, str) and t.strip():
                out.add(t.strip())
    return out


def test_every_declared_artifact_type_has_a_template_spec():
    """Mirrors ``test_agent_produces_resolves.py`` from a different
    angle: surface the gap at the per-artifact-type level.
    """
    declared = _all_declared_artifact_types()
    templates = _all_template_spec_types()
    missing = sorted(declared - templates)
    assert not missing, (
        f"{len(missing)} artifact_types are declared by agents but "
        f"have no template_spec YAML:\n  - "
        + "\n  - ".join(missing)
    )


def test_every_declared_artifact_type_is_exercised_by_at_least_one_smoke_prompt():
    """The "must-win all deliverables" gate. Every declared
    artifact_type must have at least one smoke-tagged prompt that
    references it as ``expected_artifact_type`` — otherwise the
    artifact exists in the catalog but never gets end-to-end
    exercise from any agent's golden fixture.

    Starts as a SOFT gate (lenient floor) per the bar pattern;
    tightens monthly as agents' smoke prompts get audited to
    exercise their full produces list, not just the primary.
    """
    declared = _all_declared_artifact_types()
    exercised = _smoke_prompt_artifact_types()
    not_exercised = sorted(declared - exercised)
    coverage_ratio = (len(declared) - len(not_exercised)) / max(1, len(declared))
    print(
        f"\n[artifact-type-coverage] "
        f"{len(declared) - len(not_exercised)}/{len(declared)} "
        f"artifact_types have ≥1 smoke prompt ({coverage_ratio:.0%}). "
        f"Floor: 100%."
    )
    if not_exercised:
        print(f"  {len(not_exercised)} artifact_types not exercised:")
        for t in not_exercised[:15]:
            print(f"    - {t}")
    # Locked at 100% on 2026-05-11 — "all deliverables must win"
    # interpretation. Every declared artifact_type must have ≥1
    # smoke prompt referencing it as expected_artifact_type. New
    # types added to any agent's produces list fail CI until paired
    # with an exercise prompt.
    assert coverage_ratio >= 1.0, (
        f"artifact_type smoke-prompt coverage {coverage_ratio:.0%} "
        f"below floor 100%. Every declared produces entry must be "
        f"referenced by at least one smoke prompt's "
        f"expected_artifact_type. Not exercised: "
        f"{not_exercised[:30]}"
    )


def test_no_agent_declares_a_generic_fallback_type():
    """Generic types (``brief``, ``proposal``, ``memo``, ``report``,
    ``analysis``, ``plan``) flatten the domain-specific section
    structure the synthesis engine would otherwise pick. Agents must
    declare domain-specific types only.
    """
    failures: list[str] = []
    for spec in _iter_production_agents():
        aid = spec.get("agent_id")
        produces = spec.get("produces") or []
        for pt in produces:
            if isinstance(pt, str) and pt in GENERIC_FALLBACK_TYPES:
                failures.append(
                    f"{aid}: declares generic type '{pt}' — replace "
                    f"with a domain-specific type from the template_specs "
                    f"catalog or remove."
                )
    assert not failures, (
        "Agents declaring generic-fallback artifact_types:\n  - "
        + "\n  - ".join(failures)
    )
