"""Startup checks for security-sensitive secrets in deployed environments.

Called from :func:`cyrenza.app.lifespan` after settings are loaded but
before traffic is accepted. Refuses to start if any of:

  * ``jwt_secret`` is a known development placeholder
  * ``jwt_secret`` is shorter than 32 bytes (HS256 effective key entropy)
  * ``connector_encryption_key`` is empty (Fernet credential encryption
    at rest depends on it)

Returns silently ONLY in the explicit local environments
(``development`` / ``test``) so dev workflows keep working with default
values. Everything else — including ``staging``, ``pilot``, typos, and
an unset ENVIRONMENT — enforces (deny-by-default; audit CRITICAL #2 was
a staging deploy booting on the publicly-known default JWT secret).
"""

from __future__ import annotations

from cyrenza.config import Settings

_KNOWN_INSECURE_JWT_SECRETS = frozenset({
    "",
    "change-me-in-production",
    "cyrenza-dev-secret-key-change-in-production-2026",
    "secret",
    "changeme",
    "default",
})

_MIN_JWT_SECRET_LENGTH = 32


def assert_production_secrets_configured(settings: Settings) -> None:
    """Raise RuntimeError if any deployed-environment secret is missing
    or weak. Only ``development`` / ``test`` are exempt — an
    unrecognised environment string is treated as deployed, not local.
    """
    if settings.environment in ("development", "test"):
        return

    failures: list[str] = []

    if settings.jwt_secret in _KNOWN_INSECURE_JWT_SECRETS:
        failures.append(
            "JWT_SECRET is a known dev/placeholder value — set a strong "
            "random secret in env (>= 32 chars)"
        )
    elif len(settings.jwt_secret) < _MIN_JWT_SECRET_LENGTH:
        failures.append(
            f"JWT_SECRET is shorter than {_MIN_JWT_SECRET_LENGTH} bytes "
            f"(got {len(settings.jwt_secret)})"
        )

    if not settings.connector_encryption_key:
        failures.append(
            "CONNECTOR_ENCRYPTION_KEY is empty — connector credential "
            "encryption at rest requires a Fernet base64 key in env"
        )

    if failures:
        raise RuntimeError(
            "Production startup refused — insecure secret configuration:\n  - "
            + "\n  - ".join(failures)
        )
