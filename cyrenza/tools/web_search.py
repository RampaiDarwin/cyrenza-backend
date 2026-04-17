"""Web search tool — Parallel AI (primary) + Serper (fallback).

Unified response shape (Tranche 6 polish, scaffolding removed in
Tranche 7):

    {
        "query": str,
        "results": [                     # canonical list; always present
            {
                "title": str,
                "url": str,
                "domain": str,
                "snippet": str,          # one-line preview
                "excerpts": [str],       # up to 3 longer passages (parallel_ai)
                "date": str | None,
                "type": "organic" | "knowledge_graph" | "answer_box",
            },
            ...
        ],
        "total_results": int,
        "summary": str,                   # human-readable bullet list
        "provider": "parallel_ai" | "serper",
        "retry_count": int,              # attempts taken to succeed (0 = first try)
    }

Both providers emit the same shape so the LLM and the frontend can
read ``results`` regardless of which path ran. The Tranche 6 back-
compat ``sources`` alias has been retired in Tranche 7 — frontend
must use ``results``.

**Tranche 7 retry** — Parallel AI transients (5xx, 429, network)
retry 3 times with exponential backoff (0.5s, 1s, 2s). Non-retryable
errors (auth, validation) fail fast.
"""

from __future__ import annotations

import re
from time import perf_counter
from typing import Any
from urllib.parse import urlparse

import httpx
import structlog

from cyrenza.config import get_settings
from cyrenza.tools.base import BaseTool, ToolContext, ToolResult

logger = structlog.get_logger(__name__)

SERPER_URL = "https://google.serper.dev/search"


# Remediation A7 — credential leakage via exception messages.
# Provider SDKs (especially httpx-wrapped ones) include request
# headers / URLs in their exception strings; those strings used to
# flow verbatim into structured logs and into ToolResult.error
# messages that surface to the agent. Every log / error-wrap site
# should pass its exception through :func:`_redact` instead of
# ``str(exc)``.
_CREDENTIAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]+", re.IGNORECASE),
    re.compile(r"Authorization\s*:\s*\S+", re.IGNORECASE),
    re.compile(r"api[_-]?key[\"'\s:=]+[A-Za-z0-9._\-]+", re.IGNORECASE),
    re.compile(r"x-api-key[\"'\s:=]+[A-Za-z0-9._\-]+", re.IGNORECASE),
    # Common provider key prefixes.
    re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bpk-[A-Za-z0-9_\-]{20,}"),
)


def _redact(exc: BaseException, limit: int = 200) -> str:
    """Return a log-safe summary of ``exc``.

    Format: ``"<ClassName>: <sanitised truncated message>"``. Auth
    headers, bearer tokens, and key-shaped substrings are replaced
    with ``<redacted>``. The truncation happens AFTER redaction so a
    leaked secret can never be partially exposed by the 200-char
    window.
    """
    msg = str(exc)
    for pat in _CREDENTIAL_PATTERNS:
        msg = pat.sub("<redacted>", msg)
    msg = msg[:limit]
    return f"{type(exc).__name__}: {msg}"


class WebSearchTool(BaseTool):
    @property
    def name(self) -> str:
        return "web_search"

    @property
    def description(self) -> str:
        return (
            "Search the internet for current information. Returns relevant web results "
            "with titles, snippets, and URLs. Use for live market data, current rates, "
            "regulatory changes, news, and any information that may have changed recently. "
            "Do NOT use for information already in the vault or knowledge base — "
            "use vault_search or rag_query for internal documents. "
            "EFFICIENCY: Use broad queries that cover multiple sub-topics rather than "
            "one narrow search per question. For a research briefing, 2-4 well-crafted "
            "searches beat 10+ narrow ones. Set num_results=15-20 for comprehensive coverage."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The search query",
                },
                "num_results": {
                    "type": "integer",
                    "description": "Number of results to return (default 10, max 20)",
                    "default": 10,
                },
            },
            "required": ["query"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        from cyrenza.tools.tool_audit import (
            OUTCOME_HARD_FAIL, OUTCOME_OK, OUTCOME_SOFT_FAIL,
            record_invocation,
        )

        query = args["query"]
        num_results = min(args.get("num_results", 10), 20)
        settings = get_settings()

        start = perf_counter()
        last_error: str | None = None
        result: ToolResult | None = None
        retry_count = 0

        # Primary: Parallel AI Search API
        if settings.parallel_api_key:
            result = await _search_parallel(
                query, settings.parallel_api_key, num_results,
            )
            if result and not result.is_error:
                retry_count = (result.data or {}).get("retry_count", 0)
            if result.is_error:
                last_error = result.error_message
                logger.warning("parallel_search_failed", error=last_error)
                result = None

        # Fallback: Serper
        if result is None and settings.serper_api_key:
            result = await _search_serper(query, num_results, settings.serper_api_key)

        if result is None:
            result = ToolResult.error(
                "Web search not configured. No PARALLEL_API_KEY or SERPER_API_KEY set.",
                code="provider_error",
            )

        # Phase C telemetry: feed tool_invocation_audit so the
        # ``0-sites-returned" pattern is diagnosable from the audit
        # table when it happens in the field. Retry count surfaces
        # Parallel AI transient health at a glance.
        await record_invocation(
            ctx=ctx, tool_name="web_search",
            input_summary={
                "query": (query or "")[:120],
                "num_results": num_results,
                "provider": (result.data or {}).get("provider") if not result.is_error else None,
                "total_results": (result.data or {}).get("total_results", 0) if not result.is_error else 0,
                "parallel_fallback_used": (
                    settings.parallel_api_key and (result.data or {}).get("provider") == "serper"
                ),
                "retry_count": retry_count,
            },
            duration_ms=int((perf_counter() - start) * 1000),
            outcome=(
                OUTCOME_OK if not result.is_error
                and (result.data or {}).get("total_results", 0) > 0
                else OUTCOME_SOFT_FAIL if not result.is_error
                else OUTCOME_HARD_FAIL
            ),
            error=result.error_message if result.is_error else last_error,
        )

        return result


# ---------------------------------------------------------------------------
# Unified result row helpers
# ---------------------------------------------------------------------------

def _domain_of(url: str) -> str:
    if not url:
        return ""
    try:
        return urlparse(url).netloc
    except Exception:
        return ""


def _excerpt_to_snippet(excerpts: list, fallback: str = "") -> str:
    """Collapse the first excerpt into a one-line snippet for the
    unified ``snippet`` field. Keeps ``excerpts`` as the rich
    long-form payload; ``snippet`` is for UI preview rendering."""
    if excerpts:
        text = str(excerpts[0])
        return text[:500].replace("\n", " ").strip()
    return (fallback or "")[:500]


# ---------------------------------------------------------------------------
# Parallel AI (primary)
# ---------------------------------------------------------------------------

_PARALLEL_RETRY_DELAYS = (0.5, 1.0, 2.0)  # exponential; 3 attempts total
_PARALLEL_RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}


def _is_parallel_retryable(exc: Exception) -> bool:
    """True when the Parallel AI exception looks like a transient —
    5xx/408/429 HTTP, network timeout, connection error. Auth +
    validation (4xx other than 408/429) fail fast."""
    status = getattr(exc, "status_code", None)
    if status in _PARALLEL_RETRYABLE_STATUS:
        return True
    name = type(exc).__name__.lower()
    if any(kw in name for kw in ("timeout", "connection", "network")):
        return True
    return False


async def _search_parallel(
    query: str, api_key: str, num_results: int = 10,
) -> ToolResult:
    """Search via Parallel AI Search API.

    Retries up to 3 times with 0.5s / 1s / 2s backoff on transient
    errors (5xx, 429, network). Non-retryable errors (auth, validation)
    fail fast on the first attempt.
    """
    try:
        import asyncio
        from parallel import Parallel
    except ImportError:
        return ToolResult.error(
            "Parallel AI SDK not installed (pip install parallel-web)",
            code="provider_error",
        )

    client = Parallel(api_key=api_key)
    last_exc: Exception | None = None
    attempts = 1 + len(_PARALLEL_RETRY_DELAYS)
    for attempt in range(attempts):
        try:
            search = await asyncio.to_thread(
                client.beta.search,
                objective=query,
                search_queries=[query],
                mode="fast",
                max_results=min(num_results, 20),
                excerpts={"max_chars_per_result": 3000},
            )
            results: list[dict[str, Any]] = []
            summary_parts: list[str] = []

            for item in search.results:
                url = getattr(item, "url", "") or ""
                title = getattr(item, "title", "") or ""
                excerpts = getattr(item, "excerpts", []) or []
                publish_date = getattr(item, "publish_date", None)
                clean_excerpts = [str(e)[:500] for e in excerpts][:3]

                row = {
                    "type": "organic",
                    "title": title,
                    "url": url,
                    "domain": _domain_of(url),
                    "snippet": _excerpt_to_snippet(clean_excerpts),
                    "excerpts": clean_excerpts,
                    "date": str(publish_date) if publish_date else None,
                }
                results.append(row)

                summary_parts.append(f"[{len(results)}] {title} — {url}")
                if clean_excerpts:
                    summary_parts.append(f"    {clean_excerpts[0][:300]}")

            return ToolResult.success({
                "query": query,
                "results": results,
                "total_results": len(results),
                "summary": (
                    "\n".join(summary_parts) if summary_parts
                    else "No results found."
                ),
                "provider": "parallel_ai",
                "retry_count": attempt,
            })
        except Exception as e:
            last_exc = e
            if not _is_parallel_retryable(e):
                logger.warning(
                    "parallel_search_nonretryable",
                    error=_redact(e), attempt=attempt,
                )
                break
            if attempt < len(_PARALLEL_RETRY_DELAYS):
                delay = _PARALLEL_RETRY_DELAYS[attempt]
                logger.info(
                    "parallel_search_retry",
                    attempt=attempt + 1, delay=delay,
                    error=_redact(e),
                )
                await asyncio.sleep(delay)
            else:
                logger.warning(
                    "parallel_search_exhausted",
                    attempts=attempts, error=_redact(e),
                )

    return ToolResult.error(
        "Parallel AI search failed after retries: "
        + (_redact(last_exc) if last_exc is not None else "unknown"),
        code="provider_error",
    )


# ---------------------------------------------------------------------------
# Serper (fallback)
# ---------------------------------------------------------------------------

async def _search_serper(query: str, num_results: int, api_key: str) -> ToolResult:
    """Fallback search via Serper.dev.

    Emits the same unified shape as the Parallel AI path. Knowledge
    graph + answer box entries are merged into ``results`` alongside
    organic hits, tagged via the ``type`` field so the frontend can
    render them differently.
    """
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                SERPER_URL,
                json={"q": query, "num": num_results},
                headers={
                    "X-API-KEY": api_key,
                    "Content-Type": "application/json",
                },
            )
            response.raise_for_status()
            data = response.json()

        results: list[dict[str, Any]] = []
        summary_parts: list[str] = []

        kg = data.get("knowledgeGraph")
        if kg:
            results.append({
                "type": "knowledge_graph",
                "title": kg.get("title", ""),
                "url": kg.get("website") or kg.get("link") or "",
                "domain": _domain_of(kg.get("website") or kg.get("link") or ""),
                "snippet": kg.get("description", ""),
                "excerpts": [kg.get("description", "")] if kg.get("description") else [],
                "date": None,
            })

        answer = data.get("answerBox")
        if answer:
            results.append({
                "type": "answer_box",
                "title": answer.get("title", ""),
                "url": answer.get("link", "") or "",
                "domain": _domain_of(answer.get("link", "") or ""),
                "snippet": answer.get("answer", answer.get("snippet", "")),
                "excerpts": [answer.get("answer", answer.get("snippet", ""))],
                "date": None,
            })

        for item in data.get("organic", [])[:num_results]:
            url = item.get("link", "") or ""
            title = item.get("title", "") or ""
            snippet = item.get("snippet", "") or ""
            results.append({
                "type": "organic",
                "title": title,
                "url": url,
                "domain": _domain_of(url),
                "snippet": snippet,
                "excerpts": [snippet] if snippet else [],
                "date": item.get("date"),
            })
            summary_parts.append(f"[{len(results)}] {title} — {url}")
            if snippet:
                summary_parts.append(f"    {snippet[:300]}")

        return ToolResult.success({
            "query": query,
            "results": results,
            "total_results": len(results),
            "summary": (
                "\n".join(summary_parts) if summary_parts
                else "No results found."
            ),
            "provider": "serper",
            # Serper is a one-shot call; ``retry_count`` is always 0
            # for shape parity with the Parallel AI branch.
            "retry_count": 0,
        })

    except httpx.HTTPStatusError as e:
        # HTTP status is safe; the response body / headers are not.
        logger.warning(
            "serper_http_status_error",
            status=e.response.status_code,
            error=_redact(e),
        )
        return ToolResult.error(
            f"Serper API error: {e.response.status_code}", code="provider_error",
        )
    except httpx.TimeoutException as e:
        logger.warning("serper_timeout", error=_redact(e))
        return ToolResult.error("Search timed out", code="timeout")
    except Exception as e:
        logger.warning("serper_failed", error=_redact(e))
        return ToolResult.error(
            f"Serper search failed: {_redact(e)}",
            code="provider_error",
        )
