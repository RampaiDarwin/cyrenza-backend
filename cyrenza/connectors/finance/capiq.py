"""Capability 4 — S&P Capital IQ runtime connector.

Paid path: S&P Capital IQ's REST API (``api.capitaliq.com``).
Requires tenant-provided credentials (``client_id`` + ``client_secret``
for OAuth2) uploaded via the admin credential surface.

Free path: SEC EDGAR's full-text filing search — Cyrenza already
integrates this for regulatory research (:mod:`cyrenza.tools._backends.regulatory_sec_edgar`).
We reuse that backend here so a finance agent without a CapIQ
subscription still gets citable SEC data for the same query.

The paid path's actual HTTP request shape is stubbed at the
``_capiq_http`` indirection so tests can monkey-patch a fixture
response. A design-partner rollout replaces the stub with the real
OAuth2 + JSON endpoint call.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any

import structlog

from cyrenza.connectors.runtime import (
    BaseRuntimeConnector,
    RuntimeQueryItem,
    RuntimeQueryResult,
)

logger = structlog.get_logger(__name__)


class CapIQConnector(BaseRuntimeConnector):
    """S&P Capital IQ runtime connector."""

    connector_type = "runtime:capiq"
    industries = ("finance",)
    # Approx. $0.40 per API call at the company-profile tier; dominates
    # the cost budget fast. Kept as a module constant so cost tests
    # stay deterministic.
    estimated_cost_per_query_usd = 0.40

    async def query_paid(
        self,
        *,
        query: str,
        credentials: Mapping[str, Any],
        limit: int = 10,
    ) -> RuntimeQueryResult:
        client_id = credentials.get("client_id")
        client_secret = credentials.get("client_secret")
        if not client_id or not client_secret:
            logger.warning(
                "capiq_credentials_incomplete",
                has_client_id=bool(client_id),
            )
            return RuntimeQueryResult(items=[], source="paid")

        raw = await _capiq_http(
            query=query,
            client_id=client_id,
            client_secret=client_secret,
            limit=limit,
        )
        items: list[RuntimeQueryItem] = []
        today_iso = date.today().isoformat()
        for entry in raw.get("results", [])[:limit]:
            company_id = str(entry.get("company_id") or "").strip()
            if not company_id:
                continue
            as_of = str(entry.get("as_of_date") or today_iso)
            items.append(
                RuntimeQueryItem(
                    title=str(entry.get("name") or company_id),
                    url=str(entry.get("url") or ""),
                    domain="capitaliq.com",
                    snippet=str(entry.get("snippet") or "")[:500],
                    citation_marker=f"[CAPIQ:{company_id}:{as_of}]",
                    trust_tier="primary",
                    published_at=_parse_iso_date(as_of),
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
        """Fall back to SEC EDGAR — free, no credentials, real API.
        Results come back in the unified web-shape via the existing
        regulatory backend, so the tool wrapper serialises them like
        any web_search result."""
        try:
            from cyrenza.tools._backends.regulatory_sec_edgar import (
                _search_sec_edgar,
            )

            hits = await _search_sec_edgar(query=query, num_results=limit)
        # rationale: free-path fallback best-effort; EDGAR outage returns empty rather than crashing the agent turn
        except Exception as e:
            logger.warning(
                "capiq_free_fallback_failed",
                error=str(e)[:200],
            )
            return RuntimeQueryResult(items=[], source="free")

        items: list[RuntimeQueryItem] = []
        for h in (hits or [])[:limit]:
            url = h.get("link", "") or h.get("url", "")
            if not url:
                continue
            # EDGAR results come pre-shaped for web_search — reuse
            # the WEB citation marker format since the free path IS
            # a web search under the hood. The tool wrapper can still
            # distinguish paid vs free via ``RuntimeQueryResult.source``.
            items.append(
                RuntimeQueryItem(
                    title=h.get("title", ""),
                    url=url,
                    domain=h.get("domain", "sec.gov"),
                    snippet=h.get("snippet", "")[:500],
                    citation_marker=h.get("citation_marker", ""),
                    trust_tier=h.get("trust_tier", "primary"),
                    raw=h,
                )
            )
        return RuntimeQueryResult(items=items, source="free")


_CAPIQ_TOKEN_URL = "https://api.capitaliq.com/oauth2/token"
_CAPIQ_SEARCH_URL = "https://api.capitaliq.com/search/companies"
_CAPIQ_REQUEST_TIMEOUT_SECONDS = 10.0


async def _capiq_http(
    *,
    query: str,
    client_id: str,
    client_secret: str,
    limit: int,
) -> dict[str, Any]:
    """Production-shape Capital IQ REST path.

    Two-step OAuth2 client-credentials flow:
      1. POST ``/oauth2/token`` with ``grant_type=client_credentials``
         to obtain a bearer token.
      2. GET  ``/search/companies?q=...&limit=...`` with the token.

    Fail-soft: credential issues, network faults, or non-200 responses
    return an empty ``{"results": []}`` so the caller falls back to
    the free SEC EDGAR path rather than surfacing a 500 to the agent.
    Tests can still monkey-patch this coroutine directly; nothing in
    the signature changed.
    """
    import httpx

    logger.info(
        "capiq_paid_query",
        query_preview=query[:60],
        limit=limit,
    )
    try:
        async with httpx.AsyncClient(
            timeout=_CAPIQ_REQUEST_TIMEOUT_SECONDS,
        ) as client:
            token_resp = await client.post(
                _CAPIQ_TOKEN_URL,
                data={
                    "grant_type": "client_credentials",
                    "client_id": client_id,
                    "client_secret": client_secret,
                },
            )
            if token_resp.status_code != 200:
                logger.warning(
                    "capiq_token_non_200",
                    status_code=token_resp.status_code,
                )
                return {"results": []}
            token_payload = token_resp.json()
            access_token = token_payload.get("access_token")
            if not access_token:
                return {"results": []}

            search_resp = await client.get(
                _CAPIQ_SEARCH_URL,
                params={"q": query, "limit": limit},
                headers={"Authorization": f"Bearer {access_token}"},
            )
        if search_resp.status_code != 200:
            logger.warning(
                "capiq_search_non_200",
                status_code=search_resp.status_code,
            )
            return {"results": []}
        payload = search_resp.json()
        if not isinstance(payload, dict):
            return {"results": []}
        return payload
    # rationale: vendor API best-effort; any network / auth fault falls back to the free path
    except Exception as e:
        logger.warning(
            "capiq_http_failed",
            error=str(e)[:200],
        )
        return {"results": []}


def _parse_iso_date(s: str) -> date | None:
    try:
        return date.fromisoformat(s[:10])
    # rationale: date parsing best-effort; invalid dates degrade to None
    except (ValueError, TypeError):
        return None
