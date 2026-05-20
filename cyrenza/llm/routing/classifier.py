"""Classify a raw provider SDK exception into a typed Cyrenza error.

The downstream routing executor switches on the *class* of the classified
error — not on ``.status_code``, not on string matching, not on the
provider's own class hierarchy. Centralising that mapping here means:

  * Adding a new provider means one ``classify`` case, not N updates
    scattered across retry + fallback + metrics call sites.
  * The routing tuner (Phase 6) learns from the typed class, not from
    brittle provider-specific strings.
  * Tests fix the classification contract against synthetic SDK
    exceptions (see :mod:`tests.test_routing_classifier`).

The classifier is deliberately robust to SDK absence — classes may not
be importable in slim test environments, so dispatch walks the
exception's MRO by class-name strings and reads ``status_code`` +
message content without requiring isinstance against live SDK classes.
"""

from __future__ import annotations

from typing import Any

from cyrenza.exceptions import (
    AuthFailedError,
    ContextExceededError,
    InvalidRequestError,
    ProviderError,
    QuotaExhaustedError,
    RateLimitError,
    SafetyRefusalError,
    TransientProviderError,
)

# ---------------------------------------------------------------------------
# Substring markers used to narrow 400s into the typed subclasses.
#
# Kept as module-level tuples so they're trivially extendable and the
# test suite can import + assert the contract without reaching into
# ``classify`` internals.
# ---------------------------------------------------------------------------

_QUOTA_MARKERS: tuple[str, ...] = (
    "credit balance",  # Anthropic billing
    "insufficient_quota",  # OpenAI
    "insufficient quota",
    "quota exceeded",
    "quota exhausted",
    "resource_exhausted",  # Google (message body)
    "resource has been exhausted",
    "billing",
)

_CONTEXT_MARKERS: tuple[str, ...] = (
    "context length",
    "context window",
    "maximum context",
    "max_tokens",
    "too many tokens",
    "input is too long",
    "prompt is too long",
    "exceeds the maximum",
)

_SAFETY_MARKERS: tuple[str, ...] = (
    "content policy",
    "safety",
    "harmful",
    "refused",
    "blocked",
    "content filter",
    "content_filter",
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _mro_names(exc: BaseException) -> list[str]:
    """Return the class + ancestor simple names for ``exc``. Used as
    a string-level stand-in for ``isinstance`` so the classifier stays
    decoupled from SDK imports."""
    return [cls.__name__ for cls in type(exc).__mro__]


def _status_code(exc: BaseException) -> int | None:
    """Best-effort HTTP status extraction. Different SDKs expose it
    at different attributes — prefer ``status_code`` (Anthropic,
    OpenAI), fall back to ``code`` (Google Cloud), then ``http_status``
    (older SDK generations)."""
    for attr in ("status_code", "code", "http_status", "status"):
        v: Any = getattr(exc, attr, None)
        if isinstance(v, int):
            return v
    # Google's ``google.api_core.exceptions`` exposes ``grpc_status_code``
    # as an enum; rare but worth a shot.
    grpc = getattr(exc, "grpc_status_code", None)
    if grpc is not None:
        as_int = getattr(grpc, "value", None)
        if isinstance(as_int, int):
            return as_int
    return None


def _message(exc: BaseException) -> str:
    return str(exc).lower() if exc.args else ""


def _any_marker(haystack: str, markers: tuple[str, ...]) -> bool:
    return any(m in haystack for m in markers)


# ---------------------------------------------------------------------------
# Main classifier
# ---------------------------------------------------------------------------


def classify(exc: BaseException) -> type[ProviderError]:
    """Map ``exc`` to the typed Cyrenza ``ProviderError`` subclass.

    Returns the class — the caller constructs the instance so the
    message + provider attribution can be attached in one place.
    Never raises; an unknown error is treated as
    :class:`TransientProviderError` so the router retries rather than
    hard-failing on a novel SDK shape.
    """
    # If the exception is already one of ours, pass it through.
    if isinstance(exc, ProviderError):
        return type(exc)

    names = _mro_names(exc)
    status = _status_code(exc)
    message = _message(exc)

    # Timeout + connection classes are transient across every SDK.
    if any(
        n in names
        for n in (
            "APIConnectionError",
            "APITimeoutError",
            "ConnectTimeout",
            "ReadTimeout",
            "ServiceUnavailable",
            "DeadlineExceeded",
            "InternalServerError",
            "InternalError",
            "ServerError",
            "Unavailable",
        )
    ):
        return TransientProviderError

    # Explicit 5xx from any SDK → transient.
    if status is not None and 500 <= status < 600:
        return TransientProviderError

    # 401 / 403 from any SDK → auth failure. Don't retry; fall back.
    if status in (401, 403):
        return AuthFailedError
    if any(
        n in names
        for n in (
            "AuthenticationError",
            "Unauthenticated",
            "PermissionDeniedError",
            "PermissionDenied",
        )
    ):
        return AuthFailedError

    # 429 → rate-limit, unless the message body names it as quota. The
    # distinction matters: RateLimitError is transient with retry_after;
    # QuotaExhaustedError is durable until a human rotates billing.
    if status == 429 or "RateLimitError" in names or "ResourceExhausted" in names:
        if _any_marker(message, _QUOTA_MARKERS):
            return QuotaExhaustedError
        # Google's ``ResourceExhausted`` on free tier is almost always
        # daily quota (not burst RPM) — classify as quota.
        if "ResourceExhausted" in names:
            return QuotaExhaustedError
        return RateLimitError

    # Safety / content-policy refusals — can come back as 400, 403, or
    # a dedicated SDK class. Check class first (less ambiguous than
    # message sniffing).
    if any(
        n in names
        for n in (
            "ContentFilterFinishReasonError",
            "ContentPolicyViolationError",
            "BlockedPromptException",
        )
    ):
        return SafetyRefusalError

    # 400 — split by content. Check quota before context before
    # safety; context + safety can share strings like "blocked" but
    # a durable billing state should always win.
    if status == 400 or any(
        n in names
        for n in (
            "BadRequestError",
            "InvalidArgument",
            "InvalidArgumentError",
        )
    ):
        if _any_marker(message, _QUOTA_MARKERS):
            return QuotaExhaustedError
        if _any_marker(message, _CONTEXT_MARKERS):
            return ContextExceededError
        if _any_marker(message, _SAFETY_MARKERS):
            return SafetyRefusalError
        return InvalidRequestError

    # Anything else — default to transient so the router retries once
    # rather than hard-fail on an unknown shape. This is the safe
    # fall-through; a TransientProviderError that shouldn't have
    # retried burns one extra attempt, which is cheaper than a
    # QuotaExhaustedError misclassified as InvalidRequest that loses
    # the signal for the router tuner.
    return TransientProviderError


def wrap(exc: BaseException, provider: str) -> ProviderError:
    """Build a typed :class:`ProviderError` instance from an arbitrary
    SDK exception. Convenience wrapper used by the executor at the
    catch site — it keeps the classification contract in one place
    and attaches the ``provider`` attribution.
    """
    cls = classify(exc)
    msg = str(exc) or cls.__name__
    # ``RateLimitError`` has a different __init__ signature (retry_after).
    # Extract retry_after if the SDK surfaced it; otherwise fall back to
    # the 60s default baked into RateLimitError.
    if cls is RateLimitError:
        retry_after = _extract_retry_after(exc)
        return RateLimitError(msg, retry_after=retry_after, provider=provider)
    return cls(msg, provider=provider)


def _extract_retry_after(exc: BaseException) -> int:
    """Pull ``Retry-After`` from a 429 response if present; default 60s."""
    # Anthropic / OpenAI both expose ``response.headers`` as a mapping.
    resp = getattr(exc, "response", None)
    headers = getattr(resp, "headers", None)
    if headers is not None:
        try:
            raw = headers.get("retry-after") or headers.get("Retry-After")
            if raw is not None:
                return max(1, int(float(raw)))
        # rationale: header parsing is best-effort; any exotic shape falls back to the 60s default
        except (TypeError, ValueError):
            pass
    # Google's ``ResourceExhausted`` sometimes carries ``retry_after``
    # via gRPC trailing metadata.
    ra = getattr(exc, "retry_after", None)
    if isinstance(ra, (int, float)):
        return max(1, int(ra))
    return 60
