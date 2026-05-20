"""Phase 0 — typed provider-error hierarchy contract.

Every new typed exception must be catchable as ``ProviderError`` and
as ``CyrenzaError``, so existing handlers at those levels keep working.
``RateLimitError`` was re-parented from ``CyrenzaError`` to
``ProviderError`` and must now catch under both.
"""

from __future__ import annotations

import pytest

from cyrenza.exceptions import (
    AllProvidersFailedError,
    AuthFailedError,
    ContextExceededError,
    CyrenzaError,
    InvalidRequestError,
    ProviderError,
    QuotaExhaustedError,
    RateLimitError,
    SafetyRefusalError,
    TransientProviderError,
)


# The full set of typed provider-surface errors introduced in Phase 0.
# Adding a new class to the hierarchy must also add it here; the tests
# below exercise the full list.
TYPED_PROVIDER_ERRORS: list[type[ProviderError]] = [
    TransientProviderError,
    QuotaExhaustedError,
    AuthFailedError,
    InvalidRequestError,
    SafetyRefusalError,
    ContextExceededError,
    RateLimitError,
    AllProvidersFailedError,
]


class TestProviderErrorHierarchy:
    @pytest.mark.parametrize("exc_cls", TYPED_PROVIDER_ERRORS)
    def test_each_typed_error_is_a_provider_error(self, exc_cls):
        """Every typed provider error must be catchable via
        ``except ProviderError`` so the executor only needs one except."""
        exc = exc_cls("boom", provider="anthropic") if exc_cls is not RateLimitError else exc_cls("boom")
        assert isinstance(exc, ProviderError), (
            f"{exc_cls.__name__} must inherit from ProviderError"
        )

    @pytest.mark.parametrize("exc_cls", TYPED_PROVIDER_ERRORS)
    def test_each_typed_error_is_a_cyrenza_error(self, exc_cls):
        exc = exc_cls("boom", provider="openai") if exc_cls is not RateLimitError else exc_cls("boom")
        assert isinstance(exc, CyrenzaError)

    @pytest.mark.parametrize("exc_cls", TYPED_PROVIDER_ERRORS)
    def test_each_typed_error_has_stable_code(self, exc_cls):
        """Every typed error must expose a non-empty ``.code`` for log
        pivots and dashboards."""
        exc = exc_cls("boom", provider="google") if exc_cls is not RateLimitError else exc_cls("boom")
        assert exc.code, f"{exc_cls.__name__} has empty .code"
        assert isinstance(exc.code, str)

    def test_each_code_is_unique(self):
        """Codes feed Grafana panel dimensions — collisions would merge
        distinct failure modes under one bar. Stop that at the gate."""
        codes = [
            cls("boom", provider="p").code if cls is not RateLimitError else cls("boom").code
            for cls in TYPED_PROVIDER_ERRORS
        ]
        assert len(codes) == len(set(codes)), (
            f"duplicate error codes detected: {sorted(codes)}"
        )

    def test_provider_attribute_preserved(self):
        """The ``.provider`` attribute must round-trip through ``__init__``
        so the routing executor can blame a specific provider."""
        for cls in [TransientProviderError, QuotaExhaustedError, AuthFailedError,
                    InvalidRequestError, SafetyRefusalError, ContextExceededError]:
            exc = cls("boom", provider="anthropic")
            assert exc.provider == "anthropic"

    def test_ratelimit_keeps_retry_after(self):
        """Re-parenting must not drop the ``.retry_after`` contract
        that the FastAPI rate-limit handler reads."""
        exc = RateLimitError("slow down", retry_after=42)
        assert exc.retry_after == 42
        assert isinstance(exc, ProviderError)
        assert isinstance(exc, CyrenzaError)

    def test_ratelimit_provider_attribute_optional(self):
        """Internal admission gates raise ``RateLimitError`` with no
        provider attribution; that must remain valid."""
        exc = RateLimitError("tenant rpm exceeded")
        assert exc.retry_after == 60  # default preserved
        assert exc.provider == ""

    def test_catching_provider_error_catches_ratelimit(self):
        """Regression guard — before Phase 0 re-parenting, this would
        NOT catch. Phase 1 executor's single ``except ProviderError``
        depends on it."""
        try:
            raise RateLimitError("429", retry_after=5)
        except ProviderError as exc:
            assert exc.retry_after == 5
        else:
            pytest.fail("RateLimitError did not catch as ProviderError")

    def test_allprovidersfailed_is_provider_error(self):
        """Already true pre-Phase-0; this test locks it in."""
        exc = AllProvidersFailedError("chain exhausted")
        assert isinstance(exc, ProviderError)
