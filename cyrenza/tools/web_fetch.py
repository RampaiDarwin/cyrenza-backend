"""Full-page URL fetch tool (T11.P2).

Complements ``web_search``: agents use ``web_search`` to discover
candidates, then reach for ``web_fetch_url`` when a result's snippet
doesn't carry enough signal. The tool returns the full extracted
article text plus a citation marker shape that registers on the same
MARKER_REGISTRY as [PROV:...] and [WEB:...].

SSRF model
----------
Deployed environments require a controlled egress proxy. Application-side
validation is defense in depth and is applied before the initial request and
again before every redirect:

  * Scheme and port allowlist.
  * No URL credentials.
  * Resolve all IPv4 and IPv6 destinations and require public addresses.
  * Explicit timeout (10s default).
  * Max response size (5MB) enforced while streaming.
  * Max redirects (2), with every destination revalidated.
  * Per-tenant rate limit (reuses the web_search rate limiter so a
    research burst doesn't require two independent budgets).
  * Log redaction on provider exceptions (reuses ``_redact``).

Text extraction
---------------
trafilatura is preferred for cleanly-extracted article text. When it
fails (paywall, dynamic content, weird encoding), we fall back to
html2text and then to raw text. A parse failure is not a fetch
failure — we return ``text=""`` with ``parse_failed=True`` so the
agent can decide.

Cache
-----
Shares the Redis namespace with web_search (``cache:web_fetch:*``),
with a 24h TTL because full-page content is stable longer than
search-result snippets.
"""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
from datetime import UTC, datetime
from time import perf_counter
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
import structlog
from fastapi import HTTPException

from cyrenza.config import get_settings
from cyrenza.db import get_redis
from cyrenza.observability.metrics import record_web_fetch_outcome
from cyrenza.security.validators import validate_external_url
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult
from cyrenza.tools.web_search import (
    _check_web_search_rate_limit,
    _redact,
    _sanitize_snippet,
    _WebSearchRateLimitError,
)

logger = structlog.get_logger(__name__)


_SCHEME_ALLOWLIST = frozenset({"http", "https"})
_MAX_RESPONSE_BYTES = 5 * 1024 * 1024      # 5MB hard cap
_DEFAULT_TIMEOUT_S = 10.0
_MAX_REDIRECTS = 2
_CACHE_NAMESPACE = "cache:web_fetch"
_CACHE_TTL_S = 86_400                      # 24h


def _cache_key(url: str) -> str:
    h = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
    return f"{_CACHE_NAMESPACE}:{h}"


async def _cache_get(url: str) -> dict[str, Any] | None:
    try:
        redis = get_redis()
        raw = await redis.get(_cache_key(url))
    # rationale: web-fetch has an outer ToolResult.error boundary; per-attempt failures log + return partial result
    except Exception:
        return None
    if not raw:
        return None
    try:
        return json.loads(raw)
    # rationale: web-fetch has an outer ToolResult.error boundary; per-attempt failures log + return partial result
    except Exception:
        return None


async def _cache_set(url: str, payload: dict[str, Any]) -> None:
    try:
        redis = get_redis()
        await redis.set(_cache_key(url), json.dumps(payload), ex=_CACHE_TTL_S)
    # rationale: web-fetch has an outer ToolResult.error boundary; per-attempt failures log + return partial result
    except Exception:
        return


def _validate_url(url: str) -> str | None:
    """Perform non-network URL checks before rate limits and DNS resolution."""
    if not url or not isinstance(url, str):
        return "URL must be a non-empty string"
    try:
        parts = urlsplit(url.strip())
    # rationale: web-fetch has an outer ToolResult.error boundary; per-attempt failures log + return partial result
    except Exception:
        return "URL could not be parsed"
    if parts.scheme.lower() not in _SCHEME_ALLOWLIST:
        return f"Only http and https are allowed (got scheme={parts.scheme!r})"
    if not parts.netloc:
        return "URL has no host"
    if parts.username is not None or parts.password is not None:
        return "URL credentials are not allowed"
    try:
        port = parts.port
    except ValueError:
        return "URL contains an invalid port"
    if port is not None and port not in (80, 443):
        return "URL port is not allowed"
    hostname = (parts.hostname or "").rstrip(".").lower()
    if hostname == "localhost" or hostname.endswith(".localhost"):
        return "URL cannot target localhost"
    try:
        if not ipaddress.ip_address(hostname).is_global:
            return "URL cannot target private or internal networks"
    except ValueError:
        pass
    return None


def _extract_title_and_text(
    html_bytes: bytes, content_type: str,
) -> tuple[str, str, str | None, bool]:
    """Return ``(title, text, published_at, parse_failed)`` from raw
    HTML bytes. trafilatura preferred; html2text fallback; empty-text
    on double failure.

    ``published_at`` comes from trafilatura's metadata extraction when
    available, else ``None``. ``parse_failed`` is True when BOTH
    extractors returned empty — we still return whatever partial
    data we have so the caller can decide.
    """
    text = ""
    title = ""
    published_at: str | None = None
    parse_failed = True

    try:
        # trafilatura prefers a decoded string. It handles charset
        # sniffing internally for bytes input too.
        import trafilatura  # type: ignore[import-not-found]
        extracted = trafilatura.extract(
            html_bytes,
            include_comments=False,
            include_tables=True,
            output_format="txt",
            with_metadata=False,
        )
        if extracted:
            text = extracted.strip()
            parse_failed = False
        try:
            meta = trafilatura.extract_metadata(html_bytes)
            if meta is not None:
                title = (getattr(meta, "title", "") or "").strip()
                published_at = getattr(meta, "date", None)
        # rationale: web-fetch has an outer ToolResult.error boundary; per-attempt failures log + return partial result
        except Exception:
            pass
    except Exception:
        pass

    if not text:
        # html2text is a much simpler fallback. It won't strip nav
        # chrome, but it's better than nothing when trafilatura bails.
        try:
            import html2text  # type: ignore[import-not-found]
            converter = html2text.HTML2Text()
            converter.ignore_links = False
            converter.ignore_images = True
            converter.body_width = 0
            text = converter.handle(
                html_bytes.decode("utf-8", errors="replace")
            ).strip()
            if text:
                parse_failed = False
        # rationale: web-fetch has an outer ToolResult.error boundary; per-attempt failures log + return partial result
        except Exception:
            pass

    return title, text, published_at, parse_failed


def _build_fetch_marker(url: str, domain: str, accessed_date: str) -> str:
    """Emit a marker shape the artifact pipeline will register in
    T11.P5 as part of the FETCH/FACT family. For now it follows the
    WEB grammar so it's immediately parseable by the existing
    MARKER_REGISTRY registration of ``[WEB:...]``; once T11.P5 lands
    the grammar may evolve, but the url_hash / domain / date triple
    remains the stable identity."""
    from cyrenza.tools.artifact_synthesis.provenance import (
        compute_url_hash,
    )
    from cyrenza.tools.web_search import _etld_plus_one
    if not url:
        return ""
    url_hash = compute_url_hash(url)
    dom = _etld_plus_one(domain) or ""
    if not dom:
        return ""
    return f"[WEB:{url_hash}:{dom}:{accessed_date}]"


class WebFetchTool(BaseTool):
    """Fetch the full text of a URL. See module docstring."""

    @property
    def name(self) -> str:
        return "web_fetch_url"

    @property
    def description(self) -> str:
        return (
            "Fetch the FULL TEXT of a specific URL after using "
            "web_search to discover it. Returns the article body, "
            "title, domain, publication date (when available), and "
            "a citation_marker in [WEB:...] form. Use this when a "
            "web_search snippet doesn't carry enough signal to "
            "analyse — not as a replacement for web_search. "
            "URLs must be http(s); other schemes are rejected. "
            "Pages larger than 5MB are truncated. Fetches go through "
            "the same per-tenant rate limit as web_search. "
            "CITATIONS: paste the returned citation_marker verbatim "
            "after any claim drawn from this page."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": (
                        "Absolute http(s) URL to fetch. Must be a "
                        "result returned by a prior web_search call "
                        "or a URL the user explicitly provided."
                    ),
                },
                "max_chars": {
                    "type": "integer",
                    "description": (
                        "Cap on returned text length (default 10000). "
                        "Pages are fetched fully (up to 5MB) then "
                        "truncated. Use a larger value for long-form "
                        "articles you need to analyse in depth."
                    ),
                    "default": 10_000,
                },
            },
            "required": ["url"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        url = (args.get("url") or "").strip()
        max_chars = int(args.get("max_chars") or 10_000)
        max_chars = max(1_000, min(max_chars, 100_000))

        # Cheap shape validation runs before rate limits and DNS resolution.
        problem = _validate_url(url)
        if problem:
            record_web_fetch_outcome(outcome="blocked_proxy")
            return ToolResult.error(problem, code=ErrorCode.VALIDATION)

        # Reuse the web_search rate limiter so a research burst has
        # one budget, not two. Burns the same tenant RPM bucket.
        try:
            await _check_web_search_rate_limit(ctx.tenant_id)
        except _WebSearchRateLimitError as exc:
            record_web_fetch_outcome(outcome="blocked_proxy")
            code = (
                ErrorCode.RATE_LIMIT_TENANT
                if exc.reason == "tenant_rpm"
                else ErrorCode.RATE_LIMIT_DAILY
            )
            return ToolResult.error(
                f"web_fetch rate limit exceeded ({exc.reason}). "
                "Wait before retrying or raise the tenant quota.",
                code=code,
            )

        try:
            await asyncio.to_thread(validate_external_url, url)
        except HTTPException as exc:
            record_web_fetch_outcome(outcome="blocked_proxy")
            return ToolResult.error(
                str(exc.detail),
                code=ErrorCode.PERMISSION,
            )

        # Cache only after the destination passes the current policy.
        cached = await _cache_get(url)
        if cached is not None:
            out = dict(cached)
            out["text"] = (out.get("text") or "")[:max_chars]
            record_web_fetch_outcome(outcome="success")
            return ToolResult.success(out)

        start = perf_counter()
        settings = get_settings()
        proxy = getattr(settings, "outbound_http_proxy", None)
        current_url = url

        try:
            async with httpx.AsyncClient(
                timeout=_DEFAULT_TIMEOUT_S,
                follow_redirects=False,
                proxy=proxy,
                headers={
                    # Identify ourselves without fingerprinting the
                    # tenant. ``Cyrenza-ResearchAgent`` is stable.
                    "User-Agent": "Cyrenza-ResearchAgent/1.0",
                    "Accept": (
                        "text/html,application/xhtml+xml,"
                        "application/xml;q=0.9,*/*;q=0.8"
                    ),
                },
            ) as client:
                content = b""
                content_type = ""

                for redirect_count in range(_MAX_REDIRECTS + 1):
                    await asyncio.to_thread(validate_external_url, current_url)

                    async with client.stream("GET", current_url) as resp:
                        if resp.is_redirect:
                            location = resp.headers.get("location")
                            if not location:
                                return ToolResult.error(
                                    "Fetch redirect has no destination",
                                    code=ErrorCode.PROVIDER,
                                )
                            if redirect_count >= _MAX_REDIRECTS:
                                return ToolResult.error(
                                    "Fetch exceeded redirect limit",
                                    code=ErrorCode.PROVIDER,
                                )
                            current_url = urljoin(current_url, location)
                            continue

                        if resp.status_code >= 400:
                            record_web_fetch_outcome(outcome="blocked_proxy")
                            return ToolResult.error(
                                f"Fetch returned HTTP {resp.status_code}",
                                code=ErrorCode.PROVIDER,
                            )

                        raw_length = resp.headers.get("content-length")
                        if raw_length:
                            try:
                                if int(raw_length) > _MAX_RESPONSE_BYTES:
                                    record_web_fetch_outcome(outcome="too_large")
                                    return ToolResult.error(
                                        f"Page exceeds {_MAX_RESPONSE_BYTES // 1_000_000}MB limit",
                                        code=ErrorCode.PROVIDER,
                                    )
                            except ValueError:
                                pass

                        body = bytearray()
                        async for chunk in resp.aiter_bytes():
                            body.extend(chunk)
                            if len(body) > _MAX_RESPONSE_BYTES:
                                record_web_fetch_outcome(outcome="too_large")
                                return ToolResult.error(
                                    f"Page exceeds {_MAX_RESPONSE_BYTES // 1_000_000}MB limit",
                                    code=ErrorCode.PROVIDER,
                                )
                        content = bytes(body)
                        content_type = resp.headers.get("content-type", "")
                        break
        except httpx.TimeoutException as exc:
            logger.warning("web_fetch_timeout", url=url, error=_redact(exc))
            record_web_fetch_outcome(outcome="timeout")
            return ToolResult.error("Fetch timed out", code=ErrorCode.TIMEOUT)
        except httpx.ProxyError as exc:
            # Sidecar proxy rejected — either a metadata endpoint,
            # RFC1918, or a DNS-rebind attempt. Safety positive.
            logger.warning("web_fetch_proxy_blocked", url=url, error=_redact(exc))
            record_web_fetch_outcome(outcome="blocked_proxy")
            return ToolResult.error(
                "Egress proxy refused the request. The URL may "
                "point at an internal or disallowed host.",
                code=ErrorCode.PERMISSION,
            )
        except HTTPException as exc:
            logger.warning(
                "web_fetch_ssrf_blocked",
                url=current_url,
                reason=str(exc.detail),
            )
            record_web_fetch_outcome(outcome="blocked_proxy")
            return ToolResult.error(
                str(exc.detail),
                code=ErrorCode.PERMISSION,
            )
        # rationale: web-fetch has an outer ToolResult.error boundary; per-attempt failures log + return partial result
        except Exception as exc:
            logger.warning("web_fetch_failed", url=url, error=_redact(exc))
            record_web_fetch_outcome(outcome="parse_failed")
            return ToolResult.error(
                f"Fetch failed: {_redact(exc)}",
                code=ErrorCode.PROVIDER,
            )

        title_raw, text_raw, published_at, parse_failed = _extract_title_and_text(
            content, content_type,
        )
        if parse_failed:
            record_web_fetch_outcome(outcome="parse_failed")
        else:
            record_web_fetch_outcome(outcome="success")

        # Apply the prompt-injection filter to both title and body
        # before handing to the LLM — identical policy to web_search
        # snippets.
        title = _sanitize_snippet(title_raw, limit=500)
        text = _sanitize_snippet(text_raw, limit=max_chars * 2)[:max_chars]

        final_url = current_url
        domain = urlsplit(final_url).hostname or ""
        accessed_date = datetime.now(UTC).strftime("%Y-%m-%d")
        citation_marker = _build_fetch_marker(final_url, domain, accessed_date)

        payload: dict[str, Any] = {
            "url": final_url,
            "domain": domain,
            "title": title,
            "text": text,
            "published_at": published_at,
            "accessed_at": accessed_date,
            "citation_marker": citation_marker,
            "parse_failed": parse_failed,
            "fetch_duration_ms": int((perf_counter() - start) * 1000),
        }
        await _cache_set(url, payload)
        return ToolResult.success(payload)
