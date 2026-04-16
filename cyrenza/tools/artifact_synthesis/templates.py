"""Section templates per artifact type — YAML-driven registry.

Each template is a sequence of SectionSpec entries describing:
  * the canonical heading the model must use (the quality gate regex-matches on this)
  * a minimum word count for the section (soft guidance in the prompt)
  * whether the section is required (hard — quality gate rejects if missing)

Templates are organized by artifact_type alone. Domain flavor is applied
separately via prompts.py — this keeps the structural skeleton stable and
lets us tune domain-specific *content* without touching the section list.

Stage 1 refactor (Phase 7)
---------------------------
Templates and their per-type guidance now live in YAML files under
``template_specs/`` — one file per artifact_type. Adding a new artifact
type is a single-file change: drop ``foo_bar.yaml`` in ``template_specs/``
and the registry picks it up at import time. The tool schema and quality
gate consume ``all_artifact_types()`` so no other file needs updating.

Runtime shape is unchanged from the previous tuple-based registry:
  * ``TEMPLATES: dict[str, tuple[SectionSpec, ...]]`` — same as before.
  * ``resolve_template``, ``required_headings``, ``template_min_words`` —
    unchanged signatures; all existing callers keep working.

New helpers:
  * ``type_guidance(artifact_type)`` — per-type guidance string (used by
    prompts.py, replaces the old inline ``TYPE_GUIDANCE`` dict).
  * ``all_artifact_types()`` — list of registered ids (used by Stage 7
    to auto-derive the create_artifact tool's ``artifact_type`` enum).
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from cyrenza.tools.artifact_synthesis.spec import ArtifactType

_SPECS_DIR = Path(__file__).parent / "template_specs"


@dataclass(frozen=True)
class SectionSpec:
    heading: str
    min_words: int = 100
    required: bool = True
    guidance: str = ""  # One-line hint shown in the prompt to steer content


# ---------------------------------------------------------------------------
# YAML loader
# ---------------------------------------------------------------------------


def _parse_section(src: dict[str, Any], file_name: str) -> SectionSpec:
    if "heading" not in src:
        raise ValueError(f"{file_name}: section missing 'heading'")
    if "min_words" not in src:
        raise ValueError(
            f"{file_name}: section {src['heading']!r} missing 'min_words'"
        )
    return SectionSpec(
        heading=str(src["heading"]),
        min_words=int(src["min_words"]),
        required=bool(src.get("required", True)),
        guidance=str(src.get("guidance", "")).strip(),
    )


def _load_one(path: Path) -> tuple[str, tuple[SectionSpec, ...], str]:
    """Return (artifact_type_id, sections_tuple, type_guidance)."""
    raw = yaml.safe_load(path.read_text())
    if not isinstance(raw, dict):
        raise ValueError(f"{path.name}: top-level must be a mapping")
    if "id" not in raw or "sections" not in raw:
        raise ValueError(
            f"{path.name}: must define 'id' and 'sections'"
        )
    sections_raw = raw["sections"]
    if not isinstance(sections_raw, list) or not sections_raw:
        raise ValueError(f"{path.name}: 'sections' must be a non-empty list")
    sections = tuple(_parse_section(s, path.name) for s in sections_raw)
    return (
        str(raw["id"]),
        sections,
        str(raw.get("guidance", "")).strip(),
    )


@lru_cache(maxsize=1)
def _load_registry() -> tuple[
    dict[str, tuple[SectionSpec, ...]], dict[str, str]
]:
    """Load every YAML under template_specs/. Cached for process lifetime."""
    if not _SPECS_DIR.is_dir():
        raise FileNotFoundError(
            f"template_specs/ directory missing at {_SPECS_DIR}"
        )
    templates: dict[str, tuple[SectionSpec, ...]] = {}
    guidance: dict[str, str] = {}
    for path in sorted(_SPECS_DIR.glob("*.yaml")):
        art_id, sections, g = _load_one(path)
        if art_id in templates:
            raise ValueError(
                f"duplicate artifact_type id {art_id!r} "
                f"(redefined in {path.name})"
            )
        templates[art_id] = sections
        if g:
            guidance[art_id] = g
    # Sanity — the fallback type must exist.
    if "report" not in templates:
        raise ValueError("template_specs/report.yaml is missing")
    return templates, guidance


# ---------------------------------------------------------------------------
# Public API — preserves the pre-Stage-1 surface.
# ---------------------------------------------------------------------------


# Eagerly materialise on import. The eager dict matches the original
# module's public ``TEMPLATES`` attribute so tests and callers that
# import it directly keep working without a shim.
TEMPLATES, _TYPE_GUIDANCE = _load_registry()


def resolve_template(artifact_type: str) -> tuple[SectionSpec, ...]:
    """Return the section template for a type; fall back to generic REPORT."""
    return TEMPLATES.get(artifact_type.lower(), TEMPLATES[ArtifactType.REPORT])


def required_headings(artifact_type: str) -> list[str]:
    """Headings the quality gate treats as mandatory."""
    return [s.heading for s in resolve_template(artifact_type) if s.required]


def template_min_words(artifact_type: str) -> int:
    """Sum of required section minimums — a floor the artifact must clear."""
    return sum(
        s.min_words for s in resolve_template(artifact_type) if s.required
    )


def type_guidance(artifact_type: str) -> str:
    """Per-type supplementary guidance for the synthesis prompt.

    Empty string for types without bespoke guidance (e.g. the generic
    fallbacks). Used by prompts.py — replaces the old inline TYPE_GUIDANCE
    dict that lived there pre-Stage-1.
    """
    return _TYPE_GUIDANCE.get(artifact_type.lower(), "")


def all_artifact_types() -> list[str]:
    """Every registered artifact_type id.

    Stage 7 will feed this list directly into the create_artifact tool's
    ``artifact_type`` enum so adding a new template YAML is the only step
    needed for the LLM to know about the new type.
    """
    return sorted(TEMPLATES.keys())
