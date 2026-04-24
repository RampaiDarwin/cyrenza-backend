"""Credential resolution + client-build tests (T-AE Phase 1 P1.6).

Exercises the BYO-VPC inference wiring added in P1.6:

  * ``resolve_credential`` handles ``env://`` correctly, raises
    ``CredentialResolutionError`` on missing env var, raises
    ``NotImplementedError`` for unwired schemes (vault, gsm, secret)
    with a clear actionable message, and rejects unknown schemes.
  * ``build_provider_client_from_override`` constructs the correct
    SDK client type per provider kind.
  * Raw-secret credential refs are still rejected at validation
    time (already covered in test_tenant_provider_override.py —
    verified here again as a regression tripwire).
"""
from __future__ import annotations

from unittest.mock import patch

import pytest

from cyrenza.llm.tenant_provider_override import (
    CredentialResolutionError,
    TenantProviderOverride,
    build_provider_client_from_override,
    resolve_credential,
)


# ---------------------------------------------------------------------------
# resolve_credential — scheme dispatch.
# ---------------------------------------------------------------------------


class TestResolveCredential:

    def test_env_scheme_reads_os_environ(self, monkeypatch):
        monkeypatch.setenv("TEST_LLM_KEY", "sk-test-value-123")
        got = resolve_credential("env://TEST_LLM_KEY")
        assert got == "sk-test-value-123"

    def test_env_scheme_missing_var_raises(self, monkeypatch):
        monkeypatch.delenv("ABSENT_VAR", raising=False)
        with pytest.raises(CredentialResolutionError) as exc_info:
            resolve_credential("env://ABSENT_VAR")
        assert "ABSENT_VAR" in str(exc_info.value)

    def test_env_scheme_empty_var_raises(self, monkeypatch):
        monkeypatch.setenv("EMPTY_VAR", "")
        with pytest.raises(CredentialResolutionError):
            resolve_credential("env://EMPTY_VAR")

    def test_env_scheme_missing_name_raises(self):
        with pytest.raises(CredentialResolutionError):
            resolve_credential("env://")

    @pytest.mark.parametrize("ref", [
        "vault://secret/data/tenant/x#key",
        "gsm://project/my-key",
        "secret://abc-123",
    ])
    def test_unwired_schemes_raise_not_implemented(self, ref):
        with pytest.raises(NotImplementedError) as exc_info:
            resolve_credential(ref)
        msg = str(exc_info.value)
        assert "resolve_credential" in msg
        assert ref in msg  # include the reference so operators know what to fix

    def test_unknown_scheme_raises_resolution_error(self):
        with pytest.raises(CredentialResolutionError):
            resolve_credential("futuristic-scheme://x/y")

    def test_empty_ref_raises(self):
        with pytest.raises(CredentialResolutionError):
            resolve_credential("")

    def test_non_string_ref_raises(self):
        with pytest.raises(CredentialResolutionError):
            resolve_credential(None)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# build_provider_client_from_override — SDK client construction per kind.
# ---------------------------------------------------------------------------


def _override(provider: str, **extra) -> TenantProviderOverride:
    """Factory for overrides; defaults fields that aren't the focus."""
    payload = {
        "provider": provider,
        "credential_ref": "env://TEST_BYO_KEY",
    }
    payload.update(extra)
    return TenantProviderOverride.model_validate(payload)


class TestBuildProviderClient:

    def test_azure_openai_constructs_async_azure_client(self, monkeypatch):
        monkeypatch.setenv("TEST_BYO_KEY", "fake-azure-key")
        override = _override(
            "azure_openai",
            endpoint_url="https://test-tenant.openai.azure.com",
        )
        with patch("openai.AsyncAzureOpenAI") as mock_cls:
            build_provider_client_from_override(override)
            mock_cls.assert_called_once()
            kwargs = mock_cls.call_args.kwargs
            assert kwargs["api_key"] == "fake-azure-key"
            assert kwargs["azure_endpoint"] == (
                "https://test-tenant.openai.azure.com/"
            )
            assert kwargs["api_version"] == "2024-10-01-preview"

    def test_azure_openai_without_endpoint_raises(self, monkeypatch):
        monkeypatch.setenv("TEST_BYO_KEY", "k")
        override = _override("azure_openai")  # no endpoint_url
        with pytest.raises(CredentialResolutionError) as exc_info:
            build_provider_client_from_override(override)
        assert "endpoint_url" in str(exc_info.value)

    def test_openai_byo_key_constructs_async_openai(self, monkeypatch):
        monkeypatch.setenv("TEST_BYO_KEY", "fake-openai-key")
        override = _override("openai")
        with patch("openai.AsyncOpenAI") as mock_cls:
            build_provider_client_from_override(override)
            mock_cls.assert_called_once_with(api_key="fake-openai-key")

    def test_custom_openai_compat_uses_base_url(self, monkeypatch):
        monkeypatch.setenv("TEST_BYO_KEY", "fake-onprem-key")
        override = _override(
            "custom_openai_compat",
            endpoint_url="https://llm.internal.company.com/v1",
        )
        with patch("openai.AsyncOpenAI") as mock_cls:
            build_provider_client_from_override(override)
            kwargs = mock_cls.call_args.kwargs
            assert kwargs["api_key"] == "fake-onprem-key"
            assert kwargs["base_url"] == (
                "https://llm.internal.company.com/v1"
            )

    def test_custom_openai_compat_without_endpoint_raises(self, monkeypatch):
        monkeypatch.setenv("TEST_BYO_KEY", "k")
        override = _override("custom_openai_compat")
        with pytest.raises(CredentialResolutionError):
            build_provider_client_from_override(override)

    def test_anthropic_byo_key_constructs_async_anthropic(self, monkeypatch):
        monkeypatch.setenv("TEST_BYO_KEY", "fake-anthropic-key")
        override = _override("anthropic")
        with patch("anthropic.AsyncAnthropic") as mock_cls:
            build_provider_client_from_override(override)
            mock_cls.assert_called_once_with(api_key="fake-anthropic-key")

    def test_anthropic_bedrock_raises_not_implemented(self, monkeypatch):
        """Bedrock wiring is deployment-specific (AWS region + IAM);
        this raises until the operator commits to a convention."""
        monkeypatch.setenv("TEST_BYO_KEY", "k")
        override = _override(
            "anthropic_bedrock",
            endpoint_url="https://bedrock-runtime.us-east-1.amazonaws.com",
        )
        with pytest.raises(NotImplementedError) as exc_info:
            build_provider_client_from_override(override)
        assert "anthropic_bedrock" in str(exc_info.value)

    def test_vertex_ai_raises_not_implemented(self, monkeypatch):
        monkeypatch.setenv("TEST_BYO_KEY", "k")
        override = _override(
            "vertex_ai",
            endpoint_url="https://us-central1-aiplatform.googleapis.com",
        )
        with pytest.raises(NotImplementedError):
            build_provider_client_from_override(override)

    def test_credential_resolution_failure_propagates(self, monkeypatch):
        """If the credential can't be resolved, client construction
        fails before any SDK call — protecting against constructing a
        client with an empty key."""
        monkeypatch.delenv("MISSING_KEY", raising=False)
        override = TenantProviderOverride.model_validate({
            "provider": "anthropic",
            "credential_ref": "env://MISSING_KEY",
        })
        with pytest.raises(CredentialResolutionError):
            build_provider_client_from_override(override)


# ---------------------------------------------------------------------------
# Raw-secret rejection (regression tripwire — already covered in
# test_tenant_provider_override.py but worth re-asserting here too).
# ---------------------------------------------------------------------------


def test_raw_sk_style_secret_still_rejected_at_validation():
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        TenantProviderOverride.model_validate({
            "provider": "anthropic",
            "credential_ref": "sk-ant-raw-secret-must-fail",
        })
