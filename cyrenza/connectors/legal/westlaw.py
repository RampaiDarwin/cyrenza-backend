"""Capability 4 — Westlaw Edge runtime connector.

Paid path: Thomson Reuters Westlaw Edge API — enterprise OAuth2,
tenant-supplied ``api_key`` (and optionally ``client_id`` for
multi-seat firms). Stubbed at ``_westlaw_http`` for test surface.

Free path: CourtListener REST API v4
(``https://www.courtlistener.com/api/rest/v4/search/``). Free, open,
real. Produces court opinions + citations that an unsubscribed
tenant can still anchor claims on.

Westlaw's KeyCite status is the key differentiator: a citation
might point at a case that's been "red-flagged" (no longer good
law), "yellow-flagged" (treated with caution), or "good" (still
valid). The CourtListener free path can't provide KeyCite, so it
returns ``none`` for that qualifier — the agent knows to be careful
and can recommend the tenant upgrade to Westlaw for verification.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import structlog

from cyrenza.connectors.runtime import (
    BaseRuntimeConnector,
    RuntimeQueryItem,
    RuntimeQueryResult,
)

logger = structlog.get_logger(__name__)


class WestlawConnector(BaseRuntimeConnector):
    """Thomson Reuters Westlaw Edge runtime connector."""

    connector_type = "runtime:westlaw"
    industries = ("legal",)
    # ~$1.20 per search at enterprise pricing — Westlaw is the most
    # expensive of the three pilots by a wide margin.
    estimated_cost_per_query_usd = 1.20

    async def query_paid(
        self,
        *,
        query: str,
        credentials: Mapping[str, Any],
        limit: int = 10,
    ) -> RuntimeQueryResult:
        api_key = credentials.get("api_key")
        if not api_key:
            logger.warning("westlaw_credentials_incomplete")
            return RuntimeQueryResult(items=[], source="paid")

        raw = await _westlaw_http(query=query, api_key=api_key, limit=limit)
        items: list[RuntimeQueryItem] = []
        for entry in raw.get("results", [])[:limit]:
            citation = str(entry.get("citation") or "").strip()
            if not citation:
                continue
            keycite = str(entry.get("keycite_status") or "none").lower()
            if keycite not in ("good", "yellow", "red", "treated", "cited", "none"):
                keycite = "none"
            items.append(
                RuntimeQueryItem(
                    title=str(entry.get("title") or citation),
                    url=str(entry.get("url") or ""),
                    domain="westlaw.com",
                    snippet=str(entry.get("snippet") or "")[:500],
                    citation_marker=f"[WESTLAW:{citation}:{keycite}]",
                    trust_tier="primary",
                    raw=entry,
                )
            )
        return RuntimeQueryResult(
            items=items,
            source="paid",
            estimated_cost_usd=self.estimated_cost_per_query_usd,
        )

    async def query_free(
        self,
        *,
        query: str,
        limit: int = 10,
    ) -> RuntimeQueryResult:
        """Fall back to CourtListener — free, open legal data."""
        try:
            from cyrenza.connectors.legal._courtlistener import (
                courtlistener_search,
            )

            hits = await courtlistener_search(query=query, limit=limit)
        # rationale: free-path fallback best-effort; CourtListener outage returns empty
        except Exception as e:
            logger.warning(
                "westlaw_free_fallback_failed",
                error=str(e)[:200],
            )
            return RuntimeQueryResult(items=[], source="free")

        items: list[RuntimeQueryItem] = []
        for h in hits[:limit]:
            citation = h.get("citation", "") or h.get("caseName", "")
            if not citation:
                continue
            # Free path can't provide KeyCite — mark ``none`` so the
            # agent reasons carefully. The marker still flows through
            # MARKER_REGISTRY.
            items.append(
                RuntimeQueryItem(
                    title=h.get("caseName", citation),
                    url=h.get("absolute_url", ""),
                    domain="courtlistener.com",
                    snippet=h.get("snippet", "")[:500],
                    citation_marker=f"[WESTLAW:{citation}:none]",
                    trust_tier="secondary",
                    raw=h,
                )
            )
        return RuntimeQueryResult(items=items, source="free")


_WESTLAW_SEARCH_URL = "https://api.thomsonreuters.com/westlaw/edge/v1/search"
_WESTLAW_REQUEST_TIMEOUT_SECONDS = 15.0


async def _westlaw_http(
    *,
    query: str,
    api_key: str,
    limit: int,
) -> dict[str, Any]:
    """Production-shape Westlaw Edge REST path.

    Thomson Reuters API Marketplace endpoints require an API key
    header (design-partner contracts vary — most use
    ``x-api-key`` on a per-tenant key). Response shape mirrors the
    structured-search endpoint: ``{results: [{citation, title, url,
    snippet, keycite_status}, ...]}``.

    Fail-soft: any non-200 / network fault / malformed JSON returns
    an empty results list so the caller falls back to the free
    CourtListener path.
    """
    import httpx

    logger.info(
        "westlaw_paid_query",
        query_preview=query[:60],
        limit=limit,
    )
    try:
        async with httpx.AsyncClient(
            timeout=_WESTLAW_REQUEST_TIMEOUT_SECONDS,
        ) as client:
            resp = await client.get(
                _WESTLAW_SEARCH_URL,
                params={"query": query, "limit": limit},
                headers={
                    "x-api-key": api_key,
                    "Accept": "application/json",
                },
            )
        if resp.status_code != 200:
            logger.warning(
                "westlaw_search_non_200",
                status_code=resp.status_code,
            )
            return {"results": []}
        payload = resp.json()
        if not isinstance(payload, dict):
            return {"results": []}
        return payload
    # rationale: vendor API best-effort; any fault falls back to CourtListener free path
    except Exception as e:
        logger.warning(
            "westlaw_http_failed",
            error=str(e)[:200],
        )
        return {"results": []}
