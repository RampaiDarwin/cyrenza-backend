"""R3 — per-artifact-type synthesis tier map.

Pre-R3, every artifact was synthesized at ``expert`` (Opus). For
most artifact types Sonnet-grade synthesis is sufficient; the
existing quality-gate retry escalates to a higher tier on failure,
so Sonnet degrades to Opus gracefully when it isn't enough. This
mirrors the R2 pattern for the reviewer.

The pinned list and default are identical to R2 by design — the
high-stakes types that need Opus subtlety for REVIEW also need it
for SYNTHESIS. Drift between the two maps is a warning sign that
we've over-fitted to cost math and forgotten about workload
symmetry.
"""

from __future__ import annotations

import json
from typing import Final

import structlog

logger = structlog.get_logger(__name__)


# Pinned high-stakes types — these keep Opus-tier synthesis because
# the quality cost is worth it. Identical list to the R2 reviewer
# map on purpose; if one list changes, the other typically should
# too.
SYNTHESIS_TIER_BY_TYPE: Final[dict[str, str]] = {
    "cma": "expert",
    "contract": "expert",
    "contract_review": "expert",
    "investment_memo": "expert",
    "due_diligence": "expert",
    "financial_analysis": "expert",
    "legal_memo": "expert",
    # 2026-07-02 (capability-diagnosis quick win): the lender-facing credit
    # memo synthesized at the default advanced tier — the ONE deliverable a
    # bank committee signs must get expert-tier synthesis. Same for the CRE
    # deal-desk flagship types.
    "credit_memo": "expert",
    "cre_investment_memo": "expert",
    "credit_analysis": "expert",
}

DEFAULT_SYNTHESIS_TIER: Final[str] = "advanced"


def _load_override_map() -> dict[str, str]:
    """Parse the ``synthesis_tier_map`` setting (JSON) into an
    override map. Returns an empty dict on any error — the
    module-level default map is then the only source."""
    try:
        from cyrenza.config import get_settings

        raw = (get_settings().synthesis_tier_map or "").strip()
    # rationale: override map parse is best-effort; any failure degrades to the hardcoded default
    except Exception:
        return {}
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        logger.warning(
            "synthesis_tier_map_parse_failed",
            error=str(exc)[:200],
        )
        return {}
    if not isinstance(data, dict):
        return {}
    out: dict[str, str] = {}
    for k, v in data.items():
        if isinstance(k, str) and isinstance(v, str):
            out[k] = v
    return out


def resolve_synthesis_tier(artifact_type: str | None) -> str:
    """Return the synthesis tier for this artifact type.

    Resolution order (ops override → pinned high-stakes → default):

    1. ``synthesis_tier_map`` JSON override (ops retuning without a
       deploy)
    2. ``SYNTHESIS_TIER_BY_TYPE`` pinned high-stakes types
    3. ``DEFAULT_SYNTHESIS_TIER`` (= ``advanced``)

    The kill-switch ``synthesis_tier_override_enabled`` is checked at
    the caller site, NOT here — when the flag is off the caller pins
    to ``expert`` unconditionally.
    """
    if not artifact_type:
        return DEFAULT_SYNTHESIS_TIER
    override = _load_override_map()
    if artifact_type in override:
        return override[artifact_type]
    return SYNTHESIS_TIER_BY_TYPE.get(artifact_type, DEFAULT_SYNTHESIS_TIER)
