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


# ---------------------------------------------------------------------------
# Phase H (2026-05-16) — two-column firm-knowledge classification.
#
# Pre-Phase-H every chunk carried a single ``source_type`` field that
# was either ``"firm_generated"`` (auto-indexed artifact) or ``""``
# (everything else — vault uploads, connector syncs, MCP bridge). The
# single column couldn't distinguish a Clio matter doc (firm-authored)
# from a Westlaw opinion (external reference) from a Cyrenza-generated
# memo (firm work product).
#
# Phase H adds two orthogonal columns on every chunk:
#
#   * ``provenance_source`` — HOW the chunk reached the corpus.
#   * ``firm_knowledge_class`` — WHAT KIND of content it is from the
#     firm's perspective (work product? received? external? unknown?).
#
# The Verification-Before-Denial guardrail + the firm-prior-citation
# pipeline broaden to recognise both ``firm_generated`` AND
# ``firm_authored_legacy`` content (Clio matter docs uploaded once,
# never re-edited). ``external_reference`` (Westlaw opinions, SEC
# filings) doesn't count as "firm work product" for the denial check
# but is still part of the unified corpus.
# ---------------------------------------------------------------------------


# Provenance-source vocabulary — HOW the chunk entered the corpus.
class ProvenanceSource(str, Enum):
    CYRENZA_ARTIFACT = "cyrenza_artifact"     # auto-indexed Cyrenza output
    USER_UPLOAD = "user_upload"               # vault drag-and-drop / API upload
    CONNECTOR_SYNC = "connector_sync"         # scheduled connector pull (Clio, etc.)
    MCP_SYNC = "mcp_sync"                     # MCP bridge ingest (per-tenant runtime)
    CONNECTOR_REALTIME = "connector_realtime"  # webhook-driven push from connector

PROVENANCE_SOURCES: tuple[str, ...] = tuple(s.value for s in ProvenanceSource)


# Firm-knowledge-class vocabulary — WHAT KIND of content for citation
# + denial-check semantics.
class FirmKnowledgeClass(str, Enum):
    # Cyrenza produced it from the firm's own analysis. The strongest
    # citation source (1.25x retrieval boost; counts as "firm prior
    # work" for the Verification-Before-Denial guardrail).
    FIRM_GENERATED = "firm_generated"

    # Firm authored it pre-Cyrenza (e.g. matter docs uploaded from
    # Clio at onboarding). Counts as firm work product for retrieval +
    # denial check. Gets a 1.10x retrieval boost (firm-produced but
    # less recent / less curated than cyrenza_artifact).
    FIRM_AUTHORED_LEGACY = "firm_authored_legacy"

    # Counterparty / regulator / vendor produced it; the firm
    # RECEIVED it (e.g. opposing counsel's draft, audit letter from
    # the auditor, RFP response from a vendor). Visible in vault +
    # searches but does NOT count as firm work for citation /
    # denial purposes.
    FIRM_RECEIVED = "firm_received"

    # External reference (Westlaw opinion, SEC filing, news article,
    # connector-synced public data). Doesn't count as firm work;
    # cites with the appropriate domain marker (WEB / WESTLAW /
    # CAPIQ / etc.) when the agent uses it.
    EXTERNAL_REFERENCE = "external_reference"

    # Unknown / auto-classifier hasn't run yet / classifier returned
    # "unclassified". Treated as the safest default in retrieval —
    # surfaces in tenant-wide search but doesn't satisfy the
    # firm-work denial check on its own.
    UNCLASSIFIED = "unclassified"

FIRM_KNOWLEDGE_CLASSES: tuple[str, ...] = tuple(c.value for c in FirmKnowledgeClass)


# Classes that count as "firm work product" for the Verification-
# Before-Denial guardrail + the firm-prior-work citation surface.
# firm_knowledge_search defaults to filtering on this set; callers
# wanting strict citation-source semantics can opt into
# ``mode='generated_only'`` to restrict to FIRM_GENERATED.
FIRM_WORK_CLASSES: frozenset[str] = frozenset({
    FirmKnowledgeClass.FIRM_GENERATED.value,
    FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value,
})


# Per-class retrieval boost. The aggregator that produces the unified
# score reads this to weight chunks before re-sorting.
FIRM_KNOWLEDGE_BOOST_BY_CLASS: dict[str, float] = {
    FirmKnowledgeClass.FIRM_GENERATED.value: 1.25,
    FirmKnowledgeClass.FIRM_AUTHORED_LEGACY.value: 1.10,
    FirmKnowledgeClass.FIRM_RECEIVED.value: 1.00,
    FirmKnowledgeClass.EXTERNAL_REFERENCE.value: 1.00,
    FirmKnowledgeClass.UNCLASSIFIED.value: 1.00,
}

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


# ---------------------------------------------------------------------------
# Per-industry auto-index defaults (T-AE Phase 0 P0.2).
#
# Legal / Finance / Insurance default OFF — these verticals carry
# ethical-wall (legal) or MNPI / Chinese-wall (finance) or PHI / claim
# (insurance) sensitivity where cross-matter / cross-deal / cross-claim
# retrieval is a compliance risk. Tenants in these verticals must
# explicitly opt in via the admin endpoint after their ethical-wall
# committee reviews the retrieval model.
#
# CRE / Residential / Consulting / Business / Marketing default ON —
# these verticals benefit from firm-knowledge auto-indexing as a moat
# (every artifact feeds back into the corpus) and lack the
# cross-matter-segregation requirements of the conservative three.
#
# Precedence rule when a tenant lists multiple industries: the most
# conservative (OFF) industry wins. A firm doing both Legal and CRE
# gets OFF because Legal's ethical-wall requirement is not negotiable.
# ---------------------------------------------------------------------------
_AUTO_INDEX_DEFAULT_OFF_INDUSTRIES: frozenset[str] = frozenset({
    "legal",
    "finance",
    "insurance",
})

_AUTO_INDEX_DEFAULT_ON_INDUSTRIES: frozenset[str] = frozenset({
    "commercial_real_estate",
    "residential_real_estate",
    "consulting",
    "business",
    "marketing",
})


def industry_default_auto_index(industries: list[str] | None) -> bool:
    """Return the industry-level ``auto_index`` default.

    Rules:

    * ``None`` or ``[]`` (no industry classified) → ``False`` (global
      safe default — firm knowledge never turns on without intent).
    * Any industry in the OFF set present → ``False`` (conservative
      wins — a Legal + CRE tenant gets OFF).
    * All industries in the ON set → ``True``.
    * Any industry not recognised (new vertical not in either set) →
      ``False`` (safe default).

    Callers can query ``industry_default_auto_index_reason`` to get a
    human-readable explanation suitable for admin-UI display.
    """
    if not industries:
        return False
    for industry in industries:
        if industry in _AUTO_INDEX_DEFAULT_OFF_INDUSTRIES:
            return False
    if not all(i in _AUTO_INDEX_DEFAULT_ON_INDUSTRIES for i in industries):
        return False
    return True


def industry_default_auto_index_reason(industries: list[str] | None) -> str:
    """Explain why ``industry_default_auto_index`` returned what it did.

    Used by the admin endpoint to surface the reason in the UI so
    tenants understand why their default is ON vs OFF (and that they
    can override it either way via PATCH).
    """
    if not industries:
        return "industry_default_off_no_industry"
    conservative = [
        i for i in industries if i in _AUTO_INDEX_DEFAULT_OFF_INDUSTRIES
    ]
    if conservative:
        return f"industry_default_off_conservative:{','.join(sorted(conservative))}"
    permissive = [
        i for i in industries if i in _AUTO_INDEX_DEFAULT_ON_INDUSTRIES
    ]
    if permissive and len(permissive) == len(industries):
        return f"industry_default_on_permissive:{','.join(sorted(permissive))}"
    return "industry_default_off_unrecognised_industry"


@dataclass(frozen=True)
class FirmKnowledgeSettings:
    """Resolved firm-knowledge config for a single tenant."""
    tenant_id: str
    auto_index: bool
    retention_days: int
    discoverable_by: str      # tenant_wide | workspace_only | creator_only
    # Resolution provenance (T-AE Phase 0 P0.2) — None on the legacy
    # path, populated when the resolver uses the industry-aware
    # fallback. Admin UI surfaces this so tenants know why their
    # default is what it is.
    resolved_default_reason: str | None = None

    @property
    def enabled(self) -> bool:
        """Shorthand for 'is this tenant using firm-knowledge at all?'."""
        return bool(self.auto_index)


async def get_tenant_settings(
    *, tenant_id: str, db: Any,
) -> FirmKnowledgeSettings:
    """Read the three firm-knowledge fields off ``tenant_quotas``.

    Resolution order (T-AE Phase 0 P0.2):

    1. If a ``TenantQuotaRow`` exists for this tenant: use its
       ``firm_knowledge_auto_index`` value as the effective setting.
       (This is the tenant's explicit-or-inherited override — once a
       row exists, the column IS the source of truth.)
    2. If no row exists: derive ``auto_index`` from the tenant's
       ``enabled_industries`` via :func:`industry_default_auto_index`.
       Legal / Finance / Insurance → ``False``; CRE / Residential /
       Consulting / Business / Marketing → ``True``; unknown → ``False``.
    3. On any DB error: return the safe fallback (auto_index=False).

    The ``resolved_default_reason`` field on the return value carries a
    string explaining why ``auto_index`` is what it is (tenant row vs
    industry-on vs industry-off), for admin-UI surfacing.
    """
    safe_fallback = FirmKnowledgeSettings(
        tenant_id=tenant_id,
        auto_index=False,
        retention_days=DEFAULT_RETENTION_DAYS,
        discoverable_by="tenant_wide",
        resolved_default_reason="fallback_lookup_error",
    )
    try:
        from sqlalchemy import select

        from cyrenza.models import TenantQuotaRow, TenantRow
        stmt = select(TenantQuotaRow).where(
            TenantQuotaRow.tenant_id == tenant_id,
        )
        row = (await db.execute(stmt)).scalar_one_or_none()
        if row is not None:
            return FirmKnowledgeSettings(
                tenant_id=tenant_id,
                auto_index=bool(getattr(row, "firm_knowledge_auto_index", False)),
                retention_days=int(getattr(
                    row, "firm_knowledge_retention_days", DEFAULT_RETENTION_DAYS,
                )),
                discoverable_by=str(getattr(
                    row, "firm_knowledge_discoverable_by", "tenant_wide",
                )),
                resolved_default_reason="tenant_quota_row",
            )
        # Row missing — fall through to industry-aware default.
        tenant_stmt = select(TenantRow).where(TenantRow.id == tenant_id)
        tenant = (await db.execute(tenant_stmt)).scalar_one_or_none()
        industries = list(getattr(tenant, "enabled_industries", []) or [])
        return FirmKnowledgeSettings(
            tenant_id=tenant_id,
            auto_index=industry_default_auto_index(industries),
            retention_days=DEFAULT_RETENTION_DAYS,
            discoverable_by="tenant_wide",
            resolved_default_reason=industry_default_auto_index_reason(
                industries,
            ),
        )
    # rationale: policy resolver best-effort; fall back to default on any lookup failure
    except Exception as e:
        logger.debug(
            "firm_knowledge_settings_lookup_failed",
            tenant_id=tenant_id, error=str(e)[:200],
        )
        return safe_fallback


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
