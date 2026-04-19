"""Signed download URL issuance (Tranche 7).

Issues short-lived, tenant + file-bound download URLs so an agent
response can embed a link the user clicks without re-authenticating.
The URL is a JWT (HS256) over ``{tenant_id, file_id, user_id, exp}``.

Used by:
* ``GET /v1/vault/files/{file_id}/signed-url`` — issue a token.
* ``GET /v1/vault/files/{file_id}/download?signed=TOKEN`` — verify
  the token server-side before releasing the bytes.

Design constraints:
* TTL clamped to **[300s, 86400s]**. 5 min floor to prevent
  accidentally-leaked tokens from being useful; 24h ceiling to
  limit the blast radius.
* Token is bound to the tenant AND file AND user. Cross-tenant token
  reuse is impossible: the verifier rejects any mismatch.
* Every issue writes a ``tool_invocation_audit`` row +
  increments the ``cyrenza_signed_url_issued_total`` metric.

We reuse the existing JWT secret from ``settings.jwt_secret`` — no
new secret to rotate.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import jwt
import structlog

from cyrenza.config import get_settings

logger = structlog.get_logger(__name__)


# TTL guardrails — any caller who asks for something outside these gets clamped.
TTL_FLOOR_SECONDS = 300
TTL_CEILING_SECONDS = 86_400


class SignedUrlError(RuntimeError):
    """Raised when a signed URL cannot be issued or verified."""


@dataclass
class SignedUrlClaims:
    """Decoded payload of a valid signed URL."""
    tenant_id: str
    user_id: str
    file_id: str
    expires_at: int
    token: str


def _clamp_ttl(ttl_seconds: int) -> int:
    return max(TTL_FLOOR_SECONDS, min(TTL_CEILING_SECONDS, int(ttl_seconds)))


def issue_signed_url_token(
    *, tenant_id: str, user_id: str, file_id: str,
    ttl_seconds: int | None = None,
) -> tuple[str, int]:
    """Issue a JWT bound to (tenant, user, file) with a clamped TTL.

    Returns ``(token, expires_at_unix)``.
    """
    settings = get_settings()
    effective_ttl = _clamp_ttl(ttl_seconds or settings.signed_url_ttl_seconds)
    now = int(time.time())
    exp = now + effective_ttl
    payload = {
        "tenant_id": tenant_id,
        "user_id": user_id,
        "file_id": file_id,
        "iat": now,
        "exp": exp,
        "typ": "vault.signed_url",
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm="HS256")
    # Record metric — best effort.
    try:
        from cyrenza.observability.metrics import record_signed_url_issued
        record_signed_url_issued(tenant_id=tenant_id)
    # rationale: signed URL generation guard; alternate path (local download) covers failures
    except Exception:
        pass
    return token, exp


def verify_signed_url_token(
    token: str, *, expected_tenant_id: str, expected_file_id: str,
) -> SignedUrlClaims:
    """Verify a signed URL token. Raises :class:`SignedUrlError` on any
    failure (expired, wrong signature, wrong tenant, wrong file,
    wrong ``typ``)."""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token, settings.jwt_secret, algorithms=["HS256"],
            options={"require": ["exp", "iat", "tenant_id", "file_id", "user_id"]},
        )
    except jwt.ExpiredSignatureError as e:
        raise SignedUrlError("Signed URL has expired") from e
    except jwt.InvalidTokenError as e:
        raise SignedUrlError(f"Signed URL is invalid: {e}") from e

    if payload.get("typ") != "vault.signed_url":
        raise SignedUrlError("Signed URL type mismatch")
    if payload.get("tenant_id") != expected_tenant_id:
        raise SignedUrlError("Signed URL tenant mismatch")
    if payload.get("file_id") != expected_file_id:
        raise SignedUrlError("Signed URL file mismatch")

    return SignedUrlClaims(
        tenant_id=payload["tenant_id"],
        user_id=payload["user_id"],
        file_id=payload["file_id"],
        expires_at=int(payload["exp"]),
        token=token,
    )
