"""CourtListener free-tier search adapter.

Thin httpx wrapper around CourtListener's public REST API v4. Used
by :class:`cyrenza.connectors.legal.westlaw.WestlawConnector`'s free
fallback path — no credentials, no rate-limit headers required for
modest query volumes.

API surface:
  * GET https://www.courtlistener.com/api/rest/v4/search/
    ?q={query}&type=o&format=json
    (``type=o`` restricts to court opinions; strip to lose)

The function returns a list of dicts with ``caseName``,
``citation``, ``snippet``, ``absolute_url`` keys — the same shape
the rest of the stack expects from a search result.
"""

from __future__ import annotations

from typing import Any

import httpx
import structlog

logger = structlog.get_logger(__name__)


_COURTLISTENER_URL = "https://www.courtlistener.com/api/rest/v4/search/"
_REQUEST_TIMEOUT_SECONDS = 10.0


async def courtlistener_search(
    *,
    query: str,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Query CourtListener's opinion search. Returns up to ``limit``
    hits or an empty list on any error — callers treat absence of
    results as "fall back to web_search" rather than a hard failure.
    """
    if not query:
        return []
    params = {
        "q": query,
        "type": "o",
        "format": "json",
    }
    try:
        async with httpx.AsyncClient(
            timeout=_REQUEST_TIMEOUT_SECONDS,
        ) as client:
            resp = await client.get(_COURTLISTENER_URL, params=params)
    # rationale: courtlistener free fallback best-effort; network issue returns empty
    except Exception as e:
        logger.debug(
            "courtlistener_request_failed",
            error=str(e)[:200],
        )
        return []

    if resp.status_code != 200:
        logger.debug(
            "courtlistener_non_200",
            status_code=resp.status_code,
        )
        return []

    try:
        payload = resp.json()
    # rationale: response shape best-effort; malformed JSON returns empty
    except Exception:
        return []

    hits: list[dict[str, Any]] = []
    for entry in (payload.get("results") or [])[:limit]:
        citation = ""
        citations = entry.get("citation") or []
        if isinstance(citations, list) and citations:
            citation = str(citations[0])
        elif isinstance(citations, str):
            citation = citations
        hits.append(
            {
                "caseName": entry.get("caseName") or entry.get("name") or "",
                "citation": citation,
                "snippet": entry.get("snippet") or "",
                "absolute_url": ("https://www.courtlistener.com" + (entry.get("absolute_url") or ""))
                if entry.get("absolute_url")
                else "",
            }
        )
    return hits
