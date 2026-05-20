"""GCP Cloud KMS backend for connector envelope encryption (Plan-3 override Item C).

Closes the env-var-leak threat the audit's per-tenant-DEKs/HSM
deferral spec called out: an attacker who reads
``CONNECTOR_ENCRYPTION_KEY`` out of process memory or env can decrypt
every tenant's credentials. Moving the active KEK into GCP Cloud KMS
means the key bytes never enter app memory — every encrypt/decrypt is
a remote call, and the env exposes only a key resource path.

Architecture
------------
This module is the KMS half of the polymorphic ``KEKEntry`` dispatch
in :mod:`cyrenza.connectors.crypto_envelope`. The two public functions
take a KMS resource path + bytes and return bytes:

* :func:`kms_encrypt(resource, plaintext) -> bytes`
* :func:`kms_decrypt(resource, ciphertext) -> bytes`

Both raise :class:`cyrenza.exceptions.ConnectorError` on any failure
so the call site in ``crypto_envelope`` doesn't have to know the
backend distinction.

Client lifecycle
----------------
``google.cloud.kms.KeyManagementServiceClient`` is thread-safe and
designed for reuse. We hold a single module-level instance, lazily
initialised on first use. Tests patch ``_get_client`` to inject a
mock without exercising the real GCP SDK or needing credentials.

Latency & cost
--------------
GCP Cloud KMS encrypt/decrypt is ~5-20ms per call. At Cyrenza's
QPS (one call per credential read on connector sync, one per write
on OAuth callback), this is in the noise. Cost is ~$1/key/month +
$0.03 per 10K calls — negligible at our volume.

Local dev
---------
Tests and dev environments don't touch this module — the registry
returns local Fernet entries when ``connector_kek_kms_resource`` is
empty (default). The first import of this module happens only when
the dispatch in ``crypto_envelope.wrap_dek_with`` encounters a
``KEKEntry(kind="kms")``, which only happens in production. Tests
that exercise the KMS path do so through mocked clients.
"""

from __future__ import annotations

import threading
from typing import Any

import structlog

from cyrenza.exceptions import ConnectorError

logger = structlog.get_logger(__name__)


_CLIENT_LOCK = threading.Lock()
_CLIENT: Any = None


def _get_client() -> Any:
    """Return the cached :class:`KeyManagementServiceClient` instance.
    Lazy import + lazy construct — pulling in ``google.cloud.kms`` at
    module load would force every test process to have the dep
    installed even when KMS isn't configured."""
    global _CLIENT
    if _CLIENT is not None:
        return _CLIENT
    with _CLIENT_LOCK:
        if _CLIENT is not None:
            return _CLIENT
        try:
            from google.cloud import kms
        except ImportError as e:
            raise ConnectorError(
                "google-cloud-kms is not installed. Install it (or set "
                "connector_kek_kms_resource to empty for local dev)."
            ) from e
        _CLIENT = kms.KeyManagementServiceClient()
        logger.info("kms_client_initialised")
        return _CLIENT


def _reset_client_for_tests() -> None:
    """Test-only helper — drop the cached client so the next call
    re-runs ``_get_client``. Tests typically monkeypatch ``_get_client``
    directly, but this exists for the rare case where a test wants to
    force a re-construction path."""
    global _CLIENT
    with _CLIENT_LOCK:
        _CLIENT = None


def kms_encrypt(resource: str, plaintext: bytes) -> bytes:
    """Encrypt ``plaintext`` under the KMS key at ``resource``.
    Returns the ciphertext bytes that ``kms_decrypt`` will inverse.

    Raises :class:`ConnectorError` on any GCP-side failure (network,
    permission, key-not-found). Callers in ``crypto_envelope`` already
    treat ConnectorError uniformly — they don't need to know it came
    from KMS."""
    if not resource:
        raise ConnectorError("kms_encrypt called with empty resource path")
    if not isinstance(plaintext, (bytes, bytearray)):
        raise ConnectorError(f"kms_encrypt requires bytes plaintext; got {type(plaintext).__name__}")
    client = _get_client()
    try:
        response = client.encrypt(
            request={"name": resource, "plaintext": bytes(plaintext)},
        )
    # rationale: KMS API call best-effort; surface as ConnectorError so call sites stay backend-agnostic
    except Exception as e:
        logger.warning(
            "kms_encrypt_failed",
            resource=resource[:120],
            error=str(e)[:200],
            error_type=type(e).__name__,
        )
        raise ConnectorError(f"GCP KMS encrypt failed: {type(e).__name__}") from e
    return response.ciphertext


def kms_decrypt(resource: str, ciphertext: bytes) -> bytes:
    """Decrypt ``ciphertext`` previously produced by :func:`kms_encrypt`
    under the same ``resource``. Returns the plaintext bytes.

    Raises :class:`ConnectorError` on any failure — the call site can
    distinguish a corrupt ciphertext from a permission failure via the
    structured log line, but the exception type is uniform so the
    polymorphic dispatch in ``crypto_envelope`` doesn't need a special
    branch."""
    if not resource:
        raise ConnectorError("kms_decrypt called with empty resource path")
    if not isinstance(ciphertext, (bytes, bytearray)):
        raise ConnectorError(f"kms_decrypt requires bytes ciphertext; got {type(ciphertext).__name__}")
    client = _get_client()
    try:
        response = client.decrypt(
            request={"name": resource, "ciphertext": bytes(ciphertext)},
        )
    # rationale: KMS API call best-effort; surface as ConnectorError so call sites stay backend-agnostic
    except Exception as e:
        logger.warning(
            "kms_decrypt_failed",
            resource=resource[:120],
            error=str(e)[:200],
            error_type=type(e).__name__,
        )
        raise ConnectorError(f"GCP KMS decrypt failed: {type(e).__name__}") from e
    return response.plaintext


__all__ = [
    "kms_decrypt",
    "kms_encrypt",
]
