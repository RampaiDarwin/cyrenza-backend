"""Federal Register search source (T11.P3).

Second of two composite sources behind the ``regulatory`` intent.
Queries the public Federal Register API for US federal-agency rules,
notices, and proposed rules. Free — no API key required.

API: https://www.federalregister.gov/developers/documentation/api/v1

Exposed as a plain coroutine; ``regulatory.py`` calls it alongside
``_search_sec_edgar`` and merges results.
"""

from __future__ import annotations

from time import perf_counter
from typing import Any

import httpx
import structlog

from cyrenza.tools.base import ErrorCode, ToolResult

logger = structlog.get_logger(__name__)

_FR_SEARCH_URL = "https://www.federalregister.gov/api/v1/documents.json"
_FR_UA = "Cyrenza-ResearchAgent/1.0"


async def _search_federal_register(
    query: str, num_results: int = 10, **_: object,
) -> ToolResult:
    """Search the Federal Register. Returns the unified
    ``web_search`` result shape."""
    from cyrenza.tools.web_search import (
        _build_citation_marker,
        _redact,
        _sanitize_snippet,
        _today_iso,
    )

    start = perf_counter()
    access_date = _today_iso()

    params: dict[str, str | int | list[str]] = {
        "conditions[term]": query,
        "per_page": max(1, min(num_results, 20)),
        # Return the fields the result row actually needs; drops a
        # bunch of fields we don't use and keeps the response small.
        "fields[]": [
            "title", "html_url", "publication_date",
            "document_number", "type", "agencies",
            "abstract", "excerpts",
        ],
    }

    try:
        async with httpx.AsyncClient(
            timeout=15.0,
            headers={"User-Agent": _FR_UA, "Accept": "application/json"},
        ) as client:
            response = await client.get(_FR_SEARCH_URL, params=params)
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        logger.warning(
            "federal_register_http_error",
            status=status, error=_redact(exc),
        )
        return ToolResult.error(
            f"Federal Register returned HTTP {status}",
            code=(
                ErrorCode.PROVIDER_AUTH if status in (401, 403)
                else ErrorCode.PROVIDER_TRANSIENT
            ),
        )
    except httpx.TimeoutException as exc:
        logger.warning("federal_register_timeout", error=_redact(exc))
        return ToolResult.error(
            "Federal Register timed out", code=ErrorCode.TIMEOUT,
        )
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception as exc:
        logger.warning("federal_register_failed", error=_redact(exc))
        return ToolResult.error(
            f"Federal Register search failed: {_redact(exc)}",
            code=ErrorCode.PROVIDER,
        )

    documents = (data or {}).get("results") or []
    results: list[dict[str, Any]] = []
    summary_parts: list[str] = []

    for doc in documents[:num_results]:
        url = doc.get("html_url") or ""
        title_raw = doc.get("title") or "Federal Register document"
        title = _sanitize_snippet(title_raw, limit=500)
        abstract = _sanitize_snippet(doc.get("abstract") or "", limit=500)
        publication_date = doc.get("publication_date")
        doc_type = doc.get("type") or ""
        agencies = doc.get("agencies") or []
        agency_name = ""
        if agencies and isinstance(agencies, list):
            agency_name = agencies[0].get("name", "") if isinstance(agencies[0], dict) else ""

        results.append({
            "type": "regulatory_notice",
            "title": title,
            "url": url,
            "domain": "federalregister.gov",
            "snippet": abstract,
            "excerpts": [abstract] if abstract else [],
            "date": publication_date,
            "citation_marker": _build_citation_marker(
                url, "federalregister.gov", access_date,
            ) if url else "",
            "backend_metadata": {
                "document_number": doc.get("document_number"),
                "doc_type": doc_type,
                "agency": agency_name,
                "publication_date": publication_date,
            },
        })
        summary_parts.append(f"[{len(results)}] {title} — {url}")

    try:
        from cyrenza.observability.metrics import (
            record_web_search_provider_call,
        )
        record_web_search_provider_call(
            provider="federal_register", intent="regulatory",
        )
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception:
        pass

    logger.info(
        "federal_register_search_completed",
        query=query[:80],
        total_count=(data or {}).get("count", 0),
        returned=len(results),
        latency_ms=int((perf_counter() - start) * 1000),
    )

    return ToolResult.success({
        "query": query,
        "results": results,
        "total_results": len(results),
        "summary": (
            "\n".join(summary_parts) if summary_parts
            else "No Federal Register documents matched."
        ),
        "provider": "federal_register",
        "retry_count": 0,
    })


__all__ = ["_search_federal_register"]
