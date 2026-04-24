"""Tenant-level LLM provider override (T-AE Phase 0 P0.5 + P1.6).

Regulated customers (federal agencies, top-5 US law firms, central-
bank-adjacent finance) often cannot route inference through Cyrenza's
shared Anthropic / OpenAI / Google accounts. They require one of:

  * Anthropic Claude on AWS Bedrock in their own GovCloud account
  * Azure OpenAI in their own VPC
  * Google Vertex AI in their own GCP project
  * An on-prem endpoint (Llama / Mistral / DeepSeek / custom)
  * A dedicated OpenAI or Anthropic API key they own and rotate

This module is the scaffolding that makes such deployments possible
without per-customer code forks. A tenant row carries an optional
JSONB ``provider_override_config`` (migration 064). When set, the
LLM call path routes through the tenant's endpoint + credentials.

**Status:** scaffolding. The pydantic model, the fetch helper, and
the admin CRUD path ship in this module. Wiring into
``stream_with_fallback`` to actually construct a custom provider
instance is a follow-up that depends on a live customer endpoint
for integration testing. Until then, a tenant with an override set
still runs on the shared chain — the override is surfaced in the
admin UI so sales conversations can demonstrate "we have the wiring
for BYO-VPC ready; point us at your endpoint and we'll cut over."

Usage:

    override = await get_tenant_provider_override(
        tenant_id="t-goldman-01", db=session,
    )
    if override is not None and override.enabled:
        # Build a provider that talks to override.endpoint_url with
        # credentials from the secret at override.credential_ref.
        ...

No fallback path is implemented here — the override simply flags
that the tenant wants their own endpoint used. The LLM executor in
``cyrenza.llm.routing.executor`` will consume this once the E2E
integration lands.
"""
from __future__ import annotations

from typing import Any, Literal, Optional

import structlog
from pydantic import BaseModel, Field, HttpUrl, field_validator
from sqlalchemy import select

from cyrenza.models import TenantRow

logger = structlog.get_logger(__name__)


# Supported override providers. Each value controls which provider
# class is instantiated at call time once the wiring is complete.
ProviderKind = Literal[
    "anthropic",          # BYO Anthropic API key
    "openai",             # BYO OpenAI API key
    "azure_openai",       # Azure OpenAI in the tenant's VPC
    "anthropic_bedrock",  # Claude via AWS Bedrock in the tenant's account
    "vertex_ai",          # Google Claude / Gemini via Vertex AI
    "custom_openai_compat",  # Any OpenAI-compatible endpoint (on-prem)
]


class TenantProviderOverride(BaseModel):
    """Tenant-level LLM provider override.

    Persisted as JSONB on ``tenants.provider_override_config``. The
    DB column is schema-free; this pydantic model is the
    application-layer contract validated on every write via the
    admin endpoint.
    """

    provider: ProviderKind = Field(
        ...,
        description="Which provider kind the override targets.",
    )
    endpoint_url: HttpUrl | None = Field(
        default=None,
        description=(
            "Fully-qualified inference endpoint URL. Required for "
            "azure_openai, anthropic_bedrock (regional endpoint), "
            "vertex_ai (regional endpoint), and custom_openai_compat. "
            "Optional for anthropic/openai (the provider's default "
            "URL is used when absent — the override still applies "
            "the tenant's own credential_ref)."
        ),
    )
    credential_ref: str = Field(
        ...,
        min_length=1,
        max_length=500,
        description=(
            "Opaque reference to the tenant's API credential. "
            "Resolved at call time via the platform secret resolver. "
            "Format is resolver-specific (e.g. 'gsm://project/key', "
            "'vault://path/field', 'env://TENANT_KEY_{ID}')."
        ),
    )
    model_id_map: dict[str, str] = Field(
        default_factory=dict,
        description=(
            "Optional map from platform model_id (e.g. "
            "'claude-opus-4-6') to the provider-specific identifier "
            "the override endpoint expects (e.g. "
            "'anthropic.claude-opus-4-6-v1:0' on Bedrock, or "
            "'gpt-5.4-turbo' if the customer is substituting "
            "OpenAI for Anthropic). Unmapped model IDs pass through "
            "unchanged."
        ),
    )
    fallback_to_shared: bool = Field(
        default=False,
        description=(
            "When True, a failure on the tenant's endpoint falls back "
            "to the platform's shared LLM providers. When False "
            "(default), failures raise — preferred for regulated "
            "customers who cannot allow any inference on the shared "
            "infra even as a fallback."
        ),
    )
    enabled: bool = Field(
        default=True,
        description=(
            "Master switch. When False the override is stored but "
            "not applied — lets an admin pre-provision the config "
            "before flipping the tenant over."
        ),
    )
    notes: str | None = Field(
        default=None,
        max_length=2000,
        description=(
            "Free-form notes (e.g. 'Tenant-provided Azure endpoint "
            "in eastus2, rotated quarterly, contact compliance@...'). "
            "Shown in the admin UI."
        ),
    )

    @field_validator("credential_ref")
    @classmethod
    def _validate_credential_ref_scheme(cls, value: str) -> str:
        """``credential_ref`` must use a recognised resolver scheme.

        Refuses to persist a bare secret (e.g. ``sk-...``) — that is
        both insecure (secrets shouldn't live in a config JSONB) and
        a misuse of the override contract.
        """
        lower = value.strip().lower()
        for scheme in ("gsm://", "vault://", "env://", "secret://"):
            if lower.startswith(scheme):
                return value
        raise ValueError(
            "credential_ref must use a resolver scheme "
            "(gsm://, vault://, env://, secret://) — never a raw "
            "secret value"
        )


async def get_tenant_provider_override(
    *, tenant_id: str, db: Any,
) -> Optional[TenantProviderOverride]:
    """Fetch the tenant's provider override, if configured.

    Returns ``None`` when:
      * the tenant has no row (unknown tenant_id)
      * the tenant's ``provider_override_config`` column is NULL
      * the stored JSONB fails pydantic validation (logged as a
        warning — the fetcher never raises on bad data; the admin
        endpoint is responsible for refusing invalid writes, so bad
        data here is a data-integrity signal, not a runtime failure)

    The returned override carries ``enabled: bool`` — callers should
    check both "is not None" AND "is enabled" before applying it.
    """
    try:
        stmt = select(TenantRow).where(TenantRow.id == tenant_id)
        tenant = (await db.execute(stmt)).scalar_one_or_none()
    # rationale: fetch is best-effort; degraded fallback is preferable to raising in the LLM hot path
    except Exception as e:
        logger.debug(
            "tenant_provider_override_fetch_failed",
            tenant_id=tenant_id, error=str(e)[:200],
        )
        return None

    if tenant is None:
        return None

    raw = getattr(tenant, "provider_override_config", None)
    if not raw:
        return None

    try:
        return TenantProviderOverride.model_validate(raw)
    # rationale: invalid override config is a data-quality issue, not a call-path error
    except Exception as e:
        logger.warning(
            "tenant_provider_override_invalid",
            tenant_id=tenant_id,
            error=str(e)[:400],
            hint=(
                "Stored provider_override_config failed pydantic "
                "validation. Admin must re-save a valid config "
                "or the tenant falls back to the shared chain."
            ),
        )
        return None


def validate_override_payload(payload: dict) -> TenantProviderOverride:
    """Validate a raw dict against the ``TenantProviderOverride``
    contract. Separated from the async fetch helper so admin routers
    can validate inbound POST bodies synchronously before hitting
    the DB.

    Raises pydantic.ValidationError on invalid input — routers
    should catch and return 400.
    """
    return TenantProviderOverride.model_validate(payload)


# ---------------------------------------------------------------------------
# Credential resolver (T-AE Phase 1 P1.6).
#
# Tenant overrides store credentials as resolver-scheme references
# (env://FOO, vault://path/key, gsm://proj/key, secret://id) rather
# than raw secret values. This function turns a reference into the
# actual secret string at call time.
#
# Today only ``env://`` is wired — it's the only scheme that works
# universally without a platform-specific dependency (Google Secret
# Manager SDK, HashiCorp Vault client, etc.). Other schemes raise
# NotImplementedError with a clear hint so operators know what to
# wire up for their deployment.
# ---------------------------------------------------------------------------


class CredentialResolutionError(RuntimeError):
    """Raised when a ``credential_ref`` cannot be resolved to a real
    secret value. Callers should treat this as a configuration error,
    not a runtime failure — the LLM path falls back to the shared
    chain when a tenant override's credential can't be resolved."""


def resolve_credential(credential_ref: str) -> str:
    """Resolve a ``credential_ref`` to its actual secret value.

    Supported schemes:

      * ``env://VARNAME`` — reads from ``os.environ``. The only
        fully-portable resolver and the one dev environments use.
        Missing env var raises CredentialResolutionError.

      * ``vault://``, ``gsm://``, ``secret://`` — recognised but not
        yet wired. Raise NotImplementedError with a hint. When your
        deployment needs one of these, extend this function with the
        appropriate client call.
    """
    import os

    if not credential_ref or not isinstance(credential_ref, str):
        raise CredentialResolutionError(
            f"credential_ref is empty or not a string: {credential_ref!r}"
        )

    if credential_ref.startswith("env://"):
        var_name = credential_ref[len("env://"):].strip()
        if not var_name:
            raise CredentialResolutionError(
                "env:// reference is missing a variable name"
            )
        value = os.environ.get(var_name)
        if not value:
            raise CredentialResolutionError(
                f"env var {var_name!r} is not set (or empty); cannot "
                f"resolve credential_ref={credential_ref!r}"
            )
        return value

    for scheme in ("vault://", "gsm://", "secret://"):
        if credential_ref.startswith(scheme):
            raise NotImplementedError(
                f"Resolver for {scheme!r} is not wired in this "
                f"deployment. Extend "
                f"cyrenza.llm.tenant_provider_override.resolve_credential "
                f"with the appropriate client call (HashiCorp Vault, "
                f"Google Secret Manager, etc.) for "
                f"{credential_ref!r}."
            )

    raise CredentialResolutionError(
        f"credential_ref uses an unknown scheme: {credential_ref!r}"
    )


def build_provider_client_from_override(
    override: TenantProviderOverride,
) -> Any:
    """Construct a provider-specific SDK client from a tenant override.

    Returns an instantiated async client matching the override's
    ``provider`` kind. Callers hold the returned client and stream
    through it instead of the shared platform provider.

    Supported provider kinds:

      * ``azure_openai``         — ``openai.AsyncAzureOpenAI`` bound
                                   to the tenant's ``endpoint_url``
                                   with API version 2024-10-01-preview.
      * ``openai``               — ``openai.AsyncOpenAI`` with the
                                   tenant's API key.
      * ``custom_openai_compat`` — ``openai.AsyncOpenAI`` pointed at
                                   the tenant's ``endpoint_url`` (for
                                   on-prem Llama / Mistral / DeepSeek
                                   behind an OpenAI-compatible server).
      * ``anthropic``            — ``anthropic.AsyncAnthropic`` with
                                   the tenant's API key.
      * ``anthropic_bedrock``    — ``anthropic.AsyncAnthropicBedrock``
                                   bound to the tenant's AWS region
                                   (parsed from endpoint_url).
      * ``vertex_ai``            — ``anthropic.AsyncAnthropicVertex``
                                   bound to project + region parsed
                                   from endpoint_url.

    Raises :class:`CredentialResolutionError` when the
    ``credential_ref`` cannot be resolved. Raises NotImplementedError
    for the provider kinds that need additional per-deployment
    wiring (bedrock / vertex require project / region conventions
    the caller hasn't committed to yet).
    """
    api_key = resolve_credential(override.credential_ref)

    if override.provider == "azure_openai":
        if not override.endpoint_url:
            raise CredentialResolutionError(
                "azure_openai override requires endpoint_url"
            )
        import openai
        return openai.AsyncAzureOpenAI(
            api_key=api_key,
            azure_endpoint=str(override.endpoint_url),
            api_version="2024-10-01-preview",
        )

    if override.provider == "openai":
        import openai
        return openai.AsyncOpenAI(api_key=api_key)

    if override.provider == "custom_openai_compat":
        if not override.endpoint_url:
            raise CredentialResolutionError(
                "custom_openai_compat override requires endpoint_url"
            )
        import openai
        return openai.AsyncOpenAI(
            api_key=api_key,
            base_url=str(override.endpoint_url),
        )

    if override.provider == "anthropic":
        import anthropic
        return anthropic.AsyncAnthropic(api_key=api_key)

    if override.provider == "anthropic_bedrock":
        raise NotImplementedError(
            "anthropic_bedrock override requires per-deployment wiring "
            "(AWS region + IAM role). Extend "
            "cyrenza.llm.tenant_provider_override.build_provider_client_from_override "
            "with your region-resolution convention before enabling."
        )

    if override.provider == "vertex_ai":
        raise NotImplementedError(
            "vertex_ai override requires per-deployment wiring "
            "(GCP project + region parsing from endpoint_url). "
            "Extend "
            "cyrenza.llm.tenant_provider_override.build_provider_client_from_override "
            "with your project-resolution convention before enabling."
        )

    raise CredentialResolutionError(
        f"Unknown provider kind: {override.provider!r}"
    )
