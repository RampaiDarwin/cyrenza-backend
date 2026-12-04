"""legislation.gov.uk full-text search source (Wave 7.1).

One of two composite sources behind the ``regulatory_uk`` intent.
Exposed as a plain coroutine; the ``regulatory_uk`` backend calls it
alongside the FCA / BoE / HMRC / Companies House domain-restricted
general search and merges results. Does NOT register on
:data:`BACKEND_REGISTRY` directly — that's the ``regulatory_uk``
backend's job (one intent = one registration).

The legislation.gov.uk Atom feed at
``https://www.legislation.gov.uk/uk/data.feed`` returns recent UK
legislation matching a search. It's the official UK government
service operated by the National Archives + Office for the
Parliamentary Counsel, and is the canonical source for primary +
secondary UK legislation. Free, no API key.

API documentation: https://www.legislation.gov.uk/developer/contents

Result shape mirrors the unified ``web_search`` row so the
orchestrator and downstream renderers (Sources appendix, PROV /
WEB marker registrations) don't need to branch per backend.
"""

from __future__ import annotations

import re
from time import perf_counter
from typing import Any
from urllib.parse import urlencode

import httpx
import structlog

from cyrenza.tools.base import ErrorCode, ToolResult

logger = structlog.get_logger(__name__)

_LEGISLATION_BASE = "https://www.legislation.gov.uk"
_SEARCH_URL = f"{_LEGISLATION_BASE}/all/data.feed"
_USER_AGENT = "Cyrenza Research Agent research@cyrenza.ai (https://cyrenza.ai/contact)"

# Atom XML namespaces in the legislation.gov.uk feed
_ATOM_NS = "http://www.w3.org/2005/Atom"
_LEG_NS = "http://www.legislation.gov.uk/namespaces/legislation"


async def _search_legislation_gov_uk(
    query: str,
    num_results: int = 10,
    **_: object,
) -> ToolResult:
    """Search legislation.gov.uk's Atom feed. Returns the unified
    result shape used by ``web_search``. Never raises; provider-side
    errors surface as ``ToolResult.error`` with the canonical
    error-code taxonomy so dashboards can separate auth / transient
    / timeout failures cleanly.
    """
    from cyrenza.tools.web_search import (
        _build_citation_marker,
        _redact,
        _sanitize_snippet,
        _today_iso,
    )

    start = perf_counter()
    access_date = _today_iso()

    # legislation.gov.uk's data.feed accepts a `text` query parameter for
    # full-text search. Page size up to 200; we use num_results-aligned.
    params = {
        "text": query,
        "results-count": str(min(max(num_results, 1), 50)),
    }
    url = f"{_SEARCH_URL}?{urlencode(params)}"

    try:
        async with httpx.AsyncClient(
            timeout=15.0,
            headers={
                "User-Agent": _USER_AGENT,
                "Accept": "application/atom+xml",
            },
            follow_redirects=True,
        ) as client:
            response = await client.get(url)
            response.raise_for_status()
            atom_xml = response.text
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        logger.warning(
            "legislation_gov_uk_http_error",
            status=status,
            error=_redact(exc),
        )
        return ToolResult.error(
            f"legislation.gov.uk returned HTTP {status}",
            code=(ErrorCode.PROVIDER_AUTH if status in (401, 403) else ErrorCode.PROVIDER_TRANSIENT),
        )
    except httpx.TimeoutException as exc:
        logger.warning("legislation_gov_uk_timeout", error=_redact(exc))
        return ToolResult.error(
            "legislation.gov.uk timed out",
            code=ErrorCode.TIMEOUT,
        )
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception as exc:
        logger.warning("legislation_gov_uk_failed", error=_redact(exc))
        return ToolResult.error(
            f"legislation.gov.uk search failed: {_redact(exc)}",
            code=ErrorCode.PROVIDER,
        )

    # Phase 11 H5 fix: parse the Atom feed via defusedxml, which hardens
    # against billion-laughs, external-entity, and DTD-injection attacks
    # the stdlib xml.etree.fromstring is vulnerable to. legislation.gov.uk
    # is upstream-trusted but the feed is fetched over HTTPS from a public
    # surface — a CDN compromise or BGP hijack could plant hostile XML.
    try:
        from defusedxml import ElementTree

        root = ElementTree.fromstring(atom_xml)
    # rationale: malformed XML from upstream surfaces as typed PROVIDER error
    except Exception as exc:
        logger.warning("legislation_gov_uk_parse_failed", error=str(exc)[:200])
        return ToolResult.error(
            f"legislation.gov.uk returned malformed XML: {exc}",
            code=ErrorCode.PROVIDER,
        )

    entries = root.findall(f"{{{_ATOM_NS}}}entry")

    results: list[dict[str, Any]] = []
    summary_parts: list[str] = []
    for entry in entries[:num_results]:
        title_el = entry.find(f"{{{_ATOM_NS}}}title")
        link_el = entry.find(f"{{{_ATOM_NS}}}link")
        summary_el = entry.find(f"{{{_ATOM_NS}}}summary")
        updated_el = entry.find(f"{{{_ATOM_NS}}}updated")

        title = (title_el.text or "").strip() if title_el is not None else ""
        link = link_el.attrib.get("href", "") if link_el is not None else ""
        if not link:
            continue
        # Atom returns absolute URL but ensure leading slash isn't stripped
        if link.startswith("/"):
            link = _LEGISLATION_BASE + link

        snippet_raw = (summary_el.text or "").strip() if summary_el is not None else ""
        snippet = _sanitize_snippet(snippet_raw, limit=500)

        # Updated is ISO 8601 — extract YYYY-MM-DD for the date field
        updated = (updated_el.text or "").split("T")[0] if updated_el is not None and updated_el.text else None

        # legislation.gov.uk URL pattern:
        # /ukpga/2006/46/contents — Companies Act 2006 (Public General Act, 2006, c.46)
        # /uksi/2024/123/made    — Statutory Instrument 2024/123 (made)
        # Extract the type + year for renderer hints.
        leg_type, leg_year = _parse_legislation_url(link)

        results.append(
            {
                "type": "uk_legislation",
                "title": _sanitize_snippet(title or "UK legislation", limit=500),
                "url": link,
                "domain": "legislation.gov.uk",
                "snippet": snippet,
                "excerpts": [snippet] if snippet else [],
                "date": updated,
                "citation_marker": _build_citation_marker(
                    link,
                    "legislation.gov.uk",
                    access_date,
                ),
                "backend_metadata": {
                    "legislation_type": leg_type,
                    "legislation_year": leg_year,
                    "updated": updated,
                },
            }
        )
        summary_parts.append(f"[{len(results)}] {title} — {link}")

    try:
        from cyrenza.observability.metrics import (
            record_web_search_provider_call,
        )

        record_web_search_provider_call(
            provider="legislation_gov_uk",
            intent="regulatory_uk",
        )
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception:
        pass

    logger.info(
        "legislation_gov_uk_search_completed",
        query=query[:80],
        total_entries=len(entries),
        returned=len(results),
        latency_ms=int((perf_counter() - start) * 1000),
    )

    return ToolResult.success(
        {
            "query": query,
            "results": results,
            "total_results": len(results),
            "summary": ("\n".join(summary_parts) if summary_parts else "No legislation.gov.uk matches."),
            "provider": "legislation_gov_uk",
            "retry_count": 0,
        }
    )


_LEG_URL_RE = re.compile(
    # legislation.gov.uk URL shapes (canonical + identifier forms):
    #   /ukpga/2006/46/...        — canonical
    #   /id/ukpga/2006/46         — identifier form (Atom feed returns this)
    # Skip the optional ``id/`` prefix.
    r"https?://www\.legislation\.gov\.uk/(?:id/)?"
    r"(?P<type>[a-z]+)/(?P<year>\d{4})/"
)


def _parse_legislation_url(url: str) -> tuple[str, str]:
    """Extract (legislation_type, year) from a legislation.gov.uk URL.

    Type values follow the official taxonomy:
      * ``ukpga`` — UK Public General Act
      * ``uksi``  — UK Statutory Instrument
      * ``ukla``  — Local Act
      * ``ukcm``  — Church Measure
      * ``asp``   — Act of the Scottish Parliament
      * ``anaw``  — Act of the National Assembly for Wales
      * ``mwa``   — Measure of the Welsh Assembly
      * ``nia``   — Northern Ireland Act
      * ``ssi``   — Scottish Statutory Instrument
      * ``wsi``   — Wales Statutory Instrument
      * ``nisr``  — Northern Ireland Statutory Rule

    Returns ("", "") when the URL doesn't match the legislation.gov.uk
    canonical shape (e.g. a /developer/ URL).
    """
    match = _LEG_URL_RE.match(url or "")
    if not match:
        return "", ""
    return match.group("type"), match.group("year")


# NOTE: this module does NOT register a backend directly. The
# composite ``regulatory_uk`` backend imports
# ``_search_legislation_gov_uk`` and calls it alongside the FCA /
# BoE / HMRC / Companies House domain-restricted general search.

__all__ = ["_search_legislation_gov_uk"]
