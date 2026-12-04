"""Startup checks for security-sensitive secrets in deployed environments.

Called from :func:`cyrenza.app.lifespan` after settings are loaded but
before traffic is accepted. Refuses to start if any of:

  * deployed authentication is not Auth0 or lacks issuer/audience settings
  * ``connector_encryption_key`` is empty (Fernet credential encryption
    at rest depends on it)
  * ``outbound_http_proxy`` is empty (agent-controlled HTTP requires a
    network-enforced SSRF boundary)
  * ClamAV is not configured as the deployed Vault malware gate

Returns silently ONLY in the explicit local environments
(``development`` / ``test``) so dev workflows keep working with default
values. Everything else — including ``staging``, ``pilot``, typos, and
an unset ENVIRONMENT — enforces (deny-by-default; audit CRITICAL #2 was
a staging deploy booting on the publicly-known default JWT secret).
"""

from __future__ import annotations

from pathlib import Path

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
    if settings.environment not in {"staging","production"}:
        failures.append("ENVIRONMENT must be development, test, staging or production; unknown aliases are prohibited")

    try:
        from cyrenza.security.ai_egress import validate_ai_egress_configuration

        validate_ai_egress_configuration(settings)
    except ValueError as exc:
        failures.append(str(exc))

    if settings.environment == "production":
        evidence_manifest = getattr(settings, "customer_data_release_manifest", "")
        release_commit = getattr(settings, "release_commit_sha", "")
        if not evidence_manifest:
            failures.append("CUSTOMER_DATA_RELEASE_MANIFEST is required")
        if not release_commit:
            failures.append("RELEASE_COMMIT_SHA is required")
        if evidence_manifest and release_commit:
            from cyrenza.security.customer_data_release import (
                verify_customer_data_release,
            )

            try:
                verify_customer_data_release(
                    Path(evidence_manifest),
                    expected_commit=release_commit,
                    expected_environment=settings.environment,
                )
            except ValueError as exc:
                failures.append(f"customer-data release evidence rejected: {exc}")

    auth_provider = getattr(settings, "auth_provider", "local")
    if auth_provider != "auth0":
        failures.append("AUTH_PROVIDER must be auth0 in deployed environments")
    if auth_provider == "auth0":
        if not getattr(settings, "auth0_domain", ""):
            failures.append("AUTH0_DOMAIN is required")
        if not getattr(settings, "auth0_audience", ""):
            failures.append("AUTH0_AUDIENCE is required")
        if not getattr(settings, "auth0_application_client_id", ""):
            failures.append("AUTH0_APPLICATION_CLIENT_ID is required")
        if not getattr(settings, "auth0_platform_org_id", ""):
            failures.append("AUTH0_PLATFORM_ORG_ID is required")
        if not getattr(settings, "auth0_platform_application_client_id", ""):
            failures.append("AUTH0_PLATFORM_APPLICATION_CLIENT_ID is required")
        if not getattr(settings, "auth0_management_client_id", ""):
            failures.append("AUTH0_MANAGEMENT_CLIENT_ID is required")
        if not getattr(settings, "auth0_management_client_secret", ""):
            failures.append("AUTH0_MANAGEMENT_CLIENT_SECRET is required")
        if not getattr(settings, "auth0_organization_connection_ids", ""):
            failures.append("AUTH0_ORGANIZATION_CONNECTION_IDS is required")
    elif settings.jwt_secret in _KNOWN_INSECURE_JWT_SECRETS:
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

    if not settings.outbound_http_proxy:
        failures.append(
            "OUTBOUND_HTTP_PROXY is empty — deployed environments require "
            "controlled egress for agent-supplied URLs"
        )

    if getattr(settings, "metrics_enabled", False):
        if getattr(settings, "metrics_allow_unauthenticated", False):
            failures.append(
                "METRICS_ALLOW_UNAUTHENTICATED must be false in deployed environments"
            )
        if not getattr(settings, "metrics_bearer_token", ""):
            failures.append("METRICS_BEARER_TOKEN is required when metrics are enabled")
        if not getattr(settings, "metrics_tenant_hash_secret", ""):
            failures.append(
                "METRICS_TENANT_HASH_SECRET is required for pseudonymous tenant labels"
            )

    if not getattr(settings, "require_weaviate_at_startup", False):
        failures.append(
            "REQUIRE_WEAVIATE_AT_STARTUP must be true in deployed environments"
        )

    if getattr(settings, "vault_malware_scan_mode", "structural") != "clamav":
        failures.append(
            "VAULT_MALWARE_SCAN_MODE must be clamav in deployed environments"
        )
    elif not getattr(settings, "vault_clamav_host", ""):
        failures.append("VAULT_CLAMAV_HOST is required")

    if getattr(settings, "vault_parser_isolation_mode", "resource") != "bubblewrap":
        failures.append(
            "VAULT_PARSER_ISOLATION_MODE must be bubblewrap in deployed environments"
        )
    if not getattr(settings, "vault_parser_require_seccomp", False):
        failures.append(
            "VAULT_PARSER_REQUIRE_SECCOMP must be true in deployed environments"
        )

    storage_backend = getattr(settings, "storage_backend", "")
    storage_boundaries = {
        "gcs": (
            getattr(settings, "gcs_quarantine_bucket", ""),
            getattr(settings, "gcs_trusted_bucket", ""),
        ),
        "s3": (
            getattr(settings, "s3_quarantine_bucket", ""),
            getattr(settings, "s3_trusted_bucket", ""),
        ),
        "local": (
            getattr(settings, "local_quarantine_storage_path", ""),
            getattr(settings, "local_trusted_storage_path", ""),
        ),
    }
    quarantine_store, trusted_store = storage_boundaries.get(
        storage_backend, ("", ""),
    )
    if not quarantine_store or not trusted_store:
        failures.append(
            "Vault quarantine and trusted storage must both be configured"
        )
    elif quarantine_store == trusted_store:
        failures.append("Vault quarantine and trusted storage must be distinct")

    database_urls = {
        "DATABASE_URL": getattr(settings, "database_url", ""),
        "IDENTITY_DATABASE_URL": getattr(settings, "identity_database_url", ""),
        "WORKER_DATABASE_URL": getattr(settings, "worker_database_url", ""),
        "PLATFORM_DATABASE_URL": getattr(settings, "platform_database_url", ""),
        "MIGRATION_DATABASE_URL": getattr(settings, "migration_database_url", ""),
    }
    missing_database_urls = [name for name, value in database_urls.items() if not value]
    if missing_database_urls:
        failures.append(
            "dedicated database credentials are required: "
            + ", ".join(missing_database_urls)
        )
    elif len(set(database_urls.values())) != len(database_urls):
        failures.append(
            "runtime, identity, worker, platform and migration database URLs "
            "must use distinct credentials"
        )

    if failures:
        raise RuntimeError(
            "Production startup refused — insecure secret configuration:\n  - "
            + "\n  - ".join(failures)
        )


def assert_development_auth0_database_roles(settings: Settings) -> None:
    """Reject inherited legacy database settings in local Auth0 development."""
    if settings.environment != "development" or settings.auth_provider != "auth0":
        return

    database_urls = {
        "DATABASE_URL": settings.database_url,
        "IDENTITY_DATABASE_URL": settings.identity_database_url,
        "WORKER_DATABASE_URL": settings.worker_database_url,
        "PLATFORM_DATABASE_URL": settings.platform_database_url,
        "MIGRATION_DATABASE_URL": settings.migration_database_url,
    }
    missing = [name for name, value in database_urls.items() if not value]
    if missing:
        raise RuntimeError(
            "Development Auth0 startup refused: dedicated database URLs are "
            "missing: " + ", ".join(missing)
        )
    if len(set(database_urls.values())) != len(database_urls):
        raise RuntimeError(
            "Development Auth0 startup refused: inherited legacy database "
            "settings collapsed Cyrenza's runtime, identity, worker, platform, "
            "and migration roles. Start the backend with `make slice1-app`."
        )
