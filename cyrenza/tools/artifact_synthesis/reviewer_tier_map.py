"""R2 — per-artifact-type reviewer tier map.

Pre-R2, every artifact was reviewed at ``expert`` (Opus) regardless
of stakes. For most artifact types Sonnet-grade review is sufficient;
Opus pays for subtlety we don't need on memos and summaries.

The map below pins a small set of high-stakes artifact types to
``expert`` (Opus) and defaults everything else to ``advanced``
(Sonnet). Unknown types fall back to ``advanced`` — the safe floor
(cheaper, still a high-quality reviewer). New types must be
explicitly added to the pin list; defaulting to expert would put the
cost back where R2 removed it.

The map can be overridden at runtime via the ``reviewer_tier_map``
setting (JSON), which ops can patch without a deploy if a specific
artifact type regresses under Sonnet review.
"""

from __future__ import annotations

import json
from typing import Final

import structlog

logger = structlog.get_logger(__name__)


# Pinned high-stakes types — these keep Opus-tier review because the
# subtlety cost is worth it. Everything else defaults to ``advanced``.
REVIEWER_TIER_BY_TYPE: Final[dict[str, str]] = {
    "cma": "expert",
    "contract": "expert",
    "contract_review": "expert",
    "investment_memo": "expert",
    "due_diligence": "expert",
    "financial_analysis": "expert",
    "legal_memo": "expert",
    # 2026-07-02 — in lockstep with the R3 synthesis pins (the symmetry gate
    # enforces it): the deliverables a bank committee / IC signs get expert
    # review as well as expert synthesis.
    "credit_memo": "expert",
    "cre_investment_memo": "expert",
    "credit_analysis": "expert",
}

DEFAULT_REVIEWER_TIER: Final[str] = "advanced"


def _load_override_map() -> dict[str, str]:
    """Parse the ``reviewer_tier_map`` setting (JSON) into an override
    map. Returns an empty dict on any error — the module-level default
    map is then the only source."""
    try:
        from cyrenza.config import get_settings

        raw = (get_settings().reviewer_tier_map or "").strip()
    # rationale: override map parse is best-effort; any failure degrades to the hardcoded default
    except Exception:
        return {}
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        logger.warning(
            "reviewer_tier_map_parse_failed",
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


def resolve_reviewer_tier(artifact_type: str | None) -> str:
    """Return the reviewer tier for this artifact type.

    Resolution order (ops override → pinned high-stakes → default):

    1. ``reviewer_tier_map`` JSON override (ops retuning without a deploy)
    2. ``REVIEWER_TIER_BY_TYPE`` pinned high-stakes types
    3. ``DEFAULT_REVIEWER_TIER`` (= ``advanced``)

    The kill-switch ``reviewer_tier_override_enabled`` is checked at
    the caller site (``reviewer._call_reviewer``), NOT here — this
    function always returns a tier. When the kill-switch is off the
    caller pins to ``expert`` unconditionally.
    """
    if not artifact_type:
        return DEFAULT_REVIEWER_TIER
    override = _load_override_map()
    if artifact_type in override:
        return override[artifact_type]
    return REVIEWER_TIER_BY_TYPE.get(artifact_type, DEFAULT_REVIEWER_TIER)
