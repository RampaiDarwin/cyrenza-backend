"""Firm-knowledge policies + per-tenant settings resolution.

The three knobs (auto-index, retention, discoverability) live on
``tenant_quotas``. This module is the single reader so every other
file in the knowledge package uses the same lookup path.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


# Weaviate ``source_type`` value used to tag firm-generated chunks.
# Tools filter / boost on this tag.
FIRM_GENERATED_SOURCE_TYPE = "firm_generated"

# Canonical quality labels for firm-generated artifacts. Tranche 8
# classifies each artifact by user interaction:
#
# * ``high``   — user never edited; the artifact shipped as produced.
# * ``medium`` — user edited the output (still shipping quality but
#                the edit suggests room for improvement).
# * ``low``    — user rejected / discarded the artifact. Indexed with
#                low weight so it won't drown out high-quality hits
#                but still informs retrieval recall.
QUALITY_LEVELS: tuple[str, ...] = ("high", "medium", "low")


class FirmKnowledgeQuality(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


# Discoverability — controls WHO can retrieve a firm-generated artifact.
# ``tenant_wide`` is the default; ``workspace_only`` and
# ``creator_only`` are for regulated firms with stricter sharing rules.
DISCOVERABILITY_LEVELS: tuple[str, ...] = (
    "tenant_wide", "workspace_only", "creator_only",
)

DEFAULT_RETENTION_DAYS = 365


@dataclass(frozen=True)
class FirmKnowledgeSettings:
    """Resolved firm-knowledge config for a single tenant."""
    tenant_id: str
    auto_index: bool
    retention_days: int
    discoverable_by: str      # tenant_wide | workspace_only | creator_only

    @property
    def enabled(self) -> bool:
        """Shorthand for 'is this tenant using firm-knowledge at all?'."""
        return bool(self.auto_index)


async def get_tenant_settings(
    *, tenant_id: str, db: Any,
) -> FirmKnowledgeSettings:
    """Read the three firm-knowledge fields off ``tenant_quotas``.

    Fails safe to defaults (auto_index=False, retention=365d,
    discoverability=tenant_wide) when the row is missing or the DB
    lookup errors — firm knowledge never turns on by accident.
    """
    default = FirmKnowledgeSettings(
        tenant_id=tenant_id,
        auto_index=False,
        retention_days=DEFAULT_RETENTION_DAYS,
        discoverable_by="tenant_wide",
    )
    try:
        from sqlalchemy import select
        from cyrenza.models import TenantQuotaRow
        stmt = select(TenantQuotaRow).where(
            TenantQuotaRow.tenant_id == tenant_id,
        )
        row = (await db.execute(stmt)).scalar_one_or_none()
        if row is None:
            return default
        return FirmKnowledgeSettings(
            tenant_id=tenant_id,
            auto_index=bool(getattr(row, "firm_knowledge_auto_index", False)),
            retention_days=int(getattr(
                row, "firm_knowledge_retention_days", DEFAULT_RETENTION_DAYS,
            )),
            discoverable_by=str(getattr(
                row, "firm_knowledge_discoverable_by", "tenant_wide",
            )),
        )
    # rationale: policy resolver best-effort; fall back to default on any lookup failure
    except Exception as e:
        logger.debug(
            "firm_knowledge_settings_lookup_failed",
            tenant_id=tenant_id, error=str(e)[:200],
        )
        return default


def classify_quality(
    *, had_user_edits: bool, was_rejected: bool,
) -> FirmKnowledgeQuality:
    """Map artifact user-interaction signals to a quality label.

    Callers pass what they know; the defaults assume ``high``
    (the common case — most artifacts ship without edits).
    """
    if was_rejected:
        return FirmKnowledgeQuality.LOW
    if had_user_edits:
        return FirmKnowledgeQuality.MEDIUM
    return FirmKnowledgeQuality.HIGH
