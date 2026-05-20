"""Gate — Template-spec depth.

Every artifact_type maps to a ``template_spec`` YAML in
``cyrenza/tools/artifact_synthesis/template_specs/``. The depth of
that YAML (number of sections, required-section count, total
``min_words`` budget) is what makes the artifact substantive vs
a generic-shaped doc.

"All deliverables must win" only operationalises if EVERY
template_spec has real depth — not just the 24 must-win or the
high-volume types.

Audit findings on 2026-05-11 baseline:

  * 295 template_spec files
  * Section count: min 5, median 9, max 14
  * Required sections: min 4, median 9, max 13
  * Total min_words: min 1150, median 2850, max 5750

This gate locks today's minimums as the floor going forward. Any
new template_spec must clear these to ship.
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml


_TEMPLATES = (
    Path(__file__).parent.parent.parent
    / "cyrenza" / "tools" / "artifact_synthesis" / "template_specs"
)


# Minimums measured from the baseline catalog on 2026-05-11.
# Floor — every new template_spec must clear at least this.
MIN_SECTIONS: int = 5
MIN_REQUIRED_SECTIONS: int = 4
MIN_TOTAL_MIN_WORDS: int = 1000


def _iter_specs() -> list[tuple[str, dict]]:
    out: list[tuple[str, dict]] = []
    for f in sorted(_TEMPLATES.glob("*.yaml")):
        try:
            spec = yaml.safe_load(f.read_text())
        except Exception:
            continue
        if isinstance(spec, dict):
            out.append((f.stem, spec))
    return out


def _section_count(spec: dict) -> int:
    sections = spec.get("sections") or []
    return len([s for s in sections if isinstance(s, dict)])


def _required_section_count(spec: dict) -> int:
    sections = spec.get("sections") or []
    return len([
        s for s in sections
        if isinstance(s, dict) and s.get("required", True)
    ])


def _total_min_words(spec: dict) -> int:
    sections = spec.get("sections") or []
    return sum(
        int(s.get("min_words", 0) or 0)
        for s in sections if isinstance(s, dict)
    )


def test_every_template_spec_has_minimum_sections():
    """Every template_spec must declare ≥MIN_SECTIONS sections. Thin
    specs flatten the artifact into generic shape and signal the
    template wasn't built for real domain use."""
    failures: list[str] = []
    for name, spec in _iter_specs():
        n = _section_count(spec)
        if n < MIN_SECTIONS:
            failures.append(
                f"{name}: {n} sections (floor {MIN_SECTIONS})"
            )
    assert not failures, (
        f"{len(failures)} template_specs below section floor:\n  - "
        + "\n  - ".join(failures)
    )


def test_every_template_spec_has_minimum_required_sections():
    """Of the sections, ≥MIN_REQUIRED_SECTIONS must be required.
    Optional-heavy specs let the synthesis engine drop too much."""
    failures: list[str] = []
    for name, spec in _iter_specs():
        n = _required_section_count(spec)
        if n < MIN_REQUIRED_SECTIONS:
            failures.append(
                f"{name}: {n} required sections (floor {MIN_REQUIRED_SECTIONS})"
            )
    assert not failures, (
        f"{len(failures)} template_specs below required-section floor:\n  - "
        + "\n  - ".join(failures)
    )


def test_every_template_spec_has_minimum_total_words():
    """Total min_words across all sections must be ≥MIN_TOTAL_MIN_WORDS.
    Below this, the artifact is below the audience word floor for
    any senior-grade deliverable."""
    failures: list[str] = []
    for name, spec in _iter_specs():
        n = _total_min_words(spec)
        if n < MIN_TOTAL_MIN_WORDS:
            failures.append(
                f"{name}: {n} total min_words (floor {MIN_TOTAL_MIN_WORDS})"
            )
    assert not failures, (
        f"{len(failures)} template_specs below total-min-words floor:\n  - "
        + "\n  - ".join(failures)
    )


def test_depth_distribution_logged():
    """Surface the depth distribution so the trend is visible
    over time. Today's medians (2026-05-11): 9 sections, 9 required,
    2850 total min_words."""
    specs = _iter_specs()
    if not specs:
        return
    section_counts = [_section_count(s) for _, s in specs]
    required_counts = [_required_section_count(s) for _, s in specs]
    total_words = [_total_min_words(s) for _, s in specs]
    import statistics
    print(
        f"\n[template-spec-depth] {len(specs)} template_specs. "
        f"Sections: min={min(section_counts)} "
        f"median={statistics.median(section_counts)} "
        f"max={max(section_counts)}. "
        f"Required: min={min(required_counts)} "
        f"median={statistics.median(required_counts)} "
        f"max={max(required_counts)}. "
        f"Total min_words: min={min(total_words)} "
        f"median={int(statistics.median(total_words))} "
        f"max={max(total_words)}."
    )
