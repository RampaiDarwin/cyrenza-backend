"""Per-tenant template override + house-style resolver — Phase 7 Stage 4.

Lookup order for a template:

    1. TenantTemplateOverrideRow(tenant_id, artifact_type) — if present
       and ``enabled=True``:
         * ``replace_sections=True`` → the override_sections list REPLACES
           the base template verbatim.
         * ``replace_sections=False`` → PATCH the base template:
             - Sections matching an existing heading have their fields
               (min_words, required, guidance, boilerplate) updated.
             - Sections marked ``remove: true`` are dropped.
             - Sections with new headings are appended in override order.
    2. Fall back to ``TEMPLATES[artifact_type]`` — the stock registry.
    3. Fall back to ``TEMPLATES['report']`` — generic last resort.

A separate ``get_house_style()`` resolves the tenant's FirmHouseStyleRow.
Both results are cached for 60s; admin endpoints invalidate on write.

Import surface intentionally minimal — ``resolve_template_for()``,
``get_house_style()``, ``apply_label_aliases()``, and the invalidation
helpers.
"""

from __future__ import annotations

import time
from dataclasses import replace as _dc_replace
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.tools.artifact_synthesis.templates import (
    TEMPLATES,
    SectionSpec,
    resolve_template,
)

logger = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# Cache — same shape as cyrenza.feature_flags (dict + monotonic TTL)
# ---------------------------------------------------------------------------

_CACHE_TTL_SECONDS = 60.0

# Template cache: (tenant_id, artifact_type) → (sections_tuple, inserted_at)
_template_cache: dict[
    tuple[str, str],
    tuple[tuple[SectionSpec, ...], float],
] = {}

# House-style cache: tenant_id → (dict, inserted_at). The dict carries
# serialised FirmHouseStyleRow fields; None values aren't cached — we
# re-query instead (cheap, and simpler invalidation).
_house_style_cache: dict[str, tuple[dict[str, Any], float]] = {}

# Per-type guidance addendum cache: (tenant_id, artifact_type) → (str, ts).
# Captures override_type_guidance + any boilerplate from FirmHouseStyleRow.
_guidance_cache: dict[tuple[str, str], tuple[str, float]] = {}


def _fresh(inserted_at: float) -> bool:
    return (time.monotonic() - inserted_at) < _CACHE_TTL_SECONDS


def invalidate_template_cache(
    *, tenant_id: str | None = None, artifact_type: str | None = None,
) -> int:
    """Drop template + guidance cache entries matching the given scope.

    Same semantics as invalidate_flag_cache: no args = drop everything;
    ``tenant_id`` only = all entries for that tenant; both = only the
    specific (tenant, type) pair.

    Returns the total entries removed across the template + guidance
    caches.
    """
    removed = 0
    for cache in (_template_cache, _guidance_cache):
        if tenant_id is None and artifact_type is None:
            removed += len(cache)
            cache.clear()
            continue
        to_drop = []
        for k in list(cache.keys()):
            k_tenant, k_type = k
            if tenant_id is not None and k_tenant != tenant_id:
                continue
            if artifact_type is not None and k_type != artifact_type:
                continue
            to_drop.append(k)
        for k in to_drop:
            cache.pop(k, None)
        removed += len(to_drop)
    return removed


def invalidate_house_style_cache(*, tenant_id: str | None = None) -> int:
    """Drop house-style cache entries. Also drops guidance-cache entries
    for the same tenant because house style feeds into guidance."""
    if tenant_id is None:
        n = len(_house_style_cache)
        _house_style_cache.clear()
        # Guidance depends on house style; drop too.
        n += invalidate_template_cache()
        return n
    removed = 1 if _house_style_cache.pop(tenant_id, None) is not None else 0
    removed += invalidate_template_cache(tenant_id=tenant_id)
    return removed


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def _base_template(artifact_type: str) -> tuple[SectionSpec, ...]:
    # DE Phase 1 — delegate to the alias-aware, loud-fallback resolver
    # rather than an exact-string dict lookup. This makes the tenant
    # override path resolve "Form 10-K" / "credit memo" the same way the
    # base path does, and ticks the generic-fallback metric on a miss.
    return resolve_template(artifact_type)


def _parse_override_section(src: dict[str, Any]) -> SectionSpec:
    """Coerce an override dict into a SectionSpec. Accepts the same keys
    the YAML loader accepts. Also used by the workflow-pinned template
    path in ``create_artifact`` (Tranche 7)."""
    return SectionSpec(
        heading=str(src["heading"]),
        min_words=int(src.get("min_words", 100)),
        required=bool(src.get("required", True)),
        guidance=str(src.get("guidance", "")).strip(),
    )


# Public alias for the workflow-pin path.
parse_override_section = _parse_override_section


def _merge_patch(
    base: tuple[SectionSpec, ...], patches: list[dict[str, Any]],
) -> tuple[SectionSpec, ...]:
    """Patch policy (replace_sections=False):
      - Section with a `remove: true` flag → drop the matching-heading
        base section.
      - Section with heading matching a base heading → overwrite the
        base SectionSpec's fields with any present in the patch.
      - Section with a new heading → append at end.
    """
    # Build an ordered dict keyed on heading so patches preserve order.
    by_heading: dict[str, SectionSpec] = {s.heading: s for s in base}
    for p in patches:
        heading = str(p.get("heading") or "").strip()
        if not heading:
            continue
        if p.get("remove") is True:
            by_heading.pop(heading, None)
            continue
        if heading in by_heading:
            # Patch existing fields. Missing keys keep base values.
            cur = by_heading[heading]
            by_heading[heading] = _dc_replace(
                cur,
                min_words=int(p["min_words"]) if "min_words" in p else cur.min_words,
                required=bool(p["required"]) if "required" in p else cur.required,
                guidance=(
                    str(p["guidance"]).strip() if "guidance" in p else cur.guidance
                ),
            )
        else:
            by_heading[heading] = _parse_override_section(p)
    return tuple(by_heading.values())


async def resolve_template_for(
    artifact_type: str,
    *,
    tenant_id: str | None,
    db: AsyncSession | None = None,
) -> tuple[SectionSpec, ...]:
    """Return the section template to use for this (tenant, artifact_type).

    * ``tenant_id`` empty or None → base template.
    * ``db`` None → base template (no session to query).
    * Otherwise → resolve via TenantTemplateOverrideRow with caching.
    """
    if not tenant_id or db is None:
        return _base_template(artifact_type)

    cache_key = (tenant_id, artifact_type.lower())
    cached = _template_cache.get(cache_key)
    if cached is not None and _fresh(cached[1]):
        return cached[0]

    resolved = await _resolve_template_db(artifact_type, tenant_id, db)
    _template_cache[cache_key] = (resolved, time.monotonic())
    return resolved


async def _resolve_template_db(
    artifact_type: str, tenant_id: str, db: AsyncSession,
) -> tuple[SectionSpec, ...]:
    try:
        from cyrenza.models import TenantTemplateOverrideRow

        stmt = (
            select(TenantTemplateOverrideRow)
            .where(
                TenantTemplateOverrideRow.tenant_id == tenant_id,
                TenantTemplateOverrideRow.artifact_type == artifact_type.lower(),
                TenantTemplateOverrideRow.enabled.is_(True),
            )
            .limit(1)
        )
        row = (await db.execute(stmt)).scalar_one_or_none()
    # rationale: template resolution best-effort; fall back to base template on any override failure
    except Exception as e:
        logger.debug(
            "template_override_lookup_failed",
            artifact_type=artifact_type, tenant_id=tenant_id, error=str(e),
        )
        return _base_template(artifact_type)

    base = _base_template(artifact_type)
    if row is None or row.override_sections is None:
        # No structural override — just the base.
        return base

    try:
        if row.replace_sections:
            return tuple(
                _parse_override_section(s) for s in row.override_sections
            )
        return _merge_patch(base, list(row.override_sections))
    # rationale: template resolution best-effort; fall back to base template on any override failure
    except Exception as e:
        logger.warning(
            "template_override_parse_failed",
            artifact_type=artifact_type, tenant_id=tenant_id, error=str(e),
        )
        return base


async def get_house_style(
    *, tenant_id: str | None, db: AsyncSession | None = None,
) -> dict[str, Any] | None:
    """Return the tenant's FirmHouseStyleRow as a dict, or None if unset.

    Fields returned:
      - drafting_conventions: dict
      - boilerplate_disclaimers: dict[artifact_type → str]
      - section_label_aliases: dict[original_heading → display_label]
      - preferred_heading_depth: int
      - preferred_voice: str
    """
    if not tenant_id or db is None:
        return None

    cached = _house_style_cache.get(tenant_id)
    if cached is not None and _fresh(cached[1]):
        return cached[0]

    try:
        from cyrenza.models import FirmHouseStyleRow

        stmt = (
            select(FirmHouseStyleRow)
            .where(FirmHouseStyleRow.tenant_id == tenant_id)
            .limit(1)
        )
        row = (await db.execute(stmt)).scalar_one_or_none()
    # rationale: template resolution best-effort; fall back to base template on any override failure
    except Exception as e:
        logger.debug(
            "house_style_lookup_failed",
            tenant_id=tenant_id, error=str(e),
        )
        return None

    if row is None:
        return None

    payload = {
        "drafting_conventions": dict(row.drafting_conventions or {}),
        "boilerplate_disclaimers": dict(row.boilerplate_disclaimers or {}),
        "section_label_aliases": dict(row.section_label_aliases or {}),
        "preferred_heading_depth": int(row.preferred_heading_depth or 3),
        "preferred_voice": str(row.preferred_voice or "third_person_formal"),
        # 2026-05 Tier 2 / workstream 2: surface preferred_positions
        # to the system-prompt assembler so the firm's standing stances
        # ("we hold indemnity at 1× for SaaS deals") shape every output,
        # not just synthesis. Each entry is {topic, position, rationale}.
        "preferred_positions": list(row.preferred_positions or []),
    }
    _house_style_cache[tenant_id] = (payload, time.monotonic())
    return payload


async def resolve_type_guidance_for(
    artifact_type: str,
    base_guidance: str,
    *,
    tenant_id: str | None,
    db: AsyncSession | None = None,
) -> str:
    """Return the per-type synthesis guidance, extended by any tenant
    override + house-style boilerplate.

    Precedence:
      base_guidance
      + TenantTemplateOverrideRow.override_type_guidance (appended)
      + FirmHouseStyleRow.boilerplate_disclaimers[artifact_type]
        (appended with a "BOILERPLATE (must appear verbatim): ..."
        prefix so the synthesis prompt is unambiguous).

    Cached per (tenant, artifact_type). Empty tenant → base unchanged.
    """
    if not tenant_id or db is None:
        return base_guidance

    cache_key = (tenant_id, artifact_type.lower())
    cached = _guidance_cache.get(cache_key)
    if cached is not None and _fresh(cached[1]):
        return cached[0]

    extras: list[str] = [base_guidance.strip()] if base_guidance else []

    # Per-type override addendum.
    try:
        from cyrenza.models import TenantTemplateOverrideRow

        stmt = (
            select(TenantTemplateOverrideRow)
            .where(
                TenantTemplateOverrideRow.tenant_id == tenant_id,
                TenantTemplateOverrideRow.artifact_type == artifact_type.lower(),
                TenantTemplateOverrideRow.enabled.is_(True),
            )
            .limit(1)
        )
        row = (await db.execute(stmt)).scalar_one_or_none()
    # rationale: template resolution best-effort; fall back to base template on any override failure
    except Exception:
        row = None

    if row is not None and row.override_type_guidance:
        extras.append(f"HOUSE GUIDANCE: {row.override_type_guidance.strip()}")

    # House-style boilerplate.
    hs = await get_house_style(tenant_id=tenant_id, db=db)
    if hs:
        b = hs.get("boilerplate_disclaimers", {}).get(artifact_type.lower(), "")
        if b.strip():
            extras.append(
                "BOILERPLATE (must appear verbatim in the rendered "
                f"document): {b.strip()}"
            )

    merged = "\n\n".join(e for e in extras if e)
    _guidance_cache[cache_key] = (merged, time.monotonic())
    return merged


def apply_label_aliases(
    sections: list[dict[str, Any]] | list[Any],
    house_style: dict[str, Any] | None,
) -> list[Any]:
    """Rename each section's heading per the tenant's
    ``section_label_aliases`` map, if any. Pure function — returns a new
    list; inputs untouched. Called AFTER the quality gate passes so base
    headings are used for gate checks but user-facing output carries
    the firm's label.

    Accepts either a list of plain dicts (``{heading, body, ...}``) or a
    list of ``SynthesizedSection`` dataclasses (via attribute access).
    """
    if not house_style:
        return list(sections)
    aliases: dict[str, str] = dict(house_style.get("section_label_aliases") or {})
    if not aliases:
        return list(sections)

    def _rename(heading: str) -> str:
        return aliases.get(heading, heading)

    out: list[Any] = []
    for sec in sections:
        if isinstance(sec, dict):
            clone = dict(sec)
            if "heading" in clone:
                clone["heading"] = _rename(str(clone["heading"]))
            out.append(clone)
        else:
            # Dataclass-like — use dataclasses.replace when possible.
            try:
                out.append(_dc_replace(sec, heading=_rename(sec.heading)))
            # rationale: template resolution best-effort; fall back to base template on any override failure
            except Exception:
                out.append(sec)
    return out
