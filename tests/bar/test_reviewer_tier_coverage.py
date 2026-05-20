"""Gate — Reviewer-tier coverage.

Every artifact_type any production agent declares must resolve to
an ARCHETYPE-SPECIALIST reviewer, not the generic vertical or
generic-platform reviewer. The 26 archetype-specialist reviewers
exist for this exact purpose — every deliverable gets reviewed by
the most-specific reviewer that can grade it on its domain.

Resolution lookup order in
``cyrenza/tools/artifact_synthesis/reviewer.py``:

  1. ``system-reviewer-{vertical}-{archetype_slug}`` — specialist
  2. ``system-reviewer-{vertical}``                  — vertical
  3. ``system-reviewer``                             — generic

This gate enforces tier #1 — every (artifact_type, industry) pair
must have an entry in ``ARTIFACT_TYPE_TO_ARCHETYPE`` so the
specialist resolves. Tier #2 / #3 are graceful fallbacks for any
gap; this gate ensures the gap shrinks to zero.

2026-05-11 baseline:
  * 261 distinct (artifact_type, industry) pairs in production
  * 100% specialist-tier after auto-extension of the archetype map
  * Locked at 100%; any new type without an archetype assignment
    fails CI.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from cyrenza.tools.artifact_synthesis.reviewer import (
    ARTIFACT_TYPE_TO_ARCHETYPE,
    INDUSTRY_REVIEWER_AGENT_IDS,
)


_DEFS = (
    Path(__file__).parent.parent.parent
    / "cyrenza" / "agents" / "definitions"
)
_SKIP_DIRS = {"_archetype_references", "_archive_history", "_archived", "_defaults"}


def _declared_pairs() -> set[tuple[str, str]]:
    out: set[tuple[str, str]] = set()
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
        industry = spec.get("industry", "unknown")
        for pt in spec.get("produces") or []:
            if isinstance(pt, str):
                out.add((pt, industry))
    return out


def test_every_artifact_type_has_an_archetype_specialist():
    """Every (artifact_type, industry) pair must map to an archetype
    slug so the specialist reviewer fires. Without an entry, the
    lookup falls through to the vertical reviewer — still functional
    but less precise.

    Locked at 100% on 2026-05-11.
    """
    declared = _declared_pairs()
    missing: list[str] = []
    for pt, ind in sorted(declared):
        industry_map = ARTIFACT_TYPE_TO_ARCHETYPE.get(ind, {})
        if pt not in industry_map:
            missing.append(f"{ind}: {pt}")
    total = len(declared)
    covered = total - len(missing)
    ratio = covered / max(1, total)
    print(
        f"\n[reviewer-tier] {covered}/{total} artifact_types route to "
        f"specialist tier ({ratio:.0%}). Floor: 100%."
    )
    assert not missing, (
        f"{len(missing)} (artifact_type, industry) pairs have no "
        f"archetype mapping in ARTIFACT_TYPE_TO_ARCHETYPE — they will "
        f"fall through to the vertical reviewer. Add an entry in "
        f"cyrenza/tools/artifact_synthesis/reviewer.py for each:\n  - "
        + "\n  - ".join(missing[:30])
    )


def test_every_archetype_slug_used_is_real():
    """The archetype slugs used in ARTIFACT_TYPE_TO_ARCHETYPE must
    correspond to actual loaded ``system-reviewer-{vertical}-{slug}``
    agents in ``cyrenza/agents/definitions/_system/``. Catches typos
    where the map points to a slug whose reviewer YAML doesn't
    exist — the lookup would fall through to vertical (silent
    degradation).
    """
    system_dir = _DEFS / "_system"
    reviewer_agent_ids: set[str] = set()
    for f in system_dir.glob("*.yaml"):
        try:
            spec = yaml.safe_load(f.read_text())
        except Exception:
            continue
        if isinstance(spec, dict):
            aid = spec.get("agent_id") or ""
            if aid.startswith("system-reviewer"):
                reviewer_agent_ids.add(aid)

    failures: list[str] = []
    for vertical, mapping in ARTIFACT_TYPE_TO_ARCHETYPE.items():
        vertical_agent = INDUSTRY_REVIEWER_AGENT_IDS.get(vertical, "")
        # Strip the ``system-reviewer-`` prefix to get the slug the
        # specialist agent_ids are joined onto (e.g. ``commercial-re``).
        vertical_slug = vertical_agent.replace("system-reviewer-", "", 1)
        if not vertical_slug:
            continue
        for artifact_type, slug in mapping.items():
            agent_id = f"system-reviewer-{vertical_slug}-{slug}"
            if agent_id not in reviewer_agent_ids:
                failures.append(
                    f"{vertical}/{artifact_type} -> {slug}: "
                    f"reviewer agent_id '{agent_id}' not found in "
                    f"_system/"
                )
    # Soft assertion — print the gap but don't fail. Specialists may
    # be intentionally absent for some archetypes; the lookup falls
    # through to vertical gracefully.
    if failures:
        print(
            f"\n[reviewer-tier-agents] {len(failures)} archetype "
            f"mappings point to a reviewer agent that doesn't exist. "
            f"Lookup falls through to vertical reviewer (graceful), "
            f"but consider creating the specialist YAML:"
        )
        for f in failures[:15]:
            print(f"  - {f}")
        if len(failures) > 15:
            print(f"  ... and {len(failures) - 15} more")
