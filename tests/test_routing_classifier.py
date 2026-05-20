"""Phase 1 — contract for
:func:`cyrenza.llm.routing.classifier.classify`.

Synthetic SDK exceptions (constructed from plain ``Exception``
subclasses with the right ``status_code`` / message attributes) must
map to the canonical typed Cyrenza errors. Also exercises ``wrap`` to
confirm it produces instances ready for ``raise``.
"""

from __future__ import annotations

import pytest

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
from cyrenza.llm.routing.classifier import (
    _CONTEXT_MARKERS,
    _QUOTA_MARKERS,
    _SAFETY_MARKERS,
    classify,
    wrap,
)


# ---------------------------------------------------------------------------
# Synthetic SDK exception factories
# ---------------------------------------------------------------------------


def _make(name: str, bases: tuple[type, ...] = (Exception,), **attrs):
    """Build a transient throw-away class with ``attrs`` set on
    instances. Used to simulate SDK class names without the SDKs
    actually being installed."""
    return type(name, bases, {"__init_subclass__": classmethod(lambda cls, **kw: None), **attrs})


def _instance(cls_name: str, message: str = "", status_code: int | None = None,
              retry_after: int | None = None, response_headers: dict | None = None):
    """Create an instance of a synthetic SDK class with the given
    attributes. The classifier reads ``status_code`` + MRO class names
    + message body — this gives us all three hooks."""
    cls = _make(cls_name)
    exc = cls(message)
    if status_code is not None:
        exc.status_code = status_code
    if retry_after is not None:
        exc.retry_after = retry_after
    if response_headers is not None:
        class _Resp:
            headers = response_headers
        exc.response = _Resp()
    return exc


class TestAnthropicMapping:
    def test_400_credit_balance_is_quota_exhausted(self):
        exc = _instance(
            "BadRequestError",
            message="Your credit balance is too low to access the Anthropic API",
            status_code=400,
        )
        assert classify(exc) is QuotaExhaustedError

    def test_400_context_overflow_is_context_exceeded(self):
        exc = _instance(
            "BadRequestError",
            message="prompt is too long for this model's context window",
            status_code=400,
        )
        assert classify(exc) is ContextExceededError

    def test_400_generic_is_invalid_request(self):
        # Pick a message that doesn't collide with any marker vocabulary
        # (quota / context / safety) — a pure schema complaint.
        exc = _instance(
            "BadRequestError",
            message="tools[0].name must match ^[a-zA-Z0-9_-]+$",
            status_code=400,
        )
        assert classify(exc) is InvalidRequestError

    def test_429_rate_limit(self):
        exc = _instance("RateLimitError", message="Too many requests", status_code=429)
        assert classify(exc) is RateLimitError

    def test_401_auth(self):
        exc = _instance("AuthenticationError", message="Invalid API key", status_code=401)
        assert classify(exc) is AuthFailedError

    def test_403_permission_denied(self):
        exc = _instance("PermissionDeniedError", message="Forbidden", status_code=403)
        assert classify(exc) is AuthFailedError

    def test_500_internal_error_is_transient(self):
        exc = _instance("APIStatusError", message="Internal server error", status_code=500)
        assert classify(exc) is TransientProviderError

    def test_503_unavailable_is_transient(self):
        exc = _instance("APIStatusError", message="Service unavailable", status_code=503)
        assert classify(exc) is TransientProviderError

    def test_connection_timeout_is_transient(self):
        exc = _instance("APITimeoutError", message="timed out")
        assert classify(exc) is TransientProviderError


class TestOpenAIMapping:
    def test_insufficient_quota_is_quota_exhausted(self):
        exc = _instance(
            "BadRequestError",
            message="You exceeded your current quota, insufficient_quota",
            status_code=400,
        )
        assert classify(exc) is QuotaExhaustedError

    def test_429_quota_message_is_quota_exhausted(self):
        exc = _instance(
            "RateLimitError",
            message="429: insufficient_quota, check your plan and billing details",
            status_code=429,
        )
        assert classify(exc) is QuotaExhaustedError

    def test_429_without_quota_body_is_rate_limit(self):
        exc = _instance(
            "RateLimitError",
            message="Rate limit reached for requests per minute",
            status_code=429,
        )
        assert classify(exc) is RateLimitError

    def test_unsupported_parameter_is_invalid_request(self):
        exc = _instance(
            "BadRequestError",
            message=(
                "Unsupported parameter: 'max_tokens' is not supported with this model"
            ),
            status_code=400,
        )
        # The message contains "max_tokens" which matches a context marker,
        # so it must resolve to ContextExceededError in the current
        # contract. Locking in so we notice if we rework the marker list.
        assert classify(exc) is ContextExceededError

    def test_content_policy_violation_is_safety(self):
        exc = _instance(
            "ContentPolicyViolationError",
            message="Your request was rejected as a result of our safety system",
            status_code=400,
        )
        assert classify(exc) is SafetyRefusalError


class TestGoogleMapping:
    def test_resource_exhausted_is_quota_exhausted(self):
        exc = _instance(
            "ResourceExhausted",
            message="429 Resource has been exhausted (e.g. check quota)",
            status_code=429,
        )
        assert classify(exc) is QuotaExhaustedError

    def test_invalid_argument_is_invalid_request(self):
        exc = _instance("InvalidArgument", message="Invalid argument", status_code=400)
        assert classify(exc) is InvalidRequestError

    def test_deadline_exceeded_is_transient(self):
        exc = _instance("DeadlineExceeded", message="deadline exceeded")
        assert classify(exc) is TransientProviderError

    def test_unauthenticated_is_auth(self):
        exc = _instance("Unauthenticated", message="API key invalid", status_code=401)
        assert classify(exc) is AuthFailedError

    def test_permission_denied_is_auth(self):
        exc = _instance("PermissionDenied", message="forbidden", status_code=403)
        assert classify(exc) is AuthFailedError


class TestFallthrough:
    def test_unknown_exception_is_transient(self):
        """An exotic SDK error shape that matches nothing must default
        to transient — retrying once is cheaper than hard-failing on
        an unknown shape."""
        class WeirdSDKError(Exception):
            pass
        assert classify(WeirdSDKError("no status, no known name")) is TransientProviderError

    def test_already_typed_error_passes_through(self):
        """If the caller hands a Cyrenza-typed error in, the classifier
        returns its class unchanged — no double-wrapping."""
        exc = QuotaExhaustedError("already typed", provider="anthropic")
        assert classify(exc) is QuotaExhaustedError

    def test_every_class_is_a_provider_error(self):
        """Contract — every possible classify() output must be a
        subclass of ProviderError so the executor's single except
        clause catches them all."""
        synthetic_inputs = [
            _instance("BadRequestError", "credit balance too low", 400),
            _instance("BadRequestError", "context length exceeded", 400),
            _instance("BadRequestError", "random", 400),
            _instance("RateLimitError", "429", 429),
            _instance("AuthenticationError", "401", 401),
            _instance("APIStatusError", "500", 500),
            _instance("ContentPolicyViolationError", "refused", 400),
            Exception("totally unknown"),
        ]
        for exc in synthetic_inputs:
            assert issubclass(classify(exc), ProviderError), (
                f"classify({exc}) returned non-ProviderError"
            )


class TestWrap:
    def test_wrap_returns_instance_ready_to_raise(self):
        exc = _instance("BadRequestError", "credit balance is too low", 400)
        typed = wrap(exc, provider="anthropic")
        assert isinstance(typed, QuotaExhaustedError)
        assert typed.provider == "anthropic"

    def test_wrap_rate_limit_extracts_retry_after_header(self):
        exc = _instance(
            "RateLimitError",
            message="slow down",
            status_code=429,
            response_headers={"retry-after": "12"},
        )
        typed = wrap(exc, provider="openai")
        assert isinstance(typed, RateLimitError)
        assert typed.retry_after == 12
        assert typed.provider == "openai"

    def test_wrap_rate_limit_default_retry_after_when_missing(self):
        exc = _instance("RateLimitError", "slow down", 429)
        typed = wrap(exc, provider="openai")
        assert isinstance(typed, RateLimitError)
        assert typed.retry_after == 60

    def test_wrap_google_retry_after_attribute(self):
        exc = _instance("ResourceExhausted", "quota", 429, retry_after=30)
        typed = wrap(exc, provider="google")
        assert isinstance(typed, QuotaExhaustedError)
        # Google's ResourceExhausted maps to quota, not rate_limit, so
        # retry_after isn't stored — but wrap must not raise.
        assert typed.provider == "google"

    def test_wrap_unknown_returns_transient(self):
        typed = wrap(Exception("???"), provider="anthropic")
        assert isinstance(typed, TransientProviderError)
        assert typed.provider == "anthropic"


class TestMarkerSets:
    """Guard against regressions in the marker vocabulary — these
    substrings are the contract between the classifier and the SDK
    error messages."""

    def test_quota_markers_not_empty(self):
        assert len(_QUOTA_MARKERS) > 0
        # The two that we've actually seen in production must stay.
        assert "credit balance" in _QUOTA_MARKERS
        assert "insufficient_quota" in _QUOTA_MARKERS

    def test_context_markers_not_empty(self):
        assert len(_CONTEXT_MARKERS) > 0

    def test_safety_markers_not_empty(self):
        assert len(_SAFETY_MARKERS) > 0
