"""Web search tool — Parallel AI (primary) + Serper (fallback).

Unified response shape (Tranche 6 polish, scaffolding removed in
Tranche 7; Remediation Phase 3 adds ``citation_marker``):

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
                "citation_marker": str,  # [WEB:url_hash:domain:YYYY-MM-DD]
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

**Remediation Phase 3 citation markers** — every result row carries a
``citation_marker`` field suitable for the agent to paste into an
artifact body. The marker has the shape
``[WEB:url_hash:domain:YYYY-MM-DD]`` where ``url_hash`` is the first
12 hex chars of sha256(normalized_url) and ``YYYY-MM-DD`` is the
access date (today in UTC). Empty URLs produce an empty marker —
those rows are skipped by the agent.
"""

from __future__ import annotations

import re
from datetime import UTC
from time import perf_counter
from typing import Any
from urllib.parse import urlparse

import httpx
import structlog

from cyrenza.config import get_settings
from cyrenza.tools._web_search_cache import cache_get as _cache_get
from cyrenza.tools._web_search_cache import cache_set as _cache_set
from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult

logger = structlog.get_logger(__name__)

SERPER_URL = "https://google.serper.dev/search"
PARALLEL_SEARCH_URL = "https://api.parallel.ai/v1beta/search"


# T11.P1 — URL canonicalisation + dedup. Tracking parameters
# (utm_*, ref, fbclid, gclid, mc_eid, _hsenc, ...) change per-share
# but not per-resource; the same article syndicated via different
# channels produces different URL strings but the same content. We
# normalise before fingerprinting so the deduper collapses them.
_TRACKING_PARAM_PREFIXES = ("utm_", "_hsenc", "mc_")
_TRACKING_PARAM_EXACT = frozenset({
    "ref", "refid", "ref_src", "ref_url",
    "fbclid", "gclid", "yclid", "mc_eid", "igshid",
    "spm", "share", "share_id", "src", "source",
})


def _canonicalize_url(url: str) -> str:
    """Strip tracking parameters and the fragment; lowercase the
    host. Two URLs that differ only in share-tracking noise hash
    identically after this pass. Never raises; returns ``url`` as-is
    on parse failure so a malformed input can't crash the deduper."""
    if not url:
        return ""
    try:
        from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
        parts = urlsplit(url.strip())
    # rationale: web-search backend dispatch — fall back to secondary backend rather than crash the tool
    except Exception:
        return url
    host = (parts.netloc or "").lower()
    try:
        pairs = parse_qsl(parts.query, keep_blank_values=False)
    # rationale: web-search backend dispatch — fall back to secondary backend rather than crash the tool
    except Exception:
        pairs = []
    kept = [
        (k, v) for k, v in pairs
        if k not in _TRACKING_PARAM_EXACT
        and not any(k.startswith(p) for p in _TRACKING_PARAM_PREFIXES)
    ]
    # Sort so query-param reordering doesn't defeat the dedup key.
    kept.sort()
    cleaned_query = urlencode(kept, doseq=True)
    # Drop fragment unconditionally — it's client-side navigation.
    return urlunsplit(
        (parts.scheme.lower(), host, parts.path, cleaned_query, ""),
    )


def _title_tokens(title: str) -> set[str]:
    """Token set for title-similarity dedup. Lowercase, keep
    alphanumeric tokens of length ≥ 3 (drops stopwords like
    'the', 'of', 'a'). Good enough for Jaccard over news-headline
    duplicates without a proper NLP dep."""
    if not title:
        return set()
    out: set[str] = set()
    for tok in re.split(r"[^A-Za-z0-9]+", title.lower()):
        if len(tok) >= 3:
            out.add(tok)
    return out


def _dedup_results(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collapse same-URL and near-duplicate-title hits while
    preserving domain diversity. Runs in O(N^2) on the tiny N
    (≤ 20 results) that the tool returns — no data structure
    magic needed.

    Rules:
      1. Same canonical URL → keep the first, drop the rest.
      2. Same (domain, title tokens with Jaccard ≥ 0.9) → keep
         first, drop rest. Cross-domain matches with equally high
         similarity are KEPT because domain diversity is itself a
         quality signal for the reader.
    """
    if not results:
        return results
    out: list[dict[str, Any]] = []
    seen_canonical_urls: set[str] = set()
    # (domain, frozenset(tokens)) -> first_index_in_out
    seen_same_domain_titles: list[tuple[str, set[str]]] = []
    collapsed = 0
    for r in results:
        url = r.get("url") or ""
        canonical = _canonicalize_url(url)
        if canonical and canonical in seen_canonical_urls:
            collapsed += 1
            continue
        domain = (r.get("domain") or "").lower()
        tokens = _title_tokens(r.get("title") or "")
        is_near_dup_same_domain = False
        for prior_domain, prior_tokens in seen_same_domain_titles:
            if prior_domain != domain or not tokens or not prior_tokens:
                continue
            intersection = len(tokens & prior_tokens)
            union = len(tokens | prior_tokens)
            if union and (intersection / union) >= 0.9:
                is_near_dup_same_domain = True
                break
        if is_near_dup_same_domain:
            collapsed += 1
            continue
        out.append(r)
        if canonical:
            seen_canonical_urls.add(canonical)
        if domain and tokens:
            seen_same_domain_titles.append((domain, tokens))

    if collapsed:
        try:
            from cyrenza.observability.metrics import (
                record_web_search_dedup_collapsed,
            )
            record_web_search_dedup_collapsed(collapsed)
        # rationale: web-search backend dispatch — fall back to secondary backend rather than crash the tool
        except Exception:
            pass
    return out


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
            "use vault_search for internal documents. "
            "EFFICIENCY: Use broad queries that cover multiple sub-topics rather than "
            "one narrow search per question. For a research briefing, 2-4 well-crafted "
            "searches beat 10+ narrow ones. Set num_results=15-20 for comprehensive coverage. "
            "BACKEND: pass ``search_backend`` to route the query to a specialist "
            "source — ``regulatory`` for SEC EDGAR + Federal Register (US filings + "
            "notices). Default is ``general`` (Parallel AI + Serper fallback). When in "
            "doubt use ``general``; use ``regulatory`` when your question is clearly "
            "about a US filing or notice. "
            "CITATIONS: each result row includes a ``citation_marker`` field (format "
            "``[WEB:url_hash:domain:YYYY-MM-DD]``). When you later write an artifact, paste "
            "the marker verbatim immediately after any claim drawn from that result — the "
            "synthesis pipeline renders it into a ``Web Sources`` appendix with clickable "
            "links. Do NOT fabricate markers; only use the exact strings returned in "
            "``citation_marker``."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        # T11.P3 — enum populated from the BACKEND_REGISTRY so adding
        # a new backend is registration-only, no schema edit.
        from cyrenza.tools._backends import (
            BACKEND_REGISTRY,
            register_default_backends,
        )
        register_default_backends()
        backend_intents = list(BACKEND_REGISTRY.intents())
        if not backend_intents:
            # Defensive — the registry ships with ``general`` at
            # minimum. If the import chain broke, exposing an empty
            # enum would crash the tool-schema serialiser, so fall
            # back to a single-element list.
            backend_intents = ["general"]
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
                "search_backend": {
                    "type": "string",
                    "description": (
                        "Which specialist backend to route the query "
                        "through. Default ``general`` (Parallel AI + "
                        "Serper fallback). See tool description for "
                        "per-intent guidance."
                    ),
                    "enum": backend_intents,
                    "default": "general",
                },
            },
            "required": ["query"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        from cyrenza.tools.tool_audit import (
            OUTCOME_HARD_FAIL,
            OUTCOME_OK,
            OUTCOME_SOFT_FAIL,
            record_invocation,
        )

        query = args["query"]
        num_results = min(args.get("num_results", 10), 20)
        settings = get_settings()

        start = perf_counter()
        last_error: str | None = None
        result: ToolResult | None = None
        retry_count = 0

        # Remediation Phase 5 (B1) — per-tenant rate limit before
        # any provider call is made. Cheapest place to reject a
        # flood. Failure here never bleeds into partial provider
        # spend.
        try:
            await _check_web_search_rate_limit(ctx.tenant_id)
        except _WebSearchRateLimitError as exc:
            await record_invocation(
                ctx=ctx, tool_name="web_search",
                input_summary={
                    "query": (query or "")[:120],
                    "num_results": num_results,
                    "rate_limit_reason": exc.reason,
                },
                duration_ms=int((perf_counter() - start) * 1000),
                outcome=OUTCOME_SOFT_FAIL,
                error=f"rate_limit:{exc.reason}",
            )
            # Remediation Phase 5.5 — map the reason onto the
            # canonical ErrorCode taxonomy so dashboards can split
            # tenant-RPM from tenant-daily budget failures.
            _code = (
                ErrorCode.RATE_LIMIT_TENANT if exc.reason == "tenant_rpm"
                else ErrorCode.RATE_LIMIT_DAILY
            )
            return ToolResult.error(
                "Web search rate limit exceeded "
                f"({exc.reason}). Wait before retrying or raise "
                "the tenant's quota via admin settings.",
                code=_code,
            )

        # T11.P3 — intent dispatch via BACKEND_REGISTRY.
        # ``search_backend`` is an enum the agent declares in args;
        # when absent, the industry-default map picks a smart
        # fallback based on ctx.agent_industry (e.g. finance →
        # regulatory). Unknown / invalid intents fall through to
        # ``general`` with a log line.
        from cyrenza.tools._backends import (
            BACKEND_REGISTRY,
            register_default_backends,
            resolve_default_backend,
        )
        register_default_backends()
        _explicit = args.get("search_backend")
        if _explicit:
            _requested_intent = str(_explicit).strip().lower()
        else:
            # Industry-default steering. Agent industry lives on ToolContext
            # (set by the calling agent's spec); unknown industry → general.
            _requested_intent = resolve_default_backend(ctx.agent_industry)
        _backend_entry = BACKEND_REGISTRY.get(_requested_intent)
        if _backend_entry is None:
            logger.info(
                "web_search_unknown_intent",
                requested=_requested_intent,
                falling_back_to="general",
            )
            _backend_entry = BACKEND_REGISTRY.get("general")
            _requested_intent = "general"
        if _backend_entry is None:
            return ToolResult.error(
                "No web-search backend is configured",
                code=ErrorCode.PROVIDER,
            )
        _backend = _requested_intent

        # T11.P1 — cache hop. Cache key is keyed on (query, backend,
        # num_results), so switching backends gives each its own
        # cache slot. Hit replays the dict payload verbatim;
        # miss / Redis-down falls through to the live backend.
        cached = await _cache_get(
            query, backend=_backend, num_results=num_results,
        )
        if cached is not None:
            await record_invocation(
                ctx=ctx, tool_name="web_search",
                input_summary={
                    "query": (query or "")[:120],
                    "num_results": num_results,
                    "provider": cached.get("provider"),
                    "total_results": cached.get("total_results", 0),
                    "cache_hit": True,
                    "retry_count": 0,
                    "search_backend": _backend,
                },
                duration_ms=int((perf_counter() - start) * 1000),
                outcome=OUTCOME_OK,
                error=None,
            )
            return ToolResult.success(
                {**cached, "retry_count": 0},
                preview_text=_build_web_search_preview(
                    cached, retry_count=0, cache_hit=True,
                ),
            )

        # Dispatch to the selected backend. ``search_fn`` returns the
        # unified ToolResult shape every backend emits.
        result = await _backend_entry.search_fn(query, num_results)
        if result and not result.is_error:
            retry_count = (result.data or {}).get("retry_count", 0)

        # T11.P1 — dedup + URL canonicalisation. Runs before the
        # cache write so the cached payload already reflects the
        # deduped shape. Errors here are swallowed and the raw
        # result set survives unchanged.
        if not result.is_error and isinstance(result.data, dict):
            try:
                _deduped = _dedup_results(result.data.get("results") or [])
                result.data["results"] = _deduped
                result.data["total_results"] = len(_deduped)
            # rationale: web-search backend dispatch — fall back to secondary backend rather than crash the tool
            except Exception as _dedup_err:
                logger.warning(
                    "web_search_dedup_failed", error=_redact(_dedup_err),
                )

        # T11.P4 — annotate each result with its trust_tier so
        # downstream renderers can show a badge ("primary",
        # "secondary", etc.) and so ArtifactProvenanceRow.
        # provenance_detail carries the tier for the Sources
        # appendix. Fail-open on any error — trust annotation is
        # never load-bearing for correctness.
        if not result.is_error and isinstance(result.data, dict):
            try:
                await _annotate_trust_tiers(
                    result.data.get("results") or [],
                    industry=ctx.agent_industry,
                    tenant_id=ctx.tenant_id,
                    db=ctx.db,
                )
            # rationale: web-search backend dispatch — fall back to secondary backend rather than crash the tool
            except Exception as _trust_err:
                logger.warning(
                    "web_search_trust_annotation_failed",
                    error=_redact(_trust_err),
                )

        # T11.P1 — persist to cache on successful provider response
        # (skip on error so transient failures don't poison the key).
        if not result.is_error and isinstance(result.data, dict):
            try:
                await _cache_set(
                    query, result.data,
                    backend=_backend, num_results=num_results,
                )
            # rationale: web-search backend dispatch — fall back to secondary backend rather than crash the tool
            except Exception as _cache_err:
                logger.warning(
                    "web_search_cache_set_failed",
                    error=_redact(_cache_err),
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

        # Phase D — surface result count + retry/fallback context on
        # the chip so the user sees "12 results via Serper (Parallel
        # AI 3 retries failed)" rather than guessing whether anything
        # came back.
        if not result.is_error and isinstance(result.data, dict):
            result.preview_text = _build_web_search_preview(
                result.data, retry_count=retry_count, cache_hit=False,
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
    # rationale: web-search backend dispatch — fall back to secondary backend rather than crash the tool
    except Exception:
        return ""


def _build_web_search_preview(
    data: dict,
    *,
    retry_count: int,
    cache_hit: bool,
) -> str | None:
    """Phase D (2026-05-15) — web_search preview-text generator.

    Surfaces a one-line summary on the tool_result chip:
      * 0 hits → ``"0 results"`` (silent-failure signal the user can see)
      * cache hit → ``"N results · cached"``
      * Parallel AI fallback to Serper → ``"N results via Serper"``
      * retries on Parallel AI → ``"N results · 3 retries"``
      * primary success → ``"N results · top: foo.com, bar.com, baz.com"``
    """
    if not isinstance(data, dict):
        return None
    try:
        results = data.get("results") or []
        count = len(results)
        provider = (data.get("provider") or "").strip()
    # rationale: chip preview is best-effort; fall back to no preview on unexpected shape
    except Exception:
        return None
    if count == 0:
        if retry_count:
            return f"0 results · {retry_count} retr" + ("ies" if retry_count != 1 else "y")
        return "0 results"
    bits: list[str] = [
        f"{count} result" + ("s" if count != 1 else "")
    ]
    if cache_hit:
        bits.append("cached")
    elif provider and provider != "parallel":
        bits.append(f"via {provider.title()}")
    if retry_count:
        bits.append(
            f"{retry_count} retr" + ("ies" if retry_count != 1 else "y")
        )
    # Top-3 domain hints — keep within the 120-char ceiling.
    if not cache_hit:
        domains: list[str] = []
        for r in results[:3]:
            if isinstance(r, dict):
                d = (r.get("domain") or _domain_of(r.get("url") or "")).strip()
                if d:
                    domains.append(d[:24])
        if domains:
            bits.append("top: " + ", ".join(domains))
    return " · ".join(bits)


def _excerpt_to_snippet(excerpts: list, fallback: str = "") -> str:
    """Collapse the first excerpt into a one-line snippet for the
    unified ``snippet`` field. Keeps ``excerpts`` as the rich
    long-form payload; ``snippet`` is for UI preview rendering."""
    if excerpts:
        text = str(excerpts[0])
        return text[:500].replace("\n", " ").strip()
    return (fallback or "")[:500]


async def _annotate_trust_tiers(
    results: list[dict[str, Any]],
    *,
    industry: str | None,
    tenant_id: str | None,
    db: Any,
) -> None:
    """T11.P4 — walk a result set and stamp ``trust_tier`` +
    ``trust_label`` on each row. In-place mutation; returns nothing.

    Lookup uses :func:`resolve_trust_tier` which consults the
    per-tenant override table first and falls back to the
    industry-default :data:`TRUST_MAP`. Also ticks
    ``cyrenza_web_search_trust_tier_distribution{tier}`` per result
    so dashboards can chart the trust quality of agent citations.
    """
    from cyrenza.tools._backends._trust import tier_label
    from cyrenza.tools._backends._trust_resolver import resolve_trust_tier

    try:
        from cyrenza.observability.metrics import (
            record_web_search_trust_tier,
        )
    # rationale: web-search backend dispatch — fall back to secondary backend rather than crash the tool
    except Exception:
        record_web_search_trust_tier = None  # type: ignore[assignment]

    for row in results:
        domain_raw = row.get("domain") or ""
        domain = _etld_plus_one(domain_raw)
        tier = await resolve_trust_tier(
            domain, industry=industry, tenant_id=tenant_id, db=db,
        )
        row["trust_tier"] = tier
        row["trust_label"] = tier_label(tier)
        if record_web_search_trust_tier is not None:
            try:
                record_web_search_trust_tier(
                    tier=f"tier_{tier}" if tier < 4 else "untrusted",
                )
            # rationale: web-search backend dispatch — fall back to secondary backend rather than crash the tool
            except Exception:
                pass


async def _dispatch_general_search(
    query: str, num_results: int,
) -> ToolResult:
    """Parallel AI primary + Serper fallback. Called by the
    ``general`` backend in :mod:`cyrenza.tools._backends.general`.
    """
    settings = get_settings()
    result: ToolResult | None = None
    denied: list[str] = []

    from cyrenza.llm.usage import ProviderAccountingUnavailableError
    from cyrenza.security.ai_egress import AIEgressDeniedError

    if settings.parallel_api_key:
        try:
            parallel_result = await _search_parallel(
                query, settings.parallel_api_key, num_results,
            )
            if parallel_result and not parallel_result.is_error:
                result = parallel_result
            else:
                logger.warning(
                    "parallel_search_failed",
                    error=getattr(parallel_result, "error_message", None),
                )
        except AIEgressDeniedError:
            denied.append("parallel_ai")
        except ProviderAccountingUnavailableError:
            return ToolResult.error("Research could not establish its usage record.", code=ErrorCode.PERMISSION)

    if result is None and settings.serper_api_key:
        try:
            result = await _search_serper(
                query, num_results, settings.serper_api_key,
            )
        except AIEgressDeniedError:
            denied.append("serper")
        except ProviderAccountingUnavailableError:
            return ToolResult.error("Research could not establish its usage record.", code=ErrorCode.PERMISSION)

    if result is None:
        if denied:
            result = ToolResult.error(
                "No configured search provider is approved for this firm.",
                code=ErrorCode.PERMISSION,
            )
        else:
            result = ToolResult.error(
                "Web search not configured. Set PARALLEL_API_KEY "
                "or SERPER_API_KEY.",
                code=ErrorCode.PROVIDER,
            )
    return result


def _etld_plus_one(domain: str) -> str:
    """Best-effort eTLD+1 extraction — lowercase the host and drop
    www / m prefixes. Not a full public-suffix-list implementation
    (we don't need perfect accuracy; citation markers remain stable
    as long as the same URL yields the same domain consistently).
    """
    if not domain:
        return ""
    d = domain.lower().strip()
    if d.startswith("www."):
        d = d[4:]
    elif d.startswith("m."):
        d = d[2:]
    # Drop any port the urlparse returned.
    if ":" in d:
        d = d.split(":", 1)[0]
    return d


def _build_citation_marker(url: str, domain: str, date: str) -> str:
    """Assemble ``[WEB:url_hash:domain:YYYY-MM-DD]`` for a search
    result. Returns the empty string when URL is missing (caller
    should drop the field so the LLM doesn't see a degenerate
    ``[WEB::_:...]`` it might hallucinate off).

    ``date`` is the access date (today UTC) — we emit it at search
    time so the auditor can time-bound the citation even if the
    remote page changes.
    """
    from cyrenza.tools.artifact_synthesis.provenance import compute_url_hash
    if not url:
        return ""
    url_hash = compute_url_hash(url)
    dom = _etld_plus_one(domain) or _domain_of(url)
    if not dom:
        return ""
    return f"[WEB:{url_hash}:{dom}:{date}]"


def _today_iso() -> str:
    """UTC access-date for citation markers, ISO-8601 YYYY-MM-DD.
    Broken out so tests can monkeypatch it deterministically."""
    from datetime import datetime
    return datetime.now(UTC).strftime("%Y-%m-%d")


def _build_fact_marker(fact_text: str, source_domain: str, kind: str) -> str:
    """T11.P5 — assemble ``[FACT:fact_id:source_id:kind]`` for a
    structured-fact result (Serper knowledgeGraph / answerBox /
    aggregate). ``kind`` must be one of the grammar's accepted
    values; returns the empty string on missing inputs so the
    caller drops the field rather than emitting a broken marker."""
    from cyrenza.tools.artifact_synthesis.provenance import compute_fact_id
    if not fact_text or not source_domain or not kind:
        return ""
    if kind not in ("knowledge_graph", "answer_box", "aggregate"):
        return ""
    fact_id = compute_fact_id(fact_text)
    source_id = _etld_plus_one(source_domain) or source_domain.lower()
    if not fact_id or not source_id:
        return ""
    return f"[FACT:{fact_id}:{source_id}:{kind}]"


# ---------------------------------------------------------------------------
# Remediation Phase 5 (B1) — per-tenant rate limiting.
#
# Two buckets per tenant:
#   * RPM (short-window fairness; keeps one noisy workflow from
#     starving other tenants on the shared provider quota).
#   * Daily (cost control).
#
# Reuses cyrenza.app_utils.check_rate_limit (Redis INCR + EXPIRE).
# The HTTPException raised by that helper is caught here and
# converted into a ToolResult.error so tool callers get a structured
# failure shape — the HTTP path belongs to the middleware, not the
# tool.
# ---------------------------------------------------------------------------


class _WebSearchRateLimitError(Exception):
    """Internal signal — converted to ToolResult.error at execute boundary."""
    def __init__(self, reason: str):
        self.reason = reason  # tenant_rpm | tenant_daily
        super().__init__(reason)


async def _check_web_search_rate_limit(tenant_id: str | None) -> None:
    """Raise :class:`_WebSearchRateLimitError` if the tenant has
    exhausted either the per-minute or per-day web_search budget."""
    if not tenant_id:
        # No tenant (local / fixture): skip rate limiting.
        return
    from cyrenza.app_utils import check_rate_limit
    settings = get_settings()
    # Per-minute bucket (60s window).
    try:
        await check_rate_limit(
            f"web_search:tenant:{tenant_id}",
            settings.web_search_rpm_per_tenant,
            60,
        )
    # rationale: web-search backend dispatch — fall back to secondary backend rather than crash the tool
    except Exception as exc:
        # check_rate_limit raises HTTPException on breach. Detect by
        # status_code to avoid importing the HTTPException class and
        # catching every other exception too.
        if getattr(exc, "status_code", None) == 429:
            try:
                from cyrenza.observability.metrics import (
                    record_web_search_rate_limit_block,
                )
                record_web_search_rate_limit_block(reason="tenant_rpm")
            # rationale: web-search backend dispatch — fall back to secondary backend rather than crash the tool
            except Exception:
                pass
            raise _WebSearchRateLimitError("tenant_rpm") from None
        # Any other error — Redis down, etc. — fail open per the
        # underlying helper's contract (it already swallows).
    # Daily bucket (86400s window).
    try:
        await check_rate_limit(
            f"web_search:daily:{tenant_id}",
            settings.web_search_daily_cap_per_tenant,
            86_400,
        )
    # rationale: web-search backend dispatch — fall back to secondary backend rather than crash the tool
    except Exception as exc:
        if getattr(exc, "status_code", None) == 429:
            try:
                from cyrenza.observability.metrics import (
                    record_web_search_rate_limit_block,
                )
                record_web_search_rate_limit_block(reason="tenant_daily")
            # rationale: web-search backend dispatch — fall back to secondary backend rather than crash the tool
            except Exception:
                pass
            raise _WebSearchRateLimitError("tenant_daily") from None


# ---------------------------------------------------------------------------
# Remediation Phase 5 (B3) — snippet prompt-injection filter.
#
# Web results flow into the LLM as tool results. Unsanitised content
# from a hostile page can embed instructions the model may follow.
# We defer to cyrenza.security.prompt_guard.sanitize_user_input for
# the base pattern set and wrap each snippet before it ships.
# ---------------------------------------------------------------------------


def _sanitize_snippet(text: str, limit: int = 500) -> str:
    """Strip known prompt-injection delimiters and cap length. Returns
    the cleaned string; original is never mutated. Safe to call on
    ``None`` or empty input."""
    if not text:
        return ""
    try:
        from cyrenza.security.prompt_guard import sanitize_user_input
        cleaned = sanitize_user_input(str(text))
    # rationale: web-search backend dispatch — fall back to secondary backend rather than crash the tool
    except Exception:
        # Sanitiser failure must never drop the snippet — the
        # worst-case fallback is the original, length-capped.
        cleaned = str(text)
    # Collapse newlines so the snippet still reads as a one-liner in
    # summary output.
    cleaned = cleaned.replace("\r", " ").replace("\n", " ")
    return cleaned[:limit]


# ---------------------------------------------------------------------------
# Parallel AI (primary)
# ---------------------------------------------------------------------------

_PARALLEL_RETRY_DELAYS = (0.5, 1.0, 2.0)  # initial call plus 3 retries
_PARALLEL_RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}


def _is_parallel_retryable(exc: Exception) -> bool:
    """True when the Parallel AI exception looks like a transient —
    5xx/408/429 HTTP, network timeout, connection error. Auth +
    validation (4xx other than 408/429) fail fast."""
    status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else getattr(exc, "status_code", None)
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
    import asyncio

    from cyrenza.llm.usage import ProviderAccountingUnavailableError
    from cyrenza.security.ai_egress import AIEgressDeniedError

    last_exc: Exception | None = None
    attempts = 1 + len(_PARALLEL_RETRY_DELAYS)
    for attempt in range(attempts):
        try:
            search = await _parallel_post(query, num_results, api_key)
            results: list[dict[str, Any]] = []
            summary_parts: list[str] = []
            access_date = _today_iso()

            for item in list(search.get("results") or []):
                if not isinstance(item, dict):
                    continue
                url = str(item.get("url") or "")
                title = str(item.get("title") or "")
                excerpts = item.get("excerpts") or []
                publish_date = item.get("publish_date")
                # B3: sanitise each excerpt at the ingestion boundary.
                clean_excerpts = [
                    _sanitize_snippet(e, limit=500) for e in excerpts
                ][:3]

                domain = _domain_of(url)
                row = {
                    "type": "organic",
                    "title": _sanitize_snippet(title, limit=500),
                    "url": url,
                    "domain": domain,
                    "snippet": _excerpt_to_snippet(clean_excerpts),
                    "excerpts": clean_excerpts,
                    "date": str(publish_date) if publish_date else None,
                    # Remediation Phase 3 — citation marker. Agents
                    # paste this verbatim after any claim sourced from
                    # this URL so the artifact-synthesis pipeline can
                    # render a Web Sources appendix.
                    "citation_marker": _build_citation_marker(
                        url, domain, access_date,
                    ),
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
        except (AIEgressDeniedError, ProviderAccountingUnavailableError):
            raise
        # rationale: web-search backend dispatch — fall back to secondary backend rather than crash the tool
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
        code=ErrorCode.PROVIDER,
    )


async def _parallel_post(
    query: str,
    num_results: int,
    api_key: str,
) -> dict[str, Any]:
    """Call Parallel's Search API directly; no optional SDK dependency."""
    return await _metered_search_post(
        endpoint=PARALLEL_SEARCH_URL, provider="parallel_ai", product="search:fast",
        timeout=30.0, body={
                "objective": query,
                "search_queries": [query],
                "mode": "fast",
                "max_results": min(num_results, 20),
                "excerpts": {"max_chars_per_result": 3000},
        }, headers={
                "x-api-key": api_key,
                "Content-Type": "application/json",
        },
    )


async def _metered_search_post(
    *, endpoint: str, provider: str, product: str, timeout: float,
    body: dict[str, Any], headers: dict[str, str],
) -> dict[str, Any]:
    from cyrenza.llm.usage import metered_call
    from cyrenza.security.ai_egress import authorize_ai_egress

    decision = authorize_ai_egress(
        provider=provider, endpoint=endpoint, purpose="current_research",
        data_class="authorized_professional_context",
    )
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        async def send():
            response = await client.post(endpoint, json=body, headers=headers)
            response.raise_for_status()
            return response

        response = await metered_call(
            decision, product, send,
            request_id_of=lambda response: response.headers.get("x-request-id"),
            reservation_units={"requests":1},
        )
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("Search response must be an object")
        return payload


# ---------------------------------------------------------------------------
# Serper (fallback)
# ---------------------------------------------------------------------------

# Remediation Phase 5 (B2) — retry parity. Same backoff shape as the
# Parallel AI path (0.5s / 1s / 2s exponential, 3 attempts total).
# Retry on 408/429/5xx or network-class failures; auth / validation
# (4xx other than 408/429) fail fast.
_SERPER_RETRY_DELAYS = _PARALLEL_RETRY_DELAYS
_SERPER_RETRYABLE_STATUS = _PARALLEL_RETRYABLE_STATUS


def _is_serper_retryable(exc: Exception) -> bool:
    """True for the same class of transient errors the Parallel AI
    path already retries."""
    if isinstance(exc, httpx.HTTPStatusError):
        return (
            exc.response.status_code in _SERPER_RETRYABLE_STATUS
        )
    if isinstance(exc, (httpx.TimeoutException, httpx.NetworkError)):
        return True
    name = type(exc).__name__.lower()
    return any(kw in name for kw in ("timeout", "connection", "network"))


async def _serper_post(
    query: str, num_results: int, api_key: str,
) -> dict[str, Any]:
    """Single-shot HTTP POST to Serper. Raises on non-2xx."""
    return await _metered_search_post(
        endpoint=SERPER_URL, provider="serper", product="search", timeout=15.0,
        body={"q": query, "num": num_results},
        headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
    )


async def _search_serper(query: str, num_results: int, api_key: str) -> ToolResult:
    """Fallback search via Serper.dev.

    Emits the same unified shape as the Parallel AI path. Knowledge
    graph + answer box entries are merged into ``results`` alongside
    organic hits, tagged via the ``type`` field so the frontend can
    render them differently.

    Retries 3 times with 0.5s / 1s / 2s backoff on transient errors
    (408/429/5xx, timeout, connection/network) — parity with the
    Parallel AI primary path (B2).
    """
    import asyncio

    from cyrenza.llm.usage import ProviderAccountingUnavailableError
    from cyrenza.security.ai_egress import AIEgressDeniedError
    last_exc: Exception | None = None
    attempts = 1 + len(_SERPER_RETRY_DELAYS)
    data: dict[str, Any] | None = None
    attempt = 0
    for attempt in range(attempts):
        try:
            data = await _serper_post(query, num_results, api_key)
            break
        except (AIEgressDeniedError, ProviderAccountingUnavailableError):
            raise
        # rationale: web-search backend dispatch — fall back to secondary backend rather than crash the tool
        except Exception as e:
            last_exc = e
            if not _is_serper_retryable(e):
                logger.warning(
                    "serper_nonretryable",
                    error=_redact(e), attempt=attempt,
                )
                break
            if attempt < len(_SERPER_RETRY_DELAYS):
                delay = _SERPER_RETRY_DELAYS[attempt]
                logger.info(
                    "serper_retry",
                    attempt=attempt + 1, delay=delay,
                    error=_redact(e),
                )
                await asyncio.sleep(delay)
            else:
                logger.warning(
                    "serper_exhausted",
                    attempts=attempts, error=_redact(e),
                )

    if data is None:
        # Every attempt failed. Map the final exception back into the
        # same error-code taxonomy the single-shot path used before.
        if isinstance(last_exc, httpx.HTTPStatusError):
            return ToolResult.error(
                f"Serper API error: {last_exc.response.status_code}",
                code=ErrorCode.PROVIDER,
            )
        if isinstance(last_exc, httpx.TimeoutException):
            return ToolResult.error("Search timed out", code=ErrorCode.TIMEOUT)
        return ToolResult.error(
            "Serper search failed: " + (
                _redact(last_exc) if last_exc else "unknown"
            ),
            code=ErrorCode.PROVIDER,
        )

    try:
        results: list[dict[str, Any]] = []
        summary_parts: list[str] = []
        access_date = _today_iso()

        kg = data.get("knowledgeGraph")
        if kg:
            kg_url = kg.get("website") or kg.get("link") or ""
            kg_domain = _domain_of(kg_url)
            kg_desc = _sanitize_snippet(kg.get("description", ""), limit=500)
            kg_title = _sanitize_snippet(kg.get("title", ""), limit=500)
            results.append({
                "type": "knowledge_graph",
                "title": kg_title,
                "url": kg_url,
                "domain": kg_domain,
                "snippet": kg_desc,
                "excerpts": [kg_desc] if kg_desc else [],
                "date": None,
                "citation_marker": _build_citation_marker(
                    kg_url, kg_domain, access_date,
                ),
                # T11.P5 — knowledge-graph entries are structured facts,
                # not articles. Emit an additional fact_marker so the
                # agent can cite the entry via [FACT:...] grammar when
                # the claim is a stat / definition / profile rather than
                # a narrative summary of the page.
                "fact_marker": _build_fact_marker(
                    f"{kg_title} {kg_desc}".strip(),
                    kg_domain or "serper.dev",
                    "knowledge_graph",
                ),
            })

        answer = data.get("answerBox")
        if answer:
            ans_url = answer.get("link", "") or ""
            ans_domain = _domain_of(ans_url)
            ans_body = _sanitize_snippet(
                answer.get("answer", answer.get("snippet", "")),
                limit=500,
            )
            ans_title = _sanitize_snippet(answer.get("title", ""), limit=500)
            results.append({
                "type": "answer_box",
                "title": ans_title,
                "url": ans_url,
                "domain": ans_domain,
                "snippet": ans_body,
                "excerpts": [ans_body] if ans_body else [],
                "date": None,
                "citation_marker": _build_citation_marker(
                    ans_url, ans_domain, access_date,
                ),
                # T11.P5 — answer-box direct answers are structured
                # facts; emit a fact_marker alongside the URL citation
                # so the agent can cite whichever shape matches the
                # claim type.
                "fact_marker": _build_fact_marker(
                    ans_body or ans_title,
                    ans_domain or "serper.dev",
                    "answer_box",
                ),
            })

        for item in data.get("organic", [])[:num_results]:
            url = item.get("link", "") or ""
            title = _sanitize_snippet(item.get("title", ""), limit=500)
            snippet = _sanitize_snippet(item.get("snippet", ""), limit=500)
            domain = _domain_of(url)
            results.append({
                "type": "organic",
                "title": title,
                "url": url,
                "domain": domain,
                "snippet": snippet,
                "excerpts": [snippet] if snippet else [],
                "date": item.get("date"),
                "citation_marker": _build_citation_marker(
                    url, domain, access_date,
                ),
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
            # B2 — retry count matches the Parallel AI shape so a
            # dashboard comparison of retry_count rates across
            # providers is apples-to-apples.
            "retry_count": attempt,
        })

    # rationale: web-search backend dispatch — fall back to secondary backend rather than crash the tool
    except Exception as e:
        # Network-level errors are handled inside the retry loop
        # above; by this point we're past the HTTP boundary, so the
        # only failure class left is malformed / unexpected Serper
        # response parsing.
        logger.warning("serper_parse_failed", error=_redact(e))
        return ToolResult.error(
            f"Serper response parse failed: {_redact(e)}",
            code=ErrorCode.PROVIDER,
        )
