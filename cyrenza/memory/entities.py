"""Canonical entity-type vocabulary (T-AE Phase 1 P1.1).

Every vertical has a first-class "thing this work is about" — a
matter, a deal, an asset, a claim. The platform models each of
these as an ``entity_type`` that scopes memories + vault files +
RAG queries so work on Matter A doesn't leak into Matter B.

This module is the single source of truth for which entity types
are valid per industry. Both :mod:`cyrenza.memory.store` and
:mod:`cyrenza.vault.acl` import from here. New entity types are
added by appending to a vertical's tuple.

Callers may pass either a canonical string (listed below) or any
string — the validator returns the string unchanged when recognised,
and logs a debug-level warning when an unknown type is used. The
permissive behaviour matches the existing memory-type vocabulary
pattern (``MEMORY_TYPES`` in :mod:`cyrenza.memory.store`).
"""
from __future__ import annotations

import structlog

logger = structlog.get_logger(__name__)


# Canonical entity types per industry. Ordered by frequency of use
# within each vertical so the mapping reads naturally in docs.
#
# Production industries (shipped):
ENTITY_TYPES_BY_INDUSTRY: dict[str, tuple[str, ...]] = {
    "legal": ("matter",),
    "finance": ("deal",),
    "insurance": ("policy", "claim", "treaty"),
    "commercial_real_estate": ("asset",),
    "residential_real_estate": ("listing", "transaction"),
    "consulting": ("engagement",),
    "business": ("workflow",),
    "marketing": ("campaign",),
    # Future vertical 9 (Engineering — ships Q2 2027 per the
    # 7-at-10x plan). Listed here so the validator accepts engineer
    # projects once the vertical is enabled.
    "engineering": ("project",),
}


# Flat set of every valid entity type. Used by the validator for a
# fast "is this a known entity type at all?" check without caring
# about which industry it belongs to (cross-industry callers like
# the vault ACL layer don't need the industry context).
ALL_ENTITY_TYPES: frozenset[str] = frozenset(
    t for types in ENTITY_TYPES_BY_INDUSTRY.values() for t in types
)


def valid_entity_types_for_industry(industry: str | None) -> tuple[str, ...]:
    """Return the entity types valid for a given industry.

    Empty tuple for unknown industries — callers should treat that as
    "this industry doesn't use entity scoping yet" and fall back to
    un-scoped recall.
    """
    if not industry:
        return ()
    return ENTITY_TYPES_BY_INDUSTRY.get(industry.lower(), ())


def is_valid_entity_type(entity_type: str | None) -> bool:
    """True when ``entity_type`` is a recognised canonical type.

    NULL (``None``) is valid — it means "unscoped". The canonical
    absence signal, not an error.
    """
    if entity_type is None:
        return True
    return entity_type in ALL_ENTITY_TYPES


def validate_entity_pair(
    entity_type: str | None,
    entity_id: str | None,
) -> tuple[str | None, str | None]:
    """Normalise and validate an (entity_type, entity_id) pair.

    Rules:

      * Both ``None`` → passes through unchanged (unscoped memory / file).
      * ``entity_type`` given without ``entity_id`` → both cleared with a
        debug-log (incomplete scoping is rejected; it would silently
        fail to filter on recall).
      * ``entity_id`` given without ``entity_type`` → both cleared with a
        debug-log (no filter target possible).
      * Both given → returned as-is. An unknown ``entity_type`` is
        logged but not rejected — the vocabulary is permissive so
        callers can evolve it without breaking production.

    Returns the normalised pair. Callers use it as the source of
    truth for what lands on the DB row.
    """
    if entity_type is None and entity_id is None:
        return None, None
    if entity_type is None or entity_id is None:
        logger.debug(
            "entity_pair_incomplete_cleared",
            entity_type=entity_type,
            entity_id=entity_id,
            hint=(
                "Both entity_type and entity_id must be provided for "
                "scoping to work. Pair cleared."
            ),
        )
        return None, None
    if entity_type not in ALL_ENTITY_TYPES:
        logger.debug(
            "entity_type_unrecognised",
            entity_type=entity_type,
            hint=(
                "Pair stored as-is but won't match any vertical's "
                "canonical recall. Consider adding to "
                "ENTITY_TYPES_BY_INDUSTRY."
            ),
        )
    return entity_type, entity_id
