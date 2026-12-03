"""Startup guard for security-sensitive secrets.

assert_production_secrets_configured() refuses to start the service in
ANY deployed environment if the JWT secret is a known placeholder, too
short, or the connector encryption key is empty.

Only the explicit local environments (``development`` / ``test``) are
exempt, so existing workflows keep running against the default secrets.
2026-06-12: the exemption used to be "anything except the exact string
'production'", which meant a deploy labelled staging / prod / pilot — or
with ENVIRONMENT unset — booted on the publicly-known default JWT secret.
Unrecognised environment strings now enforce (deny-by-default).
"""

from __future__ import annotations

import json
from dataclasses import dataclass

import pytest

from cyrenza.security.secret_guard import (
    _KNOWN_INSECURE_JWT_SECRETS,
    _MIN_JWT_SECRET_LENGTH,
    assert_production_secrets_configured,
)


@dataclass
class _FakeSettings:
    environment: str = "staging"
    customer_data_release_manifest: str = ""
    release_commit_sha: str = ""
    jwt_secret: str = "x" * 64
    connector_encryption_key: str = "valid-fernet-key-base64"
    outbound_http_proxy: str = "http://egress-proxy.internal:3128"
    auth_provider: str = "auth0"
    auth0_domain: str = "cyrenza.eu.auth0.com"
    auth0_audience: str = "https://api.cyrenza.com"
    auth0_application_client_id: str = "workspace-client"
    auth0_platform_org_id: str = "org_workforce"
    auth0_platform_application_client_id: str = "workforce-client"
    auth0_management_client_id: str = "management-client"
    auth0_management_client_secret: str = "management-secret"
    auth0_organization_connection_ids: str = "con_google"
    vault_malware_scan_mode: str = "clamav"
    database_url: str = "postgresql+asyncpg://app@db/cyrenza"
    identity_database_url: str = "postgresql+asyncpg://identity@db/cyrenza"
    worker_database_url: str = "postgresql+asyncpg://worker@db/cyrenza"
    platform_database_url: str = "postgresql+asyncpg://platform@db/cyrenza"
    migration_database_url: str = "postgresql+asyncpg://migrator@db/cyrenza"
    vault_clamav_host: str = "clamav.internal"
    vault_parser_isolation_mode: str = "bubblewrap"
    vault_parser_require_seccomp: bool = True
    storage_backend: str = "gcs"
    gcs_quarantine_bucket: str = "cyrenza-quarantine"
    gcs_trusted_bucket: str = "cyrenza-trusted"
    metrics_enabled: bool = True
    metrics_bearer_token: str = "metrics-bearer-token"
    metrics_allow_unauthenticated: bool = False
    metrics_tenant_hash_secret: str = "metrics-hmac-secret"
    require_weaviate_at_startup: bool = True
    ai_egress_policy_json: str = json.dumps({
        "tenants": {
            "test-firm": {
                "providers": {
                    "bedrock": {
                        "regions": ["eu-west-1"],
                        "endpoints": ["https://bedrock-runtime.eu-west-1.amazonaws.com"],
                        "zero_training": True,
                        "max_retention_days": 0,
                        "contract_reference": "enterprise-contract-1",
                        "data_classes": [
                            "authorized_professional_context",
                            "vault_evidence",
                            "public_research_query",
                            "operational_probe",
                        ],
                    },
                },
            },
        },
    })


class TestNoOpInLocalEnvironments:
    @pytest.mark.parametrize("env", ["development", "test"])
    def test_returns_silently(self, env):
        s = _FakeSettings(environment=env, jwt_secret="", connector_encryption_key="")
        assert_production_secrets_configured(s)


class TestDeployedEnvironmentsEnforce:
    """Anything that is not explicitly local is treated as deployed —
    a staging / pilot / typo'd / unset environment must never boot on
    the public default JWT secret (audit CRITICAL #2)."""

    @pytest.mark.parametrize("env", ["production", "staging", "prod", "pilot", ""])
    def test_weak_secrets_refuse_boot(self, env):
        s = _FakeSettings(environment=env, jwt_secret="", connector_encryption_key="")
        with pytest.raises(RuntimeError):
            assert_production_secrets_configured(s)

    @pytest.mark.parametrize("env", ["staging"])
    def test_strong_secrets_pass(self, env):
        s = _FakeSettings(environment=env)
        assert_production_secrets_configured(s)

    @pytest.mark.parametrize("env",["prod","production-us","pilot",""])
    def test_alias_cannot_evade_customer_release_gate(self,env):
        with pytest.raises(RuntimeError,match="unknown aliases"):
            assert_production_secrets_configured(_FakeSettings(environment=env))

    def test_missing_ai_egress_policy_refuses_deployed_boot(self):
        with pytest.raises(RuntimeError, match="AI_EGRESS_POLICY_JSON"):
            assert_production_secrets_configured(
                _FakeSettings(ai_egress_policy_json="")
            )

    def test_real_customer_production_requires_release_evidence(self):
        with pytest.raises(RuntimeError) as exc:
            assert_production_secrets_configured(_FakeSettings(environment="production"))
        assert "CUSTOMER_DATA_RELEASE_MANIFEST" in str(exc.value)
        assert "RELEASE_COMMIT_SHA" in str(exc.value)

    def test_real_customer_production_verifies_release_evidence(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ):
        verified: dict[str, object] = {}

        def _verify(path, *, expected_commit, expected_environment):
            verified.update({
                "path": path,
                "commit": expected_commit,
                "environment": expected_environment,
            })

        monkeypatch.setattr(
            "cyrenza.security.customer_data_release.verify_customer_data_release",
            _verify,
        )
        assert_production_secrets_configured(_FakeSettings(
            environment="production",
            customer_data_release_manifest="/run/cyrenza/release-evidence.json",
            release_commit_sha="a123456",
        ))
        assert str(verified["path"]) == "/run/cyrenza/release-evidence.json"
        assert verified["commit"] == "a123456"
        assert verified["environment"] == "production"

    def test_local_auth_refuses_deployed_boot(self):
        s = _FakeSettings(auth_provider="local")
        with pytest.raises(RuntimeError) as exc:
            assert_production_secrets_configured(s)
        assert "AUTH_PROVIDER" in str(exc.value)

    @pytest.mark.parametrize(
        ("field", "name"),
        [
            ("auth0_application_client_id", "AUTH0_APPLICATION_CLIENT_ID"),
            ("auth0_platform_org_id", "AUTH0_PLATFORM_ORG_ID"),
            (
                "auth0_platform_application_client_id",
                "AUTH0_PLATFORM_APPLICATION_CLIENT_ID",
            ),
            ("auth0_management_client_id", "AUTH0_MANAGEMENT_CLIENT_ID"),
            (
                "auth0_management_client_secret",
                "AUTH0_MANAGEMENT_CLIENT_SECRET",
            ),
            (
                "auth0_organization_connection_ids",
                "AUTH0_ORGANIZATION_CONNECTION_IDS",
            ),
        ],
    )
    def test_auth0_boundary_configuration_is_required(self, field, name):
        settings = _FakeSettings()
        setattr(settings, field, "")
        with pytest.raises(RuntimeError) as exc:
            assert_production_secrets_configured(settings)
        assert name in str(exc.value)


class TestProductionRejectsInsecureJWT:
    @pytest.mark.parametrize("bad", sorted(_KNOWN_INSECURE_JWT_SECRETS))
    def test_rejects_known_placeholder(self, bad):
        s = _FakeSettings(auth_provider="local", jwt_secret=bad)
        with pytest.raises(RuntimeError) as exc:
            assert_production_secrets_configured(s)
        assert "JWT_SECRET" in str(exc.value)

    def test_rejects_short_secret(self):
        # 31 chars — one short of the threshold but not in the known-bad list
        s = _FakeSettings(
            auth_provider="local",
            jwt_secret="a" * (_MIN_JWT_SECRET_LENGTH - 1),
        )
        with pytest.raises(RuntimeError) as exc:
            assert_production_secrets_configured(s)
        assert "shorter than" in str(exc.value)

    def test_auth0_does_not_use_local_signing_secret(self):
        s = _FakeSettings(jwt_secret="")
        assert_production_secrets_configured(s)


class TestProductionRequiresFernetKey:
    def test_rejects_empty_connector_key(self):
        s = _FakeSettings(connector_encryption_key="")
        with pytest.raises(RuntimeError) as exc:
            assert_production_secrets_configured(s)
        assert "CONNECTOR_ENCRYPTION_KEY" in str(exc.value)

    def test_accepts_any_non_empty_connector_key(self):
        # The guard checks presence, not Fernet validity — Fernet itself
        # raises on a malformed key when encryption is first attempted.
        s = _FakeSettings(connector_encryption_key="not-a-real-fernet-key")
        assert_production_secrets_configured(s)


class TestProductionRequiresControlledEgress:
    def test_rejects_empty_outbound_proxy(self):
        s = _FakeSettings(outbound_http_proxy="")
        with pytest.raises(RuntimeError) as exc:
            assert_production_secrets_configured(s)
        assert "OUTBOUND_HTTP_PROXY" in str(exc.value)


class TestProductionProtectsOperationalSurfaces:
    @pytest.mark.parametrize(
        ("field", "expected"),
        [
            ("metrics_bearer_token", "METRICS_BEARER_TOKEN"),
            ("metrics_tenant_hash_secret", "METRICS_TENANT_HASH_SECRET"),
        ],
    )
    def test_rejects_missing_metrics_secrets(self, field, expected):
        settings = _FakeSettings()
        setattr(settings, field, "")
        with pytest.raises(RuntimeError) as exc:
            assert_production_secrets_configured(settings)
        assert expected in str(exc.value)

    def test_rejects_unauthenticated_metrics(self):
        settings = _FakeSettings(metrics_allow_unauthenticated=True)
        with pytest.raises(RuntimeError) as exc:
            assert_production_secrets_configured(settings)
        assert "METRICS_ALLOW_UNAUTHENTICATED" in str(exc.value)

    def test_requires_weaviate_fail_fast(self):
        settings = _FakeSettings(require_weaviate_at_startup=False)
        with pytest.raises(RuntimeError) as exc:
            assert_production_secrets_configured(settings)
        assert "REQUIRE_WEAVIATE_AT_STARTUP" in str(exc.value)


class TestProductionRequiresVaultStorageSeparation:
    def test_rejects_shared_quarantine_and_trusted_bucket(self):
        s = _FakeSettings(
            gcs_quarantine_bucket="shared",
            gcs_trusted_bucket="shared",
        )
        with pytest.raises(RuntimeError) as exc:
            assert_production_secrets_configured(s)
        assert "must be distinct" in str(exc.value)

    def test_rejects_missing_quarantine_bucket(self):
        s = _FakeSettings(gcs_quarantine_bucket="")
        with pytest.raises(RuntimeError) as exc:
            assert_production_secrets_configured(s)
        assert "must both be configured" in str(exc.value)


class TestProductionRequiresParserIsolation:
    def test_rejects_resource_limits_only(self):
        s = _FakeSettings(vault_parser_isolation_mode="resource")
        with pytest.raises(RuntimeError) as exc:
            assert_production_secrets_configured(s)
        assert "VAULT_PARSER_ISOLATION_MODE" in str(exc.value)

    def test_rejects_missing_seccomp(self):
        s = _FakeSettings(vault_parser_require_seccomp=False)
        with pytest.raises(RuntimeError) as exc:
            assert_production_secrets_configured(s)
        assert "VAULT_PARSER_REQUIRE_SECCOMP" in str(exc.value)


class TestAggregatedFailureMessage:
    def test_lists_all_failures(self):
        """Both JWT and connector failures should appear in one error message."""
        s = _FakeSettings(
            auth_provider="local",
            jwt_secret="",
            connector_encryption_key="",
        )
        with pytest.raises(RuntimeError) as exc:
            assert_production_secrets_configured(s)
        msg = str(exc.value)
        assert "JWT_SECRET" in msg
        assert "CONNECTOR_ENCRYPTION_KEY" in msg


class TestRealSettingsObjectIntegration:
    """Smoke test: the guard accepts a real Settings object."""

    def test_dev_settings_pass_silently(self):
        from cyrenza.config import get_settings
        s = get_settings()
        # Test environment is not "production", so the guard is a no-op.
        assert_production_secrets_configured(s)
