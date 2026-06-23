"""Document catalog — Phase 7 Stage 0.

One YAML per industry describes every document type that industry
professionals actually produce, with enough structural detail for the
Stage 2 template authors to write a SectionSpec tuple without further
domain research.

This package exposes a read-only loader (`load_catalog`) and a pydantic
model (`CatalogEntry`). Stage 1 will wire the loader into the template
registry; for Stage 0 we only need the data on disk and a sanity check.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

_CATALOG_DIR = Path(__file__).parent

# Phase 1 CRE refocus (2026-06): the breadth verticals (legal, insurance,
# marketing, consulting, business) were archived to ``catalog/_archived/`` —
# fully reversible, mirroring the agent/workflow shelving. Kept verticals:
#   - commercial_real_estate — the core vertical
#   - finance — the credit-memo adjacency (one live agent; its types are
#     canonical in test_agent_catalog)
#   - residential_real_estate — retained for the Sea Point CMA bellwether,
#     whose ``cma`` type lives here (pare once a CRE bellwether replaces it)
# Any addition here must also be reflected in
# ``scripts/refresh_agents.py::PRIMARY_ARTIFACT_TYPE``.
INDUSTRIES: tuple[str, ...] = (
    "commercial_real_estate",
    "finance",
    "residential_real_estate",
)


@dataclass(frozen=True)
class CatalogEntry:
    """One document type's catalog record.

    Frozen so the registry can be safely shared across requests.
    """

    id: str
    name: str
    industry: str
    status: str          # "existing" | "new"
    default_audience: str
    distinct_shape: str
    typical_sections: tuple[str, ...]
    length_band: str
    sources: tuple[str, ...]
    notes: str = ""


def _parse_entry(industry: str, raw: dict[str, Any]) -> CatalogEntry:
    # NOTE (2026-06-09, Phase 2a): `distinct_shape` was added to the required
    # set but never backfilled into the catalog YAMLs — every entry across all
    # verticals lacked it, so load_catalog() raised repo-wide (a latent bug,
    # not from the Phase 1 shelve). It is now OPTIONAL and falls back to the
    # entry's `notes` field, which already carries the "what makes this doc's
    # shape distinct" content. See docs/runbooks/phase2_cre_spine.md.
    required = (
        "id", "name", "status", "default_audience",
        "typical_sections", "length_band",
    )
    for k in required:
        if k not in raw:
            raise ValueError(
                f"catalog entry in {industry}.yaml missing field: {k!r} "
                f"(entry={raw.get('id', '<unknown>')})"
            )
    sections = raw["typical_sections"]
    if not isinstance(sections, list) or not sections:
        raise ValueError(
            f"{industry}/{raw['id']}: typical_sections must be a non-empty list"
        )
    return CatalogEntry(
        id=str(raw["id"]),
        name=str(raw["name"]),
        industry=industry,
        status=str(raw["status"]),
        default_audience=str(raw["default_audience"]),
        distinct_shape=str(raw.get("distinct_shape") or raw.get("notes", "")).strip(),
        typical_sections=tuple(str(s) for s in sections),
        length_band=str(raw["length_band"]),
        sources=tuple(str(u) for u in raw.get("sources", [])),
        notes=str(raw.get("notes", "")).strip(),
    )


@lru_cache(maxsize=1)
def load_catalog() -> dict[str, CatalogEntry]:
    """Load and validate all 8 industry catalog files.

    Returns a dict keyed on artifact_type id. Cached for process
    lifetime — catalog is immutable at runtime.
    """
    registry: dict[str, CatalogEntry] = {}
    for industry in INDUSTRIES:
        path = _CATALOG_DIR / f"{industry}.yaml"
        if not path.exists():
            raise FileNotFoundError(f"missing catalog file: {path}")
        data = yaml.safe_load(path.read_text())
        if not isinstance(data, dict) or "document_types" not in data:
            raise ValueError(
                f"{path.name}: top-level must be a mapping with "
                f"'document_types'"
            )
        for raw in data["document_types"]:
            entry = _parse_entry(industry, raw)
            if entry.id in registry:
                prior = registry[entry.id]
                raise ValueError(
                    f"duplicate artifact_type id {entry.id!r}: "
                    f"in {prior.industry} and {industry}"
                )
            registry[entry.id] = entry
    return registry


def catalog_summary() -> dict[str, int]:
    """Counts per industry — used in tests and rollout dashboards."""
    reg = load_catalog()
    summary: dict[str, int] = {ind: 0 for ind in INDUSTRIES}
    for entry in reg.values():
        summary[entry.industry] += 1
    summary["_total"] = len(reg)
    summary["_existing"] = sum(1 for e in reg.values() if e.status == "existing")
    summary["_new"] = sum(1 for e in reg.values() if e.status == "new")
    return summary
