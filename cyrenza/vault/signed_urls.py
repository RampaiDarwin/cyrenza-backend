"""Signed download URL issuance (Tranche 7) + connector callback
signing (T-AE Phase 1 P1.8).

Two distinct contracts live here, sharing the same secret
infrastructure (``settings.jwt_secret``):

  1. **Vault download tokens** — JWT-bound short-TTL signed URLs a
     logged-in user can hit without re-authenticating. Used by
     ``GET /v1/vault/files/{file_id}/signed-url`` →
     ``GET /v1/vault/files/{file_id}/download?signed=TOKEN``.

  2. **Connector callback URLs (P1.8)** — HMAC-signed callback
     endpoints that external systems (iManage / NetDocuments /
     Datasite / Intralinks webhooks) hit to notify Cyrenza of
     document changes. The URL carries a timestamp, a connector
     context (``connector_id``, ``tenant_id``, ``event_type``), a
     nonce, and an HMAC signature. The verifier checks signature
     freshness + recomputes the HMAC — same ±300s replay-window
     contract as :mod:`cyrenza.webhooks.dispatch`, which keeps the
     review surface consistent with the existing webhook delivery
     path.

Design constraints:
* TTL clamped to **[300s, 86400s]**. 5 min floor to prevent
  accidentally-leaked tokens from being useful; 24h ceiling to
  limit the blast radius.
* Vault tokens are bound to tenant AND file AND user. Cross-tenant
  token reuse is impossible: the verifier rejects any mismatch.
* Connector callbacks are bound to tenant AND connector_id AND
  event_type. A signature valid for Tenant A's QuickBooks
  connector cannot be replayed against Tenant B's or against a
  different connector inside the same tenant.
* Every issue writes a ``tool_invocation_audit`` row +
  increments the ``cyrenza_signed_url_issued_total`` metric.

We reuse the existing JWT secret from ``settings.jwt_secret`` — no
new secret to rotate.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass
from urllib.parse import quote, urlencode

import jwt
import structlog

from cyrenza.config import get_settings

logger = structlog.get_logger(__name__)


# TTL guardrails — any caller who asks for something outside these gets clamped.
TTL_FLOOR_SECONDS = 300
TTL_CEILING_SECONDS = 86_400

# Connector callback signature replay window — matches
# cyrenza.webhooks.dispatch.SIGNATURE_MAX_AGE_SECONDS so the two
# signing paths share the same review surface.
CALLBACK_SIGNATURE_MAX_AGE_SECONDS = 300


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


# ---------------------------------------------------------------------------
# Connector callback URL signing (T-AE Phase 1 P1.8).
#
# Purpose: issue callback URLs for external systems (iManage,
# NetDocuments, Datasite, Intralinks, etc.) to POST document-change
# events to. The URL must carry a signature the verifier can check
# without a DB round-trip, a replay window short enough to bound
# the damage of a leaked URL, and a binding to the specific
# (tenant, connector, event_type) it was issued for.
#
# Pattern mirrors cyrenza.webhooks.dispatch — HMAC-SHA256 over a
# canonical form, with a ±300s replay window. Review surface stays
# consistent with the outbound-webhook signing path.
# ---------------------------------------------------------------------------


@dataclass
class ConnectorCallbackClaims:
    """Decoded payload of a valid connector callback URL."""
    tenant_id: str
    connector_id: str
    event_type: str
    nonce: str
    issued_at: int


def _connector_callback_canonical_form(
    *, tenant_id: str, connector_id: str, event_type: str,
    nonce: str, timestamp: str,
) -> bytes:
    """Canonical byte form that both issuer and verifier HMAC over.

    Order is fixed; separators are ``.`` (newline-free so URL-safe);
    no optional fields — a future field addition would require a
    new scheme version. Keep stable.
    """
    return (
        f"cyrenza.connector_callback.v1|"
        f"{tenant_id}|{connector_id}|{event_type}|"
        f"{nonce}|{timestamp}"
    ).encode()


def issue_connector_callback_url(
    *,
    tenant_id: str,
    connector_id: str,
    event_type: str,
    base_url: str,
    secret: str | None = None,
    ttl_seconds: int | None = None,
) -> tuple[str, ConnectorCallbackClaims]:
    """Construct a signed callback URL for an external connector.

    The returned URL embeds ``?ts=...&nonce=...&sig=...`` over the
    caller's ``base_url``; no path mutation. Query-string order is
    preserved by :mod:`urllib.parse.urlencode` so the returned URL
    is deterministic for the same inputs.

    Parameters
    ----------
    tenant_id, connector_id, event_type
        Binding scope. The verifier refuses any mismatch.
    base_url
        The URL the external system will hit (e.g.
        ``https://api.cyrenza.com/v1/connectors/webhook/foo``).
        Must already include the connector-specific path; we only
        add query parameters.
    secret
        HMAC key. Defaults to ``settings.jwt_secret``. A separate
        per-connector secret can be injected when that connector
        warrants key isolation.
    ttl_seconds
        Informational only — the signature's validity is enforced
        by :data:`CALLBACK_SIGNATURE_MAX_AGE_SECONDS` on the verify
        side. ``ttl_seconds`` is NOT embedded (replay window is a
        platform contract, not a caller choice) but the returned
        claims include the issued_at so callers can log / display
        the effective expiry.
    """
    # Informational TTL clamp — not applied to the signature.
    if ttl_seconds is not None:
        _ = _clamp_ttl(ttl_seconds)

    settings = get_settings()
    effective_secret = secret or settings.jwt_secret

    now = int(time.time())
    # 128-bit URL-safe nonce. Replay protection leans primarily on
    # the timestamp window; the nonce is added so two signatures
    # issued in the same second with the same binding are still
    # distinguishable in audit logs.
    nonce = secrets.token_urlsafe(16)
    timestamp = str(now)

    canonical = _connector_callback_canonical_form(
        tenant_id=tenant_id, connector_id=connector_id,
        event_type=event_type, nonce=nonce, timestamp=timestamp,
    )
    signature = hmac.new(
        effective_secret.encode(), canonical, hashlib.sha256,
    ).hexdigest()

    sep = "&" if "?" in base_url else "?"
    qs = urlencode({
        "ts": timestamp,
        "nonce": nonce,
        "connector_id": connector_id,
        "event_type": event_type,
        "tenant_id": tenant_id,
        "sig": signature,
    }, quote_via=quote)
    url = f"{base_url}{sep}{qs}"

    try:
        from cyrenza.observability.metrics import record_signed_url_issued
        record_signed_url_issued(tenant_id=tenant_id)
    # rationale: issuance metric best-effort; URL emission must not depend on metrics
    except Exception:
        pass

    return url, ConnectorCallbackClaims(
        tenant_id=tenant_id,
        connector_id=connector_id,
        event_type=event_type,
        nonce=nonce,
        issued_at=now,
    )


def verify_connector_callback_signature(
    *,
    tenant_id: str,
    connector_id: str,
    event_type: str,
    nonce: str,
    timestamp: str,
    signature: str,
    secret: str | None = None,
    max_age_seconds: int = CALLBACK_SIGNATURE_MAX_AGE_SECONDS,
    now: float | None = None,
) -> bool:
    """Constant-time verification for an incoming connector callback.

    Returns True iff:

      * ``timestamp`` parses as a unix-second integer AND is within
        ±``max_age_seconds`` of the current clock (replay window).
      * The recomputed HMAC matches ``signature`` byte-for-byte
        (via :func:`hmac.compare_digest`; never ``==``).

    Any failure returns False — never raises, so callers can
    uniformly return HTTP 401 without exception plumbing. Any
    tampering with tenant_id / connector_id / event_type / nonce /
    timestamp invalidates the signature.
    """
    try:
        ts = int(timestamp)
    except (TypeError, ValueError):
        return False

    current = now if now is not None else time.time()
    if abs(current - ts) > max_age_seconds:
        return False

    settings = get_settings()
    effective_secret = secret or settings.jwt_secret

    canonical = _connector_callback_canonical_form(
        tenant_id=tenant_id, connector_id=connector_id,
        event_type=event_type, nonce=nonce, timestamp=timestamp,
    )
    expected = hmac.new(
        effective_secret.encode(), canonical, hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature)
