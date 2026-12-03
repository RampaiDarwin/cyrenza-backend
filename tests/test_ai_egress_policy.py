"""Tenant-bound AI provider egress is decided before network access."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from cyrenza.security.ai_egress import (
    AIEgressDeniedError,
    authorize_ai_egress,
    parse_ai_egress_policy,
)


def _policy(*, zero_training: bool = True, retention: int = 0) -> str:
    return json.dumps({
        "tenants": {
            "firm-1": {
                "providers": {
                    "openai": {
                        "regions": ["eu"],
                        "endpoints": ["https://eu.api.openai.com/v1"],
                        "zero_training": zero_training,
                        "max_retention_days": retention,
                        "contract_reference": "dpa-2026-01",
                        "data_classes": [
                            "authorized_professional_context",
                            "vault_evidence",
                        ],
                    },
                },
            },
        },
    })


def _settings(policy: str | None = None):
    return SimpleNamespace(
        environment="production",
        ai_egress_policy_json=policy if policy is not None else _policy(),
    )


def test_deployed_egress_requires_the_exact_firm_provider_contract():
    decision = authorize_ai_egress(
        tenant_id="firm-1",
        provider="openai",
        endpoint="https://eu.api.openai.com/v1",
        purpose="assistant_turn",
        data_class="authorized_professional_context",
        settings=_settings(),
    )
    assert decision.authorized is True
    assert decision.contract_reference == "dpa-2026-01"
    assert decision.max_retention_days == 0


@pytest.mark.parametrize(
    ("tenant", "provider", "region", "data_class"),
    (
        (None, "openai", "eu", "vault_evidence"),
        ("firm-2", "openai", "eu", "vault_evidence"),
        ("firm-1", "google", "eu", "vault_evidence"),
        ("firm-1", "openai", "us-east-1", "vault_evidence"),
        ("firm-1", "openai", "eu", "public_research_query"),
    ),
)
def test_deployed_egress_fails_closed(
    tenant: str | None,
    provider: str,
    region: str,
    data_class: str,
):
    settings = _settings()
    with pytest.raises(AIEgressDeniedError):
        authorize_ai_egress(
            tenant_id=tenant,
            provider=provider,
            endpoint="https://eu.api.openai.com/v1",
            region=region,
            purpose="test",
            data_class=data_class,
            settings=settings,
        )


@pytest.mark.parametrize(
    "policy",
    ("", "[]", _policy(zero_training=False), _policy(retention=1)),
)
def test_invalid_provider_contracts_are_rejected(policy: str):
    with pytest.raises(ValueError):
        parse_ai_egress_policy(policy)


def test_local_development_does_not_require_a_customer_contract():
    decision = authorize_ai_egress(
        provider="openai",
        purpose="test",
        data_class="vault_evidence",
        settings=SimpleNamespace(
            environment="test",
            ai_egress_policy_json="",
        ),
    )
    assert decision.authorized is True
    assert decision.reason == "local_environment"


@pytest.mark.parametrize("endpoint", [
    "https://api.openai.com/v1", "https://eu.api.openai.com.evil.example/v1",
    "http://eu.api.openai.com/v1", "https://user:secret@eu.api.openai.com/v1",
    "https://eu.api.openai.com/v1?key=secret", "https://eu.api.openai.com/v1/../v2",
    "https://eu.api.openai.com/v2", None,
])
def test_endpoint_must_match_even_when_provider_and_region_are_approved(endpoint):
    with pytest.raises((AIEgressDeniedError, TypeError)):
        authorize_ai_egress(
            tenant_id="firm-1", provider="openai", endpoint=endpoint, region="eu",
            purpose="test", data_class="vault_evidence", settings=_settings(),
        )


def test_boolean_is_not_a_retention_duration():
    with pytest.raises(ValueError):
        parse_ai_egress_policy(_policy(retention=False))


@pytest.mark.asyncio
async def test_cached_transport_cannot_bypass_endpoint_policy(monkeypatch):
    from cyrenza.db import _current_tenant_id
    from cyrenza.llm import providers
    from cyrenza.llm.registry import get_model
    from cyrenza.security import ai_egress

    settings = _settings()
    monkeypatch.setattr(providers, "get_settings", lambda: settings)
    monkeypatch.setattr(ai_egress, "get_settings", lambda: settings)
    provider = providers.OpenAIProvider()
    provider._client = SimpleNamespace(base_url="https://unapproved.example/v1")
    calls = []

    async def raw_stream(*args, **kwargs):
        calls.append(True)
        yield providers.MessageEnd()

    monkeypatch.setattr(provider, "stream", raw_stream)
    token = _current_tenant_id.set("firm-1")
    try:
        with pytest.raises(AIEgressDeniedError):
            await providers.stream_model(provider, get_model("gpt-5.4"), "", [], None, 0, 10)
    finally:
        _current_tenant_id.reset(token)
    assert calls == []


@pytest.mark.asyncio
async def test_denial_does_not_open_shared_provider_circuit():
    from cyrenza.observability.circuit_breaker import AsyncCircuitBreaker, CircuitState

    breaker = AsyncCircuitBreaker("egress-test", failure_threshold=1)

    async def denied():
        raise AIEgressDeniedError("Firm has not approved this destination")

    for _ in range(3):
        with pytest.raises(AIEgressDeniedError):
            await breaker.call(denied)
    assert breaker.state == CircuitState.CLOSED
    assert breaker.snapshot()["failure_count"] == 0
    breaker.force_state(CircuitState.HALF_OPEN)
    with pytest.raises(AIEgressDeniedError):
        await breaker.call(denied)
    assert breaker.snapshot()["half_open_calls"] == 0


def test_bedrock_cross_region_profile_is_not_a_single_region(monkeypatch):
    from cyrenza.llm import providers
    from cyrenza.llm.registry import get_model

    settings = SimpleNamespace(
        anthropic_transport="bedrock", bedrock_model_id="eu.anthropic.claude-sonnet-test",
        bedrock_model_id_background="", bedrock_model_id_expert="",
    )
    monkeypatch.setattr(providers, "get_settings", lambda: settings)
    provider = providers.AnthropicProvider()
    provider._client = SimpleNamespace(
        base_url="https://bedrock-runtime.eu-west-1.amazonaws.com", aws_region="eu-west-1",
    )
    name, _, scope = providers._egress_destination(provider, get_model("claude-sonnet-4-6"))
    assert name == "bedrock"
    assert scope == "cross-region:eu"


@pytest.mark.asyncio
async def test_unapproved_fallback_never_receives_firm_context(monkeypatch):
    from cyrenza.llm import providers, registry
    from cyrenza.security import ai_egress

    monkeypatch.setattr(registry, "live_equivalent_model", lambda value: value)
    monkeypatch.setattr(providers, "get_settings", lambda: SimpleNamespace(environment="test", llm_retry_max_attempts=0))
    primary = registry.get_model("gpt-5.4")
    fallback = registry.get_model("claude-sonnet-4-6")
    monkeypatch.setattr(providers, "get_fallback_models", lambda name: [fallback])
    allowed_calls = []

    def authorize(**kwargs):
        allowed_calls.append(kwargs["provider"])
        raise AIEgressDeniedError("Unapproved provider")

    monkeypatch.setattr(ai_egress, "authorize_ai_egress", authorize)

    class Provider:
        def __init__(self, name):
            self.name = name

        async def stream(self, **kwargs):
            pytest.fail("Denied primary or fallback reached the network")
            yield

    monkeypatch.setattr(providers, "get_provider", Provider)
    with pytest.raises(AIEgressDeniedError):
        await providers.stream_with_fallback(primary, "Firm confidential context", [], None, 0, 10)
    assert allowed_calls == [primary.provider, fallback.provider]
