"""Tenant-level LLM provider override (T-AE Phase 0 P0.5).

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
