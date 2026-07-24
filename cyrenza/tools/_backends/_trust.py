"""Industry-default trust-tier map for web_search results (T11.P4).

Citations in a rendered artifact say "reuters.com (accessed
2026-04-18)" with no way for the reader to distinguish a
Reuters-primary-source citation from a random-blog citation. This
module ships a curated per-industry map of eTLD+1 → tier that the
renderer turns into a visible badge — ``primary`` for tier 1,
``secondary`` for tier 2, unmarked for tier 3, ``untrusted`` for
the known-bad list.

Design
------
* Keyed by the active CRE industry plus a
  ``_shared`` bucket for domains that belong to every industry.
* eTLD+1 lowercase. The ``_etld_plus_one`` helper from web_search
  produces the same shape, so lookup is a dict hit.
* Industry lookup order:
    1. Industry-specific map
    2. ``_shared`` baseline
    3. Unknown → tier 3 (untrusted bucket is a separate hardcoded
       list — domains actively flagged as low-quality or known-
       spam).
* Per-tenant overrides live in :class:`TenantTrustOverrideRow`
  (T11.P4.2); the resolver in :mod:`web_search` reads the override
  row first, then falls back to this map.

Scope note
----------
Every domain here is chosen because an artifact cited from that
source has high intrinsic credibility for an expert reader in that
vertical. Trade press (tier 2) are legitimate sources but carry
less weight than primary regulatory / academic / newspaper-of-
record (tier 1).

This list is NOT exhaustive — it covers the ~50 domains that show
up most often in real agent citations across the eight industries.
New domains land unclassified (tier 3) and stay there until an
operator promotes them via :class:`TenantTrustOverrideRow`.
"""

from __future__ import annotations

TIER_PRIMARY = 1
TIER_SECONDARY = 2
TIER_UNCLASSIFIED = 3
TIER_UNTRUSTED = 4

TIER_LABELS: dict[int, str] = {
    TIER_PRIMARY: "primary",
    TIER_SECONDARY: "secondary",
    TIER_UNCLASSIFIED: "unclassified",
    TIER_UNTRUSTED: "untrusted",
}


# Domains common across every vertical. Government + wire services
# + top-5 English-language newspapers of record — these are
# tier-1 regardless of which agent is citing them.
_SHARED_TIER: dict[str, int] = {
    # Wire + newspapers of record
    "reuters.com": TIER_PRIMARY,
    "apnews.com": TIER_PRIMARY,
    "bloomberg.com": TIER_PRIMARY,
    "ft.com": TIER_PRIMARY,
    "wsj.com": TIER_PRIMARY,
    "nytimes.com": TIER_PRIMARY,
    "washingtonpost.com": TIER_PRIMARY,
    "economist.com": TIER_PRIMARY,
    # US government (horizontal)
    "whitehouse.gov": TIER_PRIMARY,
    "congress.gov": TIER_PRIMARY,
    "gao.gov": TIER_PRIMARY,
    # Secondary general press
    "cnbc.com": TIER_SECONDARY,
    "bbc.com": TIER_SECONDARY,
    "cnn.com": TIER_SECONDARY,
    "axios.com": TIER_SECONDARY,
    "politico.com": TIER_SECONDARY,
    "theguardian.com": TIER_SECONDARY,
}

# CRE-specific trust overrides.
_INDUSTRY_TIER: dict[str, dict[str, int]] = {
    "commercial_real_estate": {
        "costar.com": TIER_PRIMARY,
        "bls.gov": TIER_PRIMARY,
        "census.gov": TIER_PRIMARY,
        "hud.gov": TIER_PRIMARY,
        "urban.org": TIER_PRIMARY,
        "uli.org": TIER_PRIMARY,
        "realpage.com": TIER_SECONDARY,
        "nareit.com": TIER_SECONDARY,
        "bisnow.com": TIER_SECONDARY,
        "commercialobserver.com": TIER_SECONDARY,
    },
}

# Domains known to produce low-signal or manipulative content. An
# artifact citing a tier-4 source gets a visible warning in the
# rendered Sources appendix. This list is intentionally short —
# trust-tiering should mostly be "I recognise this source" vs
# "I don't," with tier-4 reserved for actively-flagged bad actors.
_UNTRUSTED: set[str] = {
    # SEO content farms
    "ehow.com",
    "answers.com",
    # Known misinformation / low-quality aggregators
    # (intentionally sparse at launch; operators add via
    #  TenantTrustOverrideRow as needed)
}


def classify_domain(domain: str, *, industry: str | None = None) -> int:
    """Return the trust tier for ``domain`` in the context of an
    agent running in ``industry``. Lookup order:

      1. The industry-specific map wins — industries can promote
         a shared-tier-2 domain to tier-1 for their vertical.
      2. The cross-vertical shared map.
      3. The untrusted set flips the result to tier 4.
      4. Unknown → tier 3 (unclassified).

    ``domain`` should already be eTLD+1 shape (lowercase, no ``www.``
    prefix); :func:`cyrenza.tools.web_search._etld_plus_one` produces
    the right shape. Returns :data:`TIER_UNCLASSIFIED` for empty
    input.
    """
    if not domain:
        return TIER_UNCLASSIFIED
    d = domain.lower().strip()
    if d in _UNTRUSTED:
        return TIER_UNTRUSTED
    # Per-industry wins.
    if industry:
        industry_map = _INDUSTRY_TIER.get(industry.lower())
        if industry_map and d in industry_map:
            return industry_map[d]
    # Shared baseline.
    if d in _SHARED_TIER:
        return _SHARED_TIER[d]
    return TIER_UNCLASSIFIED


def tier_label(tier: int) -> str:
    """String label for a tier integer, used by renderers."""
    return TIER_LABELS.get(tier, "unclassified")


__all__ = [
    "TIER_PRIMARY",
    "TIER_SECONDARY",
    "TIER_UNCLASSIFIED",
    "TIER_UNTRUSTED",
    "TIER_LABELS",
    "classify_domain",
    "tier_label",
]
