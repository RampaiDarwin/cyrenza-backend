"""Code-level Auth0 identity contract."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException

from cyrenza.auth.auth0 import PLATFORM_PERMISSION, validate_auth0_token


def _b64url(value: int) -> str:
    raw = value.to_bytes((value.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


@dataclass
class _Settings:
    auth0_domain: str = "tenant.eu.auth0.com"
    auth0_audience: str = "https://api.cyrenza.com"


@pytest.fixture
def auth0_signing_material():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    numbers = private_key.public_key().public_numbers()
    jwks = {
        "keys": [{
            "kty": "RSA",
            "kid": "test-key",
            "use": "sig",
            "alg": "RS256",
            "n": _b64url(numbers.n),
            "e": _b64url(numbers.e),
        }]
    }
    return private_key, jwks


def _token(private_key, **overrides):
    now = datetime.now(UTC)
    payload = {
        "sub": "auth0|user-1",
        "org_id": "org_firm_1",
        "iss": "https://tenant.eu.auth0.com/",
        "aud": "https://api.cyrenza.com",
        "iat": now,
        "exp": now + timedelta(minutes=5),
        "email": "analyst@example.com",
        "permissions": ["deals:read"],
    }
    payload.update(overrides)
    return jwt.encode(
        payload,
        private_key,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )


def test_valid_token_requires_and_returns_organization(auth0_signing_material):
    private_key, jwks = auth0_signing_material
    claims = validate_auth0_token(
        _token(private_key),
        settings=_Settings(),  # type: ignore[arg-type]
        jwks=jwks,
    )

    assert claims.subject == "auth0|user-1"
    assert claims.organization_id == "org_firm_1"
    assert claims.permissions == ("deals:read",)


def test_token_without_organization_is_rejected(auth0_signing_material):
    private_key, jwks = auth0_signing_material
    with pytest.raises(HTTPException) as exc:
        validate_auth0_token(
            _token(private_key, org_id=None),
            settings=_Settings(),  # type: ignore[arg-type]
            jwks=jwks,
        )
    assert exc.value.status_code == 401


def test_wrong_audience_is_rejected(auth0_signing_material):
    private_key, jwks = auth0_signing_material
    with pytest.raises(HTTPException):
        validate_auth0_token(
            _token(private_key, aud="https://other.example"),
            settings=_Settings(),  # type: ignore[arg-type]
            jwks=jwks,
        )


def test_platform_permission_name_is_stable():
    assert PLATFORM_PERMISSION == "cyrenza:platform:operate"
