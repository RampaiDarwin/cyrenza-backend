"""Fail-closed authorization for AI/search provider egress.

This is not a model router. It answers one question immediately before a
network call: may this firm's current data class be sent to this provider under
the configured region, retention, training and contractual boundary?
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import structlog

from cyrenza.config import Settings, get_settings
from cyrenza.db import get_current_tenant

logger = structlog.get_logger(__name__)

LOCAL_ENVIRONMENTS = frozenset({"development", "test"})


class AIEgressDeniedError(PermissionError):
    """The deployed provider contract does not authorize this request."""


@dataclass(frozen=True)
class AIEgressDecision:
    tenant_id: str | None
    provider: str
    region: str
    purpose: str
    data_class: str
    contract_reference: str
    zero_training: bool
    max_retention_days: int
    authorized: bool
    reason: str
    endpoint: str = ""
    policy_fingerprint: str = ""
    pricing: dict[str, Any] = field(default_factory=dict)
    model_release: dict[str, Any] = field(default_factory=dict)


def validate_provider_pricing(pricing: Any) -> None:
    """Optional exact-product rate cards; no unknown-model price fallback."""
    if not isinstance(pricing, dict):
        raise ValueError("Provider pricing must map exact model/product IDs to rate cards")
    units = {"input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens", "requests"}
    for product, card in pricing.items():
        if not isinstance(product, str) or not product or "*" in product or not isinstance(card, dict):
            raise ValueError("Pricing requires exact product identifiers")
        for key in ("version", "source_reference"):
            if not isinstance(card.get(key), str) or not card[key].strip():
                raise ValueError(f"Pricing requires {key}")
        if card.get("currency") != "USD":
            raise ValueError("Provider pricing currently supports explicit USD rates only")
        rates = card.get("usd_per_unit")
        if not isinstance(rates, dict) or not rates or set(rates) - units:
            raise ValueError("Pricing requires supported per-unit rates")
        if "input_tokens" in rates and type(card.get("input_includes_cache")) is not bool:
            raise ValueError("Token pricing must declare whether input includes cached tokens")
        for rate in rates.values():
            try:
                value = Decimal(rate) if isinstance(rate, str) and len(rate) <= 40 else Decimal("NaN")
            except InvalidOperation as exc:
                raise ValueError("Pricing rates must be decimal strings") from exc
            exponent = value.as_tuple().exponent
            if not value.is_finite() or value < 0 or value > 1_000_000 or not isinstance(exponent, int) or exponent < -12:
                raise ValueError("Pricing rates must be finite non-negative decimal strings (up to 12 places)")


def canonical_endpoint(value: str) -> str:
    """Exact HTTPS base, including deployment path; no credentials or query."""
    if not isinstance(value, str):
        raise AIEgressDeniedError("An exact HTTPS provider endpoint is required")
    parts = urlsplit(value)
    if (
        parts.scheme != "https" or not parts.hostname
        or parts.username or parts.password or parts.query or parts.fragment
        or "*" in value or "\\" in value
        or any(part in {".", ".."} for part in parts.path.split("/"))
    ):
        raise AIEgressDeniedError("An exact HTTPS provider endpoint is required")
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path.rstrip("/"), "", ""))


def endpoint_region(endpoint: str) -> str:
    """Routing scope, not proof of provider-side residency or retention."""
    host = urlsplit(endpoint).hostname
    return {
        "api.openai.com": "global",
        "eu.api.openai.com": "eu",
        "us.api.openai.com": "us",
        "api.anthropic.com": "global",
        "generativelanguage.googleapis.com": "global",
        "api.parallel.ai": "global",
        "google.serper.dev": "global",
    }.get(host or "", "unspecified")


def parse_ai_egress_policy(raw: str) -> dict[str, Any]:
    """Parse and structurally validate the deployed policy document."""
    if not raw.strip():
        raise ValueError("AI_EGRESS_POLICY_JSON is required")
    try:
        policy = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("AI_EGRESS_POLICY_JSON must be valid JSON") from exc
    if not isinstance(policy, dict):
        raise ValueError("AI egress policy must be an object")
    tenants = policy.get("tenants")
    if not isinstance(tenants, dict) or not tenants:
        raise ValueError("AI egress policy must define tenant provider contracts")
    for tenant_id, tenant_policy in tenants.items():
        if not isinstance(tenant_id, str) or not tenant_id:
            raise ValueError("AI egress tenant identifiers must be non-empty strings")
        if not isinstance(tenant_policy, dict):
            raise ValueError(f"AI egress policy for {tenant_id} must be an object")
        providers = tenant_policy.get("providers")
        if not isinstance(providers, dict) or not providers:
            raise ValueError(f"AI egress policy for {tenant_id} has no providers")
        for provider, contract in providers.items():
            if not isinstance(provider, str) or not isinstance(contract, dict):
                raise ValueError("AI egress provider contracts must be objects")
            regions = contract.get("regions")
            if not isinstance(regions, list) or not regions or not all(
                isinstance(region, str) and region for region in regions
            ):
                raise ValueError(f"AI egress provider {provider} needs regions")
            if contract.get("zero_training") is not True:
                raise ValueError(
                    f"AI egress provider {provider} must prohibit training"
                )
            retention = contract.get("max_retention_days")
            if type(retention) is not int or retention != 0:
                raise ValueError(
                    f"AI egress provider {provider} must have zero retention"
                )
            if not str(contract.get("contract_reference") or "").strip():
                raise ValueError(
                    f"AI egress provider {provider} needs a contract reference"
                )
            data_classes = contract.get("data_classes")
            if not isinstance(data_classes, list) or not data_classes or not all(
                isinstance(value, str) and value for value in data_classes
            ):
                raise ValueError(
                    f"AI egress provider {provider} needs allowed data classes"
                )
            endpoints = contract.get("endpoints")
            if not isinstance(endpoints, list) or not endpoints:
                raise ValueError(f"AI egress provider {provider} needs exact endpoints")
            for endpoint in endpoints:
                try:
                    canonical_endpoint(endpoint)
                except (AIEgressDeniedError, TypeError, ValueError) as exc:
                    raise ValueError(f"Invalid endpoint for provider {provider}") from exc
            validate_provider_pricing(contract.get("pricing", {}))
    return policy


def validate_ai_egress_configuration(settings: Settings | Any) -> None:
    """Validate deployed configuration without authorizing a specific call."""
    if str(getattr(settings, "environment", "")) in LOCAL_ENVIRONMENTS:
        return
    parse_ai_egress_policy(str(getattr(settings, "ai_egress_policy_json", "")))


def authorize_ai_egress(
    *,
    provider: str,
    purpose: str,
    data_class: str,
    tenant_id: str | None = None,
    settings: Settings | Any | None = None,
    endpoint: str = "",
    region: str | None = None,
) -> AIEgressDecision:
    """Authorize one concrete provider call or raise before network egress."""
    configured = settings or get_settings()
    environment = str(getattr(configured, "environment", ""))
    resolved_tenant = tenant_id or get_current_tenant()
    region = region if region is not None else endpoint_region(endpoint)
    if environment in LOCAL_ENVIRONMENTS:
        return AIEgressDecision(
            tenant_id=resolved_tenant,
            provider=provider,
            region=region or "local",
            purpose=purpose,
            data_class=data_class,
            contract_reference="local-non-production",
            zero_training=False,
            max_retention_days=0,
            authorized=True,
            reason="local_environment",
            endpoint=endpoint,
        )
    if not resolved_tenant:
        raise AIEgressDeniedError("AI egress requires an established firm boundary")
    try:
        policy = parse_ai_egress_policy(
            str(getattr(configured, "ai_egress_policy_json", ""))
        )
    except ValueError as exc:
        raise AIEgressDeniedError("AI egress policy is invalid") from exc
    tenant_policy = policy["tenants"].get(resolved_tenant)
    if not isinstance(tenant_policy, dict):
        raise AIEgressDeniedError(
            "This firm has no approved AI provider policy"
        )
    contract = (tenant_policy.get("providers") or {}).get(provider)
    if not isinstance(contract, dict):
        raise AIEgressDeniedError(
            f"Provider {provider!r} is not approved for this firm"
        )
    actual_endpoint = canonical_endpoint(endpoint)
    if actual_endpoint not in {canonical_endpoint(item) for item in contract["endpoints"]}:
        raise AIEgressDeniedError("The provider endpoint is not approved for this firm")
    if region not in set(contract["regions"]):
        raise AIEgressDeniedError(
            f"Provider {provider!r} is not approved in region {region!r}"
        )
    if data_class not in set(contract["data_classes"]):
        raise AIEgressDeniedError(
            f"Provider {provider!r} is not approved for {data_class!r} data"
        )
    if contract.get("zero_training") is not True:
        raise AIEgressDeniedError("Provider training prohibition is not established")
    retention = int(contract.get("max_retention_days", -1))
    if retention != 0:
        raise AIEgressDeniedError("Provider zero-retention is not established")
    decision = AIEgressDecision(
        tenant_id=resolved_tenant,
        provider=provider,
        region=region,
        purpose=purpose,
        data_class=data_class,
        contract_reference=str(contract["contract_reference"]),
        zero_training=True,
        max_retention_days=retention,
        authorized=True,
        reason="tenant_provider_contract",
        endpoint=actual_endpoint,
        policy_fingerprint=hashlib.sha256(
            json.dumps(tenant_policy, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
        pricing=contract.get("pricing", {}),
    )
    logger.info(
        "ai_egress_authorized",
        tenant_id=resolved_tenant,
        provider=provider,
        region=region,
        purpose=purpose,
        data_class=data_class,
        contract_reference=decision.contract_reference,
    )
    return decision


__all__ = [
    "AIEgressDecision",
    "AIEgressDeniedError",
    "authorize_ai_egress",
    "parse_ai_egress_policy",
    "validate_ai_egress_configuration",
]
