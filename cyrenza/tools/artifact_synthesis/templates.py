"""Section templates per artifact type — YAML-driven registry.

Each template is a sequence of SectionSpec entries describing:
  * the canonical heading the model must use (the quality gate regex-matches on this)
  * a minimum word count for the section (soft guidance in the prompt)
  * whether the section is required (hard — quality gate rejects if missing)
  * the optional ``inputs`` a section needs (data the agent should gather)

Templates are organized by artifact_type alone. Domain flavor is applied
separately via prompts.py — this keeps the structural skeleton stable and
lets us tune domain-specific *content* without touching the section list.

Stage 1 refactor (Phase 7)
---------------------------
Templates and their per-type guidance live in YAML files under
``template_specs/`` — one file per artifact_type. Adding a new artifact
type is a single-file change: drop ``foo_bar.yaml`` in ``template_specs/``
and the registry picks it up at import time. The tool schema and quality
gate consume ``all_artifact_types()`` so no other file needs updating.

Document-engine upgrade (DE Phase 1, 2026-06-07)
------------------------------------------------
A YAML may now carry a *blueprint* layer beyond its section list — the
fields that turn a generic section skeleton into a recognisable NAMED
document:

  * ``aliases`` — alternate names that resolve to this type. Resolution is
    now ALIAS-AWARE and formatting-insensitive: ``"Form 10-K"``, ``"10-K"``,
    ``"10k"`` and ``"form_10k"`` all resolve to the same id, and even
    without explicit aliases ``"credit memo"`` resolves to ``credit_memo``
    (the pre-upgrade exact-string match silently degraded such near-misses
    to a generic report).
  * ``document_dna`` — the voice / conventions / standards specific to THAT
    document (injected into the synthesis prompt by prompts.py).
  * ``required_inputs`` — the checklist of data the agent should gather
    before synthesis (drives contextual grounding).
  * ``vertical`` / ``sub_domain`` / ``region`` — catalog metadata.

All blueprint fields are OPTIONAL; the 295 pre-upgrade specs load unchanged.

The generic fallback is now LOUD: when a requested type resolves to nothing
and degrades to the generic ``report`` skeleton, a metric ticks so silent
genericness is observable (``is_generic_fallback()`` exposes the same signal
to callers that want to surface a banner).

Runtime shape is unchanged from the previous tuple-based registry:
  * ``TEMPLATES: dict[str, tuple[SectionSpec, ...]]`` — same as before.
  * ``resolve_template``, ``required_headings``, ``template_min_words`` —
    unchanged signatures; all existing callers keep working.

New helpers:
  * ``type_guidance(artifact_type)`` — per-type guidance string.
  * ``all_artifact_types()`` — list of registered ids.
  * ``resolve_artifact_type(name)`` — raw string → canonical id (or "").
  * ``is_generic_fallback(name)`` — would this degrade to generic report?
  * ``doc_meta(name)`` — the DocMeta blueprint for a type (or None).
"""

from __future__ import annotations

import re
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
    inputs: tuple[str, ...] = ()  # Data this section needs (optional, DE P1)


@dataclass(frozen=True)
class DocMeta:
    """Document-level blueprint metadata — the layer that turns a generic
    section skeleton into a named document. Every field is optional so the
    pre-upgrade specs carry an empty DocMeta."""

    artifact_type: str = ""
    name: str = ""
    aliases: tuple[str, ...] = ()
    document_dna: str = ""
    required_inputs: tuple[str, ...] = ()
    vertical: str = ""
    sub_domain: str = ""
    region: str = ""


# ---------------------------------------------------------------------------
# Normalisation — collapse a type string to a comparable key so formatting
# variants ("Form 10-K" / "10-K" / "form_10k") all match the same family.
# ---------------------------------------------------------------------------


def _normalize(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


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
    raw_inputs = src.get("inputs") or []
    inputs = (
        tuple(str(x).strip() for x in raw_inputs if str(x).strip())
        if isinstance(raw_inputs, list)
        else ()
    )
    return SectionSpec(
        heading=str(src["heading"]),
        min_words=int(src["min_words"]),
        required=bool(src.get("required", True)),
        guidance=str(src.get("guidance", "")).strip(),
        inputs=inputs,
    )


def _strlist(raw: dict[str, Any], key: str) -> tuple[str, ...]:
    v = raw.get(key) or []
    if not isinstance(v, list):
        return ()
    return tuple(str(x).strip() for x in v if str(x).strip())


def _parse_doc_meta(art_id: str, name: str, raw: dict[str, Any]) -> DocMeta:
    return DocMeta(
        artifact_type=art_id,
        name=name,
        aliases=_strlist(raw, "aliases"),
        document_dna=str(raw.get("document_dna", "")).strip(),
        required_inputs=_strlist(raw, "required_inputs"),
        vertical=str(raw.get("vertical", "")).strip(),
        sub_domain=str(raw.get("sub_domain", "")).strip(),
        region=str(raw.get("region", "")).strip(),
    )


def _load_one(
    path: Path,
) -> tuple[str, tuple[SectionSpec, ...], str, DocMeta]:
    """Return (artifact_type_id, sections_tuple, type_guidance, doc_meta)."""
    raw = yaml.safe_load(path.read_text())
    if not isinstance(raw, dict):
        raise ValueError(f"{path.name}: top-level must be a mapping")
    if "id" not in raw or "sections" not in raw:
        raise ValueError(f"{path.name}: must define 'id' and 'sections'")
    sections_raw = raw["sections"]
    if not isinstance(sections_raw, list) or not sections_raw:
        raise ValueError(f"{path.name}: 'sections' must be a non-empty list")
    art_id = str(raw["id"])
    sections = tuple(_parse_section(s, path.name) for s in sections_raw)
    guidance = str(raw.get("guidance", "")).strip()
    meta = _parse_doc_meta(art_id, str(raw.get("name", art_id)), raw)
    return art_id, sections, guidance, meta


@lru_cache(maxsize=1)
def _load_registry() -> tuple[
    dict[str, tuple[SectionSpec, ...]],
    dict[str, str],
    dict[str, DocMeta],
    dict[str, str],
]:
    """Load every YAML under template_specs/. Cached for process lifetime.

    Returns (templates, type_guidance, doc_meta, alias_index) where
    alias_index maps a normalised key → canonical id (built from each
    spec's id + its declared aliases).
    """
    if not _SPECS_DIR.is_dir():
        raise FileNotFoundError(
            f"template_specs/ directory missing at {_SPECS_DIR}"
        )
    templates: dict[str, tuple[SectionSpec, ...]] = {}
    guidance: dict[str, str] = {}
    doc_meta: dict[str, DocMeta] = {}
    alias_index: dict[str, str] = {}
    for path in sorted(_SPECS_DIR.glob("*.yaml")):
        art_id, sections, g, meta = _load_one(path)
        if art_id in templates:
            raise ValueError(
                f"duplicate artifact_type id {art_id!r} "
                f"(redefined in {path.name})"
            )
        templates[art_id] = sections
        if g:
            guidance[art_id] = g
        doc_meta[art_id] = meta
        # Alias index: the id itself + declared aliases, normalised. First
        # writer wins so an explicit id is never shadowed by another spec's
        # alias.
        for key in (art_id, *meta.aliases):
            nk = _normalize(key)
            if nk:
                alias_index.setdefault(nk, art_id)
    # Sanity — the fallback type must exist.
    if "report" not in templates:
        raise ValueError("template_specs/report.yaml is missing")
    return templates, guidance, doc_meta, alias_index


# ---------------------------------------------------------------------------
# Public API — preserves the pre-Stage-1 surface.
# ---------------------------------------------------------------------------


# Eagerly materialise on import. The eager dict matches the original
# module's public ``TEMPLATES`` attribute so tests and callers that
# import it directly keep working without a shim.
TEMPLATES, _TYPE_GUIDANCE, _DOC_META, _ALIAS_INDEX = _load_registry()


def resolve_artifact_type(artifact_type: str) -> str:
    """Resolve a raw type string to a canonical registered id.

    Exact id match first, then a normalised-alias match (so "Form 10-K",
    "10-K", "credit memo" resolve). Returns "" when nothing matches — the
    caller decides whether to fall back to the generic report.
    """
    if not artifact_type:
        return ""
    key = artifact_type.lower()
    if key in TEMPLATES:
        return key
    return _ALIAS_INDEX.get(_normalize(artifact_type), "")


def is_generic_fallback(artifact_type: str) -> bool:
    """True when the type does NOT resolve to a named template — i.e. it
    would degrade to the generic ``report`` skeleton."""
    return resolve_artifact_type(artifact_type) == ""


def _record_generic_fallback(requested: str) -> None:
    """Best-effort metric tick when a request degrades to generic report.
    Import lazily to avoid an import cycle at registry-load time."""
    try:
        from cyrenza.observability.metrics import (
            record_artifact_generic_fallback,
        )

        record_artifact_generic_fallback(requested or "(empty)")
    # rationale: metric tick is best-effort; never block template resolution
    except Exception:
        pass


def resolve_template(artifact_type: str) -> tuple[SectionSpec, ...]:
    """Return the section template for a type; fall back to generic REPORT.

    Now alias-aware (so "Form 10-K" / "credit memo" resolve instead of
    silently degrading), and the generic fallback is LOUD — it ticks
    ``cyrenza_artifact_generic_fallback_total`` so degradation to a generic
    report is observable rather than invisible.
    """
    canonical = resolve_artifact_type(artifact_type)
    if canonical:
        return TEMPLATES[canonical]
    _record_generic_fallback(artifact_type or "")
    return TEMPLATES[ArtifactType.REPORT]


def doc_meta(artifact_type: str) -> DocMeta | None:
    """Return the DocMeta blueprint for a type (alias-resolved), or None."""
    canonical = resolve_artifact_type(artifact_type)
    return _DOC_META.get(canonical) if canonical else None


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
    fallbacks). Alias-aware so "Form 10-K" picks up form_10k's guidance.
    """
    canonical = resolve_artifact_type(artifact_type)
    return _TYPE_GUIDANCE.get(canonical, "") if canonical else ""


def all_artifact_types() -> list[str]:
    """Every registered artifact_type id.

    Feeds the create_artifact tool's ``artifact_type`` enum so adding a new
    template YAML is the only step needed for the LLM to know about it.
    """
    return sorted(TEMPLATES.keys())
