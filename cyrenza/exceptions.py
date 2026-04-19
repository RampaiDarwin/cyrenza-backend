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


class RateLimitError(CyrenzaError):
    """Rate limit exceeded."""
    def __init__(self, message: str, retry_after: int = 60):
        self.retry_after = retry_after
        super().__init__(message, code="rate_limit_exceeded")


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
