"""Tests for the tenant-level LLM provider override (T-AE Phase 0 P0.5).

Two layers:

  * Pure pydantic contract — valid payloads accepted, invalid
    payloads rejected, raw-secret credential values refused.
  * Async DB fetch — ``get_tenant_provider_override`` returns None
    for unset tenants, a validated object for configured tenants,
    and None (with a warning log) for stored JSONB that fails
    validation (data-integrity safety net).

Admin-endpoint wiring is covered by ``test_api_admin.py`` —
keeping the scope here to the pydantic + fetch layer.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from cyrenza.llm.tenant_provider_override import (
    TenantProviderOverride,
    get_tenant_provider_override,
    validate_override_payload,
)
from cyrenza.models import TenantRow


# ---------------------------------------------------------------------------
# Pydantic contract.
# ---------------------------------------------------------------------------


class TestTenantProviderOverrideModel:

    def test_minimal_azure_openai_valid(self):
        override = TenantProviderOverride(
            provider="azure_openai",
            endpoint_url="https://my-tenant.openai.azure.com",
            credential_ref="gsm://tenant-01/azure-key",
        )
        assert override.provider == "azure_openai"
        assert override.fallback_to_shared is False  # default
        assert override.enabled is True  # default

    def test_anthropic_bedrock_valid(self):
        override = TenantProviderOverride(
            provider="anthropic_bedrock",
            endpoint_url="https://bedrock-runtime.us-east-1.amazonaws.com",
            credential_ref="vault://aws/tenant-01/bedrock",
            model_id_map={
                "claude-opus-4-6": "anthropic.claude-opus-4-6-v1:0",
            },
        )
        assert override.model_id_map["claude-opus-4-6"] == (
            "anthropic.claude-opus-4-6-v1:0"
        )

    def test_custom_openai_compat_valid(self):
        """On-prem Llama / Mistral behind an OpenAI-compatible endpoint."""
        override = TenantProviderOverride(
            provider="custom_openai_compat",
            endpoint_url="https://llm.internal.tenant.com/v1",
            credential_ref="env://TENANT_01_LLM_KEY",
        )
        assert override.provider == "custom_openai_compat"

    def test_bare_anthropic_key_without_endpoint_valid(self):
        """A BYO Anthropic/OpenAI key can omit endpoint_url — the
        provider's default URL is used, the override is purely about
        routing the tenant's calls through their own API key."""
        override = TenantProviderOverride(
            provider="anthropic",
            credential_ref="secret://tenant-01/anthropic-key",
        )
        assert override.endpoint_url is None
        assert override.provider == "anthropic"

    def test_unknown_provider_rejected(self):
        with pytest.raises(ValidationError):
            TenantProviderOverride(
                provider="totally-made-up",  # type: ignore[arg-type]
                credential_ref="secret://ok/ref",
            )

    def test_raw_sk_style_secret_rejected(self):
        """credential_ref must be a resolver reference, not a raw
        secret value (sk-... would live forever in the JSONB)."""
        with pytest.raises(ValidationError):
            TenantProviderOverride(
                provider="anthropic",
                credential_ref="sk-ant-real-secret-value",
            )

    def test_empty_credential_ref_rejected(self):
        with pytest.raises(ValidationError):
            TenantProviderOverride(
                provider="anthropic",
                credential_ref="",
            )

    def test_credential_ref_with_vault_scheme_accepted(self):
        TenantProviderOverride(
            provider="anthropic",
            credential_ref="vault://secret/data/tenants/t-01#api_key",
        )

    def test_credential_ref_with_env_scheme_accepted(self):
        TenantProviderOverride(
            provider="anthropic",
            credential_ref="env://TENANT_01_ANTHROPIC_KEY",
        )

    def test_model_id_map_default_empty(self):
        override = TenantProviderOverride(
            provider="anthropic",
            credential_ref="secret://foo/bar",
        )
        assert override.model_id_map == {}

    def test_enabled_false_stored(self):
        override = TenantProviderOverride(
            provider="anthropic",
            credential_ref="secret://foo/bar",
            enabled=False,
        )
        assert override.enabled is False


class TestValidateOverridePayload:

    def test_valid_dict_returns_model(self):
        got = validate_override_payload({
            "provider": "azure_openai",
            "endpoint_url": "https://x.openai.azure.com",
            "credential_ref": "gsm://t/key",
        })
        assert isinstance(got, TenantProviderOverride)

    def test_invalid_dict_raises_validation_error(self):
        with pytest.raises(ValidationError):
            validate_override_payload({
                "provider": "anthropic",
                "credential_ref": "raw-sk-...",  # no scheme
            })


# ---------------------------------------------------------------------------
# DB fetch.
# ---------------------------------------------------------------------------


async def _seed_tenant(
    db_session, tenant_id: str, *,
    override_config: dict | None = None,
) -> TenantRow:
    t = TenantRow(
        id=tenant_id,
        name=f"Test {tenant_id}",
        slug=tenant_id,
        provider_override_config=override_config,
    )
    db_session.add(t)
    await db_session.flush()
    return t


@pytest.mark.asyncio
async def test_fetch_unknown_tenant_returns_none(db_session):
    got = await get_tenant_provider_override(
        tenant_id="no-such-tenant", db=db_session,
    )
    assert got is None


@pytest.mark.asyncio
async def test_fetch_tenant_without_override_returns_none(db_session):
    await _seed_tenant(db_session, "t-no-override")
    got = await get_tenant_provider_override(
        tenant_id="t-no-override", db=db_session,
    )
    assert got is None


@pytest.mark.asyncio
async def test_fetch_tenant_with_valid_override_returns_model(db_session):
    await _seed_tenant(
        db_session,
        "t-with-override",
        override_config={
            "provider": "azure_openai",
            "endpoint_url": "https://x.openai.azure.com",
            "credential_ref": "gsm://tenant-01/azure-key",
            "fallback_to_shared": False,
            "enabled": True,
        },
    )
    got = await get_tenant_provider_override(
        tenant_id="t-with-override", db=db_session,
    )
    assert got is not None
    assert got.provider == "azure_openai"
    assert got.enabled is True


@pytest.mark.asyncio
async def test_fetch_with_disabled_override_returns_model_with_enabled_false(
    db_session,
):
    """A disabled override is still returned — callers decide what to
    do based on ``enabled``. The fetcher's job is to surface what's
    stored, not to filter."""
    await _seed_tenant(
        db_session,
        "t-disabled-override",
        override_config={
            "provider": "anthropic",
            "credential_ref": "secret://t/key",
            "enabled": False,
        },
    )
    got = await get_tenant_provider_override(
        tenant_id="t-disabled-override", db=db_session,
    )
    assert got is not None
    assert got.enabled is False


@pytest.mark.asyncio
async def test_fetch_with_invalid_jsonb_returns_none(db_session):
    """Bad data in the JSONB is a data-quality issue — the fetcher
    logs a warning and returns None rather than raising, so one
    invalid row doesn't take down the LLM call path for the tenant."""
    await _seed_tenant(
        db_session,
        "t-bad-json",
        # No credential_ref — pydantic will reject.
        override_config={"provider": "anthropic"},
    )
    got = await get_tenant_provider_override(
        tenant_id="t-bad-json", db=db_session,
    )
    assert got is None


@pytest.mark.asyncio
async def test_fetch_with_null_config_returns_none(db_session):
    """NULL column is the same as missing — returns None."""
    await _seed_tenant(
        db_session, "t-null-config", override_config=None,
    )
    got = await get_tenant_provider_override(
        tenant_id="t-null-config", db=db_session,
    )
    assert got is None
