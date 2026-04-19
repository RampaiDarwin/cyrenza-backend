"""SEC EDGAR full-text search source (T11.P3).

One of two composite sources behind the ``regulatory`` intent.
Exposed as a plain coroutine; the ``regulatory`` backend calls it
alongside the Federal Register source and merges results. Does NOT
register on :data:`BACKEND_REGISTRY` directly — that's the
``regulatory`` backend's job (one intent = one registration).

The EDGAR API is free — no key required — but the SEC's fair-access
policy mandates a descriptive User-Agent with a contact address;
that's set on every request.

API: https://efts.sec.gov/LATEST/search-index (same shape as the
EDGAR full-text search UI at https://efts.sec.gov/LATEST/search).

Result shape mirrors the unified ``web_search`` row so the
orchestrator and downstream renderers (Sources appendix, PROV /
WEB marker registrations) don't need to branch per backend.
"""

from __future__ import annotations

from time import perf_counter
from typing import Any
from urllib.parse import quote

import httpx
import structlog

from cyrenza.tools.base import ErrorCode, ToolResult

logger = structlog.get_logger(__name__)

_EDGAR_SEARCH_URL = "https://efts.sec.gov/LATEST/search-index"
_EDGAR_UA = (
    "Cyrenza Research Agent research@cyrenza.ai "
    "(https://cyrenza.ai/contact)"
)


async def _search_sec_edgar(
    query: str, num_results: int = 10, **_: object,
) -> ToolResult:
    """Search the EDGAR full-text index. Returns the unified result
    shape used by ``web_search``. Never raises; provider-side errors
    surface as ``ToolResult.error`` with the canonical error-code
    taxonomy so dashboards can separate auth / transient / timeout
    failures cleanly."""
    from cyrenza.tools.web_search import (
        _build_citation_marker,
        _redact,
        _sanitize_snippet,
        _today_iso,
    )

    start = perf_counter()
    access_date = _today_iso()

    params = {
        "q": f'"{query}"' if " " in query.strip() else query,
        "dateRange": "custom",
        # Default to last 5 years of filings — EDGAR defaults to all
        # history which buries recent filings under 1990s material.
        # Callers wanting broader range can override via the raw
        # general backend.
        "startdt": "2020-01-01",
        "enddt": "2099-12-31",
        "forms": "",  # empty = all form types
    }

    try:
        async with httpx.AsyncClient(
            timeout=15.0,
            headers={
                "User-Agent": _EDGAR_UA,
                "Accept": "application/json",
            },
        ) as client:
            response = await client.get(_EDGAR_SEARCH_URL, params=params)
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        logger.warning(
            "sec_edgar_http_error",
            status=status, error=_redact(exc),
        )
        return ToolResult.error(
            f"SEC EDGAR returned HTTP {status}",
            code=(
                ErrorCode.PROVIDER_AUTH if status in (401, 403)
                else ErrorCode.PROVIDER_TRANSIENT
            ),
        )
    except httpx.TimeoutException as exc:
        logger.warning("sec_edgar_timeout", error=_redact(exc))
        return ToolResult.error("SEC EDGAR timed out", code=ErrorCode.TIMEOUT)
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception as exc:
        logger.warning("sec_edgar_failed", error=_redact(exc))
        return ToolResult.error(
            f"SEC EDGAR search failed: {_redact(exc)}",
            code=ErrorCode.PROVIDER,
        )

    # EDGAR shape: {"hits": {"hits": [{"_id": "...", "_source": {...}}], "total": {"value": N}}}
    hits = ((data or {}).get("hits") or {}).get("hits") or []

    results: list[dict[str, Any]] = []
    summary_parts: list[str] = []
    for item in hits[:num_results]:
        source = item.get("_source", {}) or {}
        # Construct the filing URL. EDGAR returns accession numbers
        # with dashes stripped; canonical URL re-inserts them.
        accession_raw = (source.get("adsh") or "").replace("-", "")
        cik_raw = str(source.get("ciks", [""])[0] or "").lstrip("0") or "0"
        if accession_raw and cik_raw:
            accession_dashed = (
                f"{accession_raw[:10]}-{accession_raw[10:12]}-"
                f"{accession_raw[12:]}"
            )
            url = (
                f"https://www.sec.gov/cgi-bin/browse-edgar"
                f"?action=getcompany&CIK={cik_raw}"
                f"&type=&dateb=&owner=include&count=40"
            )
            # Better: link directly to the filing index. EDGAR URLs
            # follow a predictable layout:
            url = (
                f"https://www.sec.gov/Archives/edgar/data/"
                f"{cik_raw}/{accession_raw}/"
                f"{accession_dashed}-index.htm"
            )
        else:
            url = ""

        display_names = source.get("display_names") or []
        title_parts: list[str] = []
        form = source.get("form") or ""
        if form:
            title_parts.append(form)
        if display_names:
            title_parts.append(display_names[0])
        title = _sanitize_snippet(" — ".join(title_parts) or "EDGAR filing", limit=500)

        file_date = source.get("file_date") or None
        snippet_raw = source.get("description") or ""
        snippet = _sanitize_snippet(snippet_raw, limit=500)

        results.append({
            "type": "regulatory_filing",
            "title": title,
            "url": url,
            "domain": "sec.gov",
            "snippet": snippet,
            "excerpts": [snippet] if snippet else [],
            "date": file_date,
            "citation_marker": _build_citation_marker(
                url, "sec.gov", access_date,
            ) if url else "",
            # Regulatory-specific metadata so artifacts can render
            # "Form 10-K — Acme Corp (filed 2026-03-14)" cleanly.
            "backend_metadata": {
                "form_type": form,
                "filer": display_names[0] if display_names else "",
                "cik": cik_raw,
                "accession_number": accession_raw,
                "file_date": file_date,
            },
        })
        summary_parts.append(f"[{len(results)}] {title} — {url}")

    try:
        from cyrenza.observability.metrics import (
            record_web_search_provider_call,
        )
        record_web_search_provider_call(
            provider="sec_edgar", intent="regulatory",
        )
    # rationale: defensive guard; failure is logged at this site, user path unaffected
    except Exception:
        pass

    logger.info(
        "sec_edgar_search_completed",
        query=query[:80],
        total_hits=((data or {}).get("hits") or {}).get("total", {}).get("value", 0),
        returned=len(results),
        latency_ms=int((perf_counter() - start) * 1000),
    )

    return ToolResult.success({
        "query": query,
        "results": results,
        "total_results": len(results),
        "summary": (
            "\n".join(summary_parts) if summary_parts
            else "No EDGAR filings matched."
        ),
        "provider": "sec_edgar",
        "retry_count": 0,
    })


# NOTE: this module does NOT register a backend directly. The
# composite ``regulatory`` backend (cyrenza/tools/_backends/regulatory.py)
# imports ``_search_sec_edgar`` and calls it alongside Federal
# Register. One intent = one registration.

__all__ = ["_search_sec_edgar"]
