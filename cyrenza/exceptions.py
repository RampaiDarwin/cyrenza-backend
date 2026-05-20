"""
Custom exception hierarchy for Cyrenza.
Replaces bare `except Exception` in high-impact paths with typed errors
that can be caught, logged, and handled precisely.
"""


class CyrenzaError(Exception):
    """Base for all Cyrenza-specific errors."""
    def __init__(self, message: str, code: str = "internal_error"):
        self.message = message
        self.code = code
        super().__init__(message)


class ProviderError(CyrenzaError):
    """LLM provider failure (Anthropic, OpenAI, Google)."""
    def __init__(self, message: str, provider: str = "", code: str = "provider_error"):
        self.provider = provider
        super().__init__(message, code)


class AllProvidersFailedError(ProviderError):
    """All LLM providers exhausted fallback chain."""
    pass


# ---------------------------------------------------------------------------
# Typed provider-surface errors — Phase 0 routing classifier contract.
#
# Every error returned by ``cyrenza.llm.routing.classifier.classify`` is one
# of these. They all subclass :class:`ProviderError` so a single
# ``except ProviderError`` in the executor catches the family, and they
# each carry a stable :attr:`code` so dashboards/log pivots can split the
# family by failure mode without isinstance chains.
#
# Constructor signature is ``(message, provider="")`` for every subclass
# except :class:`RateLimitError` (which also accepts ``retry_after``).
# Contract pinned by tests/test_exceptions_hierarchy.py.
# ---------------------------------------------------------------------------


class TransientProviderError(ProviderError):
    """Recoverable provider failure (5xx, timeout, connection reset).

    The routing executor retries in-place rather than falling back, on
    the theory that the provider is having a brief blip and the next
    attempt against the same model will succeed. Capped retry count
    prevents loops on a durable outage.
    """
    def __init__(self, message: str, provider: str = ""):
        super().__init__(message, provider=provider, code="transient_provider")


class QuotaExhaustedError(ProviderError):
    """Provider quota / billing-credit exhausted (durable).

    Distinguished from :class:`RateLimitError`: rate-limits clear with
    time (Retry-After), quotas clear only when a human rotates billing
    or the calendar period resets. The health aggregator marks the
    affected model BILLING_BLOCKED for ~1h to avoid burning attempts
    on a known-bad credential.
    """
    def __init__(self, message: str, provider: str = ""):
        super().__init__(message, provider=provider, code="quota_exhausted")


class AuthFailedError(ProviderError):
    """Provider authentication / permission failure (401, 403).

    Indicates a credential problem — wrong API key, expired token,
    revoked access. Never retry in-place; fall back immediately to
    the next provider. Health aggregator marks AUTH_BLOCKED.
    """
    def __init__(self, message: str, provider: str = ""):
        super().__init__(message, provider=provider, code="auth_failed")


class InvalidRequestError(ProviderError):
    """Malformed request (400) that isn't context / safety / quota.

    Usually a Cyrenza-side bug (bad tool schema, malformed message
    sequence). Don't retry — re-raising surfaces it for fix.
    """
    def __init__(self, message: str, provider: str = ""):
        super().__init__(message, provider=provider, code="invalid_request")


class SafetyRefusalError(ProviderError):
    """Provider content-policy or safety refusal.

    The model returned a structured refusal (content filter, safety
    flag, blocked prompt). Routing executor surfaces this to the user
    rather than retrying — the next provider would likely refuse too,
    and a soft retry wastes tokens.
    """
    def __init__(self, message: str, provider: str = ""):
        super().__init__(message, provider=provider, code="safety_refused")


class ContextExceededError(ProviderError):
    """Input + output tokens exceed the model's context window.

    Specific subtype of 400 / invalid request — the executor may
    retry on a long-context model (gemini-2.5-pro 1M) before
    surfacing to the caller.
    """
    def __init__(self, message: str, provider: str = ""):
        super().__init__(message, provider=provider, code="context_exceeded")


class ToolError(CyrenzaError):
    """Tool execution failure."""
    def __init__(self, message: str, tool_name: str = "", code: str = "tool_error"):
        self.tool_name = tool_name
        super().__init__(message, code)


class ContextError(CyrenzaError):
    """Context compilation or budget failure."""
    pass


class StorageError(CyrenzaError):
    """Vault/file storage failure."""
    pass


class VectorStoreError(CyrenzaError):
    """Weaviate/RAG vector store failure."""
    pass


class BillingError(CyrenzaError):
    """Usage recording or quota failure."""
    pass


class RateLimitError(ProviderError):
    """Rate limit exceeded.

    Re-parented from :class:`CyrenzaError` to :class:`ProviderError`
    in Phase 0 so the routing executor's single ``except ProviderError``
    catches rate-limits alongside the other typed provider failures.
    The FastAPI rate-limit handler still reads :attr:`retry_after`;
    that contract is unchanged.
    """
    def __init__(self, message: str, retry_after: int = 60, provider: str = ""):
        self.retry_after = retry_after
        super().__init__(message, provider=provider, code="rate_limit_exceeded")


class ConnectorError(CyrenzaError):
    """Connector sync or authentication failure."""
    def __init__(self, message: str, connector_type: str = "", code: str = "connector_error"):
        self.connector_type = connector_type
        super().__init__(message, code)


class AdapterError(CyrenzaError):
    """Output adapter push failure."""
    def __init__(self, message: str, adapter_type: str = "", code: str = "adapter_error"):
        self.adapter_type = adapter_type
        super().__init__(message, code)


class InvalidTenantIDError(CyrenzaError):
    """tenant_id from a JWT, API key, or header failed format validation."""
    def __init__(self, message: str = "Invalid tenant_id format"):
        super().__init__(message, code="invalid_tenant_id")


class RLSConfigError(CyrenzaError):
    """Startup integrity check found missing or malformed RLS policies."""
    def __init__(self, message: str):
        super().__init__(message, code="rls_config_error")
