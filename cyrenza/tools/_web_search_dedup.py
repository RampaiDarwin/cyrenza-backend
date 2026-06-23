"""URL canonicalisation + result dedup — extracted from web_search.py
per Core Principle #5.

T11.P1 originally added URL canonicalisation + same-domain
near-duplicate collapsing inline in :mod:`cyrenza.tools.web_search`.
Plan-3 Item #8 lifts the pure-function dedup helpers into this module
so web_search.py can shrink toward the 300-line guideline.

Pure refactor — no behaviour change. The helpers are re-exported from
:mod:`cyrenza.tools.web_search` so any caller that historically
imported them keeps working without modification.
"""

from __future__ import annotations

import re
from typing import Any

# Tracking parameters (utm_*, ref, fbclid, gclid, mc_eid, _hsenc, ...)
# change per-share but not per-resource; the same article syndicated
# via different channels produces different URL strings but the same
# content. We normalise before fingerprinting so the deduper collapses
# them.
_TRACKING_PARAM_PREFIXES = ("utm_", "_hsenc", "mc_")
_TRACKING_PARAM_EXACT = frozenset(
    {
        "ref",
        "refid",
        "ref_src",
        "ref_url",
        "fbclid",
        "gclid",
        "yclid",
        "mc_eid",
        "igshid",
        "spm",
        "share",
        "share_id",
        "src",
        "source",
    }
)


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
        (k, v)
        for k, v in pairs
        if k not in _TRACKING_PARAM_EXACT and not any(k.startswith(p) for p in _TRACKING_PARAM_PREFIXES)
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


__all__ = [
    "_TRACKING_PARAM_EXACT",
    "_TRACKING_PARAM_PREFIXES",
    "_canonicalize_url",
    "_dedup_results",
    "_redact",
    "_title_tokens",
]
