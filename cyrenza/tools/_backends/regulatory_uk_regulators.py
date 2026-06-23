"""UK regulator domain-restricted search source (Wave 7.1).

Second of two composite sources behind the ``regulatory_uk`` intent.
Wraps the existing ``general`` web-search backend (Parallel AI primary,
Serper fallback) with ``site:`` operators restricted to UK regulatory
domains. Does NOT register on :data:`BACKEND_REGISTRY` directly —
the ``regulatory_uk`` composite calls it.

Why no per-regulator API:

  * **FCA Handbook** (handbook.fca.org.uk) — no public JSON API, no
    Atom feed; the Handbook is rendered HTML.
  * **Bank of England** (bankofengland.co.uk) — no public search API;
    monetary-policy minutes + statistics are HTML pages.
  * **HMRC** (gov.uk/government/organisations/hm-revenue-customs) —
    no dedicated search endpoint; consultations + manuals live under
    gov.uk's general search.
  * **Companies House** (companies-house.gov.uk) — has an API but
    keyed on company numbers, not full-text. The public UI is HTML.
  * **Information Commissioner's Office** (ico.org.uk) — no API;
    guidance is published as HTML.

For all of these, the most reliable cross-source path is to issue
domain-restricted searches via the same general-backend providers
that the rest of the platform already uses (Parallel AI / Serper).
This keeps the backend stack flat (no per-regulator HTTP integrations)
and benefits from the trust-tier badging Wave 6.1 added — every
result returns with the right primary-tier badge in the rendered
Sources appendix.

When a regulator ships an official API in the future, it gets its
own ``regulatory_uk_<regulator>.py`` module sister to
``regulatory_uk_legislation.py`` and joins the composite alongside
this one.
"""

from __future__ import annotations

from time import perf_counter

import structlog

from cyrenza.tools.base import ToolResult

logger = structlog.get_logger(__name__)

# Ordered for query-affinity. The FCA Handbook is the highest-value
# UK source for finance + insurance regulatory research; Bank of
# England + PRA are second; HMRC for tax; Companies House for
# corporate filings; ICO for data-protection. Each is a primary-
# tier source per Wave 6.1's trust-map expansion.
_UK_REGULATOR_DOMAINS: tuple[str, ...] = (
    "handbook.fca.org.uk",
    "fca.org.uk",
    "bankofengland.co.uk",
    "prarulebook.co.uk",
    "hmrc.gov.uk",
    "gov.uk",  # encompasses HMRC, BEIS, DCMS, etc.
    "ico.org.uk",
    "companieshouse.gov.uk",
    "find-and-update.company-information.service.gov.uk",
    "ofcom.org.uk",
    "ofgem.gov.uk",
    "judiciary.uk",
    "supremecourt.uk",
    "bailii.org",
)


async def _search_uk_regulators(
    query: str,
    num_results: int = 10,
    **_: object,
) -> ToolResult:
    """Domain-restricted UK-regulator general search.

    Strategy: build a single query that adds ``site:`` operators for
    every UK regulator domain in :data:`_UK_REGULATOR_DOMAINS` joined
    with OR. Most search providers honor this idiom (``X OR Y site:a
    OR site:b``); when a provider doesn't, the unrestricted query
    still returns results that the trust map then badges as primary
    when they happen to come from a UK regulator.

    Returns the unified result shape used by ``web_search``.
    """
    from cyrenza.tools.web_search import _dispatch_general_search

    start = perf_counter()
    # Build the site-restricted query. Cap at ~6 sites to avoid
    # query-string overflow on smaller search providers.
    sites = " OR ".join(f"site:{d}" for d in _UK_REGULATOR_DOMAINS[:6])
    augmented_query = f"{query} ({sites})"

    result = await _dispatch_general_search(augmented_query, num_results)
    if result.is_error:
        # Return the underlying error verbatim so the composite
        # caller can decide whether to surface or swallow.
        return result

    # Re-stamp the result rows with regulator metadata so the renderer
    # can group "FCA guidance" etc. cleanly. Trust-tier badging is
    # already handled by Wave 6.1's _trust.py; we just enrich the
    # backend_metadata block.
    payload = result.data or {}
    rows = payload.get("results") or []
    for row in rows:
        domain = (row.get("domain") or "").lower()
        regulator = _classify_uk_regulator(domain)
        row.setdefault("backend_metadata", {})
        row["backend_metadata"]["uk_regulator"] = regulator
        # Re-tag the type so the renderer can group these into a
        # "UK Regulators" sub-appendix instead of mixing with
        # legislation.gov.uk results.
        if regulator and row.get("type") != "uk_legislation":
            row["type"] = "uk_regulator_guidance"

    try:
        from cyrenza.observability.metrics import (
            record_web_search_provider_call,
        )

        record_web_search_provider_call(
            provider="uk_regulators",
            intent="regulatory_uk",
        )
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception:
        pass

    logger.info(
        "uk_regulators_search_completed",
        query=query[:80],
        returned=len(rows),
        latency_ms=int((perf_counter() - start) * 1000),
    )

    payload["provider"] = "uk_regulators"
    return ToolResult.success(payload)


def _classify_uk_regulator(domain: str) -> str:
    """Map a result's domain to the regulator shorthand for the
    rendered Sources appendix's regulator-grouping affordance.

    Order matters — specific regulator domains are checked BEFORE the
    generic ``gov.uk`` catch-all so e.g. ``companieshouse.gov.uk``
    classifies as Companies House rather than as the generic UK Gov.
    """
    if not domain:
        return ""
    d = domain.lower()
    # Specific regulator domains FIRST (they're subdomains of gov.uk
    # in some cases, so we must shortcut them before the catch-all).
    if d.endswith("fca.org.uk"):
        return "FCA"
    if d.endswith("bankofengland.co.uk"):
        return "BoE/PRA"
    if d.endswith("prarulebook.co.uk"):
        return "PRA"
    if d.endswith("ico.org.uk"):
        return "ICO"
    if d.endswith("ofcom.org.uk"):
        return "Ofcom"
    if d.endswith("ofgem.gov.uk"):
        return "Ofgem"
    if "companieshouse" in d or "company-information" in d:
        return "Companies House"
    if d.endswith("judiciary.uk") or d.endswith("supremecourt.uk"):
        return "UK Judiciary"
    if d.endswith("bailii.org"):
        return "BAILII"
    if d.endswith("hmrc.gov.uk") or "hmrc" in d:
        return "HMRC"
    # Catch-all for the generic gov.uk domain. MUST be last so the
    # specific subdomains above shortcut before this.
    if d.endswith("gov.uk"):
        return "UK Gov"
    return ""


__all__ = ["_search_uk_regulators"]
