"""Structlog processor — redact signed URL signatures — Phase 7 H2.

Signed URLs for GCS and S3 are valid for the full TTL window regardless
of who holds them. Leaking one into an access log, a Sentry breadcrumb,
or a ``logger.info`` call hands a short-lived but real credential to
anyone with log access.

This processor walks every string value in the event dict and replaces
any URL that looks like a signed cloud URL with
``<REDACTED_SIGNED_URL>``. It's intentionally conservative: the regex
matches the ``X-Goog-Signature=``, ``X-Amz-Signature=``, or
``X-Amz-SignedHeaders=`` query parameters that accompany every signed
URL in both clouds, plus full-URL forms.

Install at startup in ``cyrenza.app.lifespan`` by inserting this into
the structlog processor chain AFTER ``structlog.processors.format_exc_info``
and BEFORE the final renderer.
"""

from __future__ import annotations

import re
from typing import Any

# Query-parameter signatures — catch URLs embedded in log fields,
# Sentry breadcrumbs, exception messages, etc. Each ``(?:...)`` non-
# capturing group matches one of the three query params plus its value
# up to the next ``&`` or string delimiter.
_QUERY_SIG_RE = re.compile(
    r"(?:X-Goog-Signature|X-Amz-Signature|X-Amz-SignedHeaders)"
    r"=[^&\s\"'<>]+",
    re.IGNORECASE,
)

# Full-URL form — detects a signed URL even if an upstream tool has
# already stripped it to ``{url: '...'}``. We match on the signed
# cloud host + a ``?`` query segment that contains a signature keyword.
_FULL_URL_RE = re.compile(
    r"https?://[^\s\"'<>]+?"
    r"(?:storage\.googleapis\.com|amazonaws\.com)"
    r"[^\s\"'<>]*?"
    r"(?:X-Goog-Signature|X-Amz-Signature|Signature=)"
    r"[^\s\"'<>]*",
    re.IGNORECASE,
)

_REDACT_TOKEN = "<REDACTED_SIGNED_URL>"


def _scrub_value(value: Any) -> Any:
    """Recursively redact signed URLs in strings, dicts, lists, and
    tuples. Non-container values are returned unchanged.

    Deeply-nested structures from exception breadcrumbs are handled
    by recursing into containers; we cap recursion depth at 8 to
    avoid pathological circular references (shouldn't happen with
    structlog event dicts, but defensive is cheap).
    """
    return _scrub_value_depth(value, 0)


def _scrub_value_depth(value: Any, depth: int) -> Any:
    if depth > 8:
        return value
    if isinstance(value, str):
        # Full-URL redaction first (coarser), then query-sig (finer).
        out = _FULL_URL_RE.sub(_REDACT_TOKEN, value)
        out = _QUERY_SIG_RE.sub(_REDACT_TOKEN, out)
        return out
    if isinstance(value, dict):
        return {k: _scrub_value_depth(v, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub_value_depth(v, depth + 1) for v in value]
    if isinstance(value, tuple):
        return tuple(_scrub_value_depth(v, depth + 1) for v in value)
    return value


def scrub_signed_urls(
    logger: Any, method_name: str, event_dict: dict[str, Any],
) -> dict[str, Any]:
    """Structlog processor — redacts signed URL credentials across
    every string value in *event_dict*.

    Signature matches the structlog processor contract:
    ``(logger, method_name, event_dict) -> event_dict``.
    """
    scrubbed: dict[str, Any] = {}
    for key, value in event_dict.items():
        scrubbed[key] = _scrub_value(value)
    return scrubbed
