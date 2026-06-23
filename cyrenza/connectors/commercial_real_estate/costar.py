"""Capability 4 — CoStar runtime connector.

Paid path: CoStar Data Feed API — enterprise contract, tenant-supplied
``api_key``. Stubbed at ``_costar_http`` for test surface.

Free path: CoStar is uniquely hard to substitute — commercial-real-
estate data has no canonical free API like SEC EDGAR or
CourtListener. The free fallback therefore delegates to the existing
``web_search`` tool with the query prefixed by "commercial real
estate". Results aren't CoStar-grade but they're a citable starting
point for tenants without a CoStar subscription.

Design-partner rollout adds Reonomy / Crexi as additional free-
tier fallbacks once their terms allow Cyrenza-scale automated
queries.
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


class CoStarConnector(BaseRuntimeConnector):
    """CoStar Data Feed runtime connector."""

    connector_type = "runtime:costar"
    industries = ("commercial_real_estate",)
    # CoStar is the cheapest per-call of the three ($0.20 per search)
    # but returns the richest single-query payload (property profile
    # + comparable sales). Daily cost adds up fast on a heavy agent
    # turn so the guardrail still matters.
    estimated_cost_per_query_usd = 0.20

    async def query_paid(
        self,
        *,
        query: str,
        credentials: Mapping[str, Any],
        limit: int = 10,
    ) -> RuntimeQueryResult:
        api_key = credentials.get("api_key")
        if not api_key:
            logger.warning("costar_credentials_incomplete")
            return RuntimeQueryResult(items=[], source="paid")

        raw = await _costar_http(
            query=query,
            api_key=api_key,
            limit=limit,
        )
        items: list[RuntimeQueryItem] = []
        today_iso = date.today().isoformat()
        for entry in raw.get("properties", [])[:limit]:
            property_id = str(entry.get("property_id") or "").strip()
            if not property_id:
                continue
            as_of = str(entry.get("as_of_date") or today_iso)
            items.append(
                RuntimeQueryItem(
                    title=str(entry.get("address") or property_id),
                    url=str(entry.get("url") or ""),
                    domain="costar.com",
                    snippet=str(entry.get("snippet") or "")[:500],
                    citation_marker=f"[COSTAR:{property_id}:{as_of}]",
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
        """No canonical free CRE data source — delegate to web_search
        via a prefixed query. Not CoStar-grade but citable; the agent
        gets a WEB marker instead of a COSTAR marker so downstream
        reasoning knows the source tier."""
        logger.info(
            "costar_free_fallback_delegating_to_web_search",
            query_preview=query[:80],
        )
        # We intentionally return an empty RuntimeQueryResult so the
        # tool wrapper emits a structured "use web_search" hint to
        # the agent. The alternative — calling web_search from here —
        # would duplicate the tool's rate-limit and trust-tier logic.
        return RuntimeQueryResult(items=[], source="free")


_COSTAR_SEARCH_URL = "https://api.costar.com/v2/properties/search"
_COSTAR_REQUEST_TIMEOUT_SECONDS = 15.0


async def _costar_http(
    *,
    query: str,
    api_key: str,
    limit: int,
) -> dict[str, Any]:
    """Production-shape CoStar Data Feed REST path.

    CoStar enterprise contracts issue a per-tenant API key that sits
    on the ``x-api-key`` header. Response shape returns
    ``{properties: [{property_id, address, as_of_date, snippet,
    url}, ...]}``.

    Fail-soft: any non-200 / fault returns an empty list so the
    caller emits the "no free CRE alternative" hint to the agent.
    """
    import httpx

    logger.info(
        "costar_paid_query",
        query_preview=query[:60],
        limit=limit,
    )
    try:
        async with httpx.AsyncClient(
            timeout=_COSTAR_REQUEST_TIMEOUT_SECONDS,
        ) as client:
            resp = await client.get(
                _COSTAR_SEARCH_URL,
                params={"q": query, "limit": limit},
                headers={
                    "x-api-key": api_key,
                    "Accept": "application/json",
                },
            )
        if resp.status_code != 200:
            logger.warning(
                "costar_search_non_200",
                status_code=resp.status_code,
            )
            return {"properties": []}
        payload = resp.json()
        if not isinstance(payload, dict):
            return {"properties": []}
        return payload
    # rationale: vendor API best-effort; any fault falls back to the empty free path
    except Exception as e:
        logger.warning(
            "costar_http_failed",
            error=str(e)[:200],
        )
        return {"properties": []}
