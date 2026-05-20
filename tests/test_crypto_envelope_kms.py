"""Plan-3 override Item C — HSM-backed KEK via GCP Cloud KMS.

The ``KEKEntry`` discriminator lets the registry hold both local Fernet
keys and KMS-resource pointers; the wrap/unwrap dispatchers
(``wrap_dek_with`` / ``unwrap_dek_with``) route to the right backend.
End-to-end:

* Encrypt path: caller has a fresh DEK → ``wrap_dek_with`` →
  ``kms_encrypt`` makes a remote call to GCP → returns ciphertext bytes
  the row stores in ``dek_wrapped``.
* Decrypt path: row has wrapped bytes → ``kms_decrypt`` returns the DEK
  → ``Fernet(DEK).decrypt(credentials_encrypted)``.

These tests mock ``google.cloud.kms.KeyManagementServiceClient`` so we
exercise the dispatch + error handling without GCP credentials. Real
GCP verification happens at deploy time; the dispatch contract is
fully testable here.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from cyrenza.connectors.crypto_envelope import (
    KEKEntry,
    KEKRegistry,
    decrypt_credentials_envelope,
    encrypt_credentials_envelope,
    rewrap_dek,
    unwrap_dek_with,
    wrap_dek_with,
)
from cyrenza.connectors.crypto_envelope_kms import (
    _reset_client_for_tests,
    kms_decrypt,
    kms_encrypt,
)
from cyrenza.exceptions import ConnectorError


_KMS_RESOURCE = (
    "projects/test-project/locations/global/keyRings/cyrenza/cryptoKeys/active"
)


def _local_kek() -> str:
    """Generate a fresh Fernet key (base64 string) for local entries."""
    from cryptography.fernet import Fernet
    return Fernet.generate_key().decode()


def _mock_kms_client():
    """Build a MagicMock that simulates GCP KMS encrypt/decrypt round-trip
    via an in-memory dict — every encrypted plaintext maps back to itself
    on decrypt. Stable across calls so tests can verify roundtrips."""
    storage: dict[bytes, bytes] = {}
    counter = [0]

    def _encrypt(request=None, **_kw):
        if request is None:
            raise AssertionError("encrypt called without request")
        plaintext = request["plaintext"]
        counter[0] += 1
        ciphertext = f"kms-ct-{counter[0]}".encode()
        storage[ciphertext] = plaintext
        resp = MagicMock()
        resp.ciphertext = ciphertext
        return resp

    def _decrypt(request=None, **_kw):
        if request is None:
            raise AssertionError("decrypt called without request")
        ciphertext = request["ciphertext"]
        if ciphertext not in storage:
            raise RuntimeError("ciphertext not in mock storage")
        resp = MagicMock()
        resp.plaintext = storage[ciphertext]
        return resp

    client = MagicMock()
    client.encrypt = MagicMock(side_effect=_encrypt)
    client.decrypt = MagicMock(side_effect=_decrypt)
    return client


@pytest.fixture(autouse=True)
def _reset_kms_client():
    """Drop the cached KMS client before AND after each test so a
    test-installed mock doesn't leak into other tests."""
    _reset_client_for_tests()
    yield
    _reset_client_for_tests()


# ---------------------------------------------------------------------------
# KEKEntry + registry
# ---------------------------------------------------------------------------


class TestKEKEntryDiscriminator:
    def test_kek_entry_local_kind_carries_fernet_key(self):
        key = _local_kek()
        entry = KEKEntry(version=1, kind="local", material=key)
        assert entry.kind == "local"
        assert entry.material == key

    def test_kek_entry_kms_kind_carries_resource_path(self):
        entry = KEKEntry(version=2, kind="kms", material=_KMS_RESOURCE)
        assert entry.kind == "kms"
        assert "cryptoKeys" in entry.material

    def test_registry_legacy_keys_kwarg_wraps_as_local_entries(self):
        """Pre-Plan-3 callers (and the existing 23 tests) construct
        registries via ``keys=`` — preserved as a back-compat shim
        that wraps each value as a local KEKEntry."""
        v1 = _local_kek()
        v2 = _local_kek()
        reg = KEKRegistry(keys={1: v1, 2: v2}, active_version=1)
        assert reg.get(1).kind == "local"
        assert reg.get(2).kind == "local"
        assert reg.get(1).material == v1

    def test_registry_entries_kwarg_accepts_polymorphic_entries(self):
        """The new shape: pass entries directly so KMS + local can coexist."""
        v1 = _local_kek()
        reg = KEKRegistry(
            entries={
                1: KEKEntry(version=1, kind="local", material=v1),
                2: KEKEntry(version=2, kind="kms", material=_KMS_RESOURCE),
            },
            active_version=2,
        )
        assert reg.get(1).kind == "local"
        assert reg.get(2).kind == "kms"

    def test_registry_rejects_both_keys_and_entries(self):
        with pytest.raises(ConnectorError, match="not both"):
            KEKRegistry(
                entries={1: KEKEntry(version=1, kind="local", material=_local_kek())},
                keys={1: _local_kek()},
                active_version=1,
            )


# ---------------------------------------------------------------------------
# kms_encrypt / kms_decrypt — direct module surface
# ---------------------------------------------------------------------------


class TestKmsBackendDirect:
    def test_kms_encrypt_calls_client_encrypt_with_resource_and_plaintext(self):
        client = _mock_kms_client()
        with patch(
            "cyrenza.connectors.crypto_envelope_kms._get_client",
            return_value=client,
        ):
            ciphertext = kms_encrypt(_KMS_RESOURCE, b"my-secret-dek")
        assert ciphertext == b"kms-ct-1"
        client.encrypt.assert_called_once()
        call_request = client.encrypt.call_args.kwargs["request"]
        assert call_request["name"] == _KMS_RESOURCE
        assert call_request["plaintext"] == b"my-secret-dek"

    def test_kms_decrypt_calls_client_decrypt_and_returns_plaintext(self):
        client = _mock_kms_client()
        with patch(
            "cyrenza.connectors.crypto_envelope_kms._get_client",
            return_value=client,
        ):
            ct = kms_encrypt(_KMS_RESOURCE, b"plain-bytes")
            pt = kms_decrypt(_KMS_RESOURCE, ct)
        assert pt == b"plain-bytes"

    def test_kms_encrypt_empty_resource_raises(self):
        with pytest.raises(ConnectorError, match="empty resource"):
            kms_encrypt("", b"x")

    def test_kms_encrypt_non_bytes_plaintext_raises(self):
        with pytest.raises(ConnectorError, match="bytes plaintext"):
            kms_encrypt(_KMS_RESOURCE, "not-bytes")  # type: ignore[arg-type]

    def test_kms_encrypt_client_failure_wraps_in_connector_error(self):
        client = MagicMock()
        client.encrypt = MagicMock(side_effect=RuntimeError("permission denied"))
        with patch(
            "cyrenza.connectors.crypto_envelope_kms._get_client",
            return_value=client,
        ):
            with pytest.raises(ConnectorError, match="GCP KMS encrypt failed"):
                kms_encrypt(_KMS_RESOURCE, b"x")

    def test_kms_decrypt_client_failure_wraps_in_connector_error(self):
        client = MagicMock()
        client.decrypt = MagicMock(side_effect=RuntimeError("not found"))
        with patch(
            "cyrenza.connectors.crypto_envelope_kms._get_client",
            return_value=client,
        ):
            with pytest.raises(ConnectorError, match="GCP KMS decrypt failed"):
                kms_decrypt(_KMS_RESOURCE, b"x")


# ---------------------------------------------------------------------------
# wrap_dek_with / unwrap_dek_with — polymorphic dispatch
# ---------------------------------------------------------------------------


class TestPolymorphicDispatch:
    def test_wrap_with_local_entry_uses_fernet_not_kms(self):
        """Local entries must NOT touch the KMS module — verifies the
        dispatch isn't accidentally always going through KMS."""
        from cryptography.fernet import Fernet
        key = _local_kek()
        entry = KEKEntry(version=1, kind="local", material=key)

        client = _mock_kms_client()
        with patch(
            "cyrenza.connectors.crypto_envelope_kms._get_client",
            return_value=client,
        ):
            wrapped = wrap_dek_with(entry, b"my-dek-bytes-32-chars-padding!!!")

        assert client.encrypt.call_count == 0, (
            "Local KEK entry must use Fernet directly, never call KMS"
        )
        # The wrapped bytes are valid Fernet ciphertext under the same key.
        plaintext = Fernet(key.encode()).decrypt(wrapped)
        assert plaintext == b"my-dek-bytes-32-chars-padding!!!"

    def test_wrap_with_kms_entry_calls_kms_client(self):
        entry = KEKEntry(version=2, kind="kms", material=_KMS_RESOURCE)
        client = _mock_kms_client()
        with patch(
            "cyrenza.connectors.crypto_envelope_kms._get_client",
            return_value=client,
        ):
            wrapped = wrap_dek_with(entry, b"some-dek-bytes")
        assert client.encrypt.call_count == 1
        assert wrapped == b"kms-ct-1"

    def test_unwrap_kms_inverts_wrap_kms(self):
        """End-to-end roundtrip via KMS-backed entry."""
        entry = KEKEntry(version=2, kind="kms", material=_KMS_RESOURCE)
        client = _mock_kms_client()
        with patch(
            "cyrenza.connectors.crypto_envelope_kms._get_client",
            return_value=client,
        ):
            dek = b"dek-roundtrip-bytes"
            wrapped = wrap_dek_with(entry, dek)
            unwrapped = unwrap_dek_with(entry, wrapped)
        assert unwrapped == dek


# ---------------------------------------------------------------------------
# Full encrypt_credentials_envelope / decrypt round-trip via KMS
# ---------------------------------------------------------------------------


class TestEncryptDecryptRoundtripViaKms:
    def test_envelope_encrypt_decrypt_roundtrip_under_kms_active_version(self):
        """The whole point — credentials encrypted under a KMS-backed
        KEK round-trip cleanly back to the original dict."""
        entry = KEKEntry(version=2, kind="kms", material=_KMS_RESOURCE)
        registry = KEKRegistry(
            entries={2: entry}, active_version=2,
        )
        client = _mock_kms_client()
        creds = {"client_id": "abc-123", "client_secret": "shh", "scope": "read"}
        with patch(
            "cyrenza.connectors.crypto_envelope_kms._get_client",
            return_value=client,
        ):
            ct, dek_wrapped, version = encrypt_credentials_envelope(creds, registry)
            decrypted = decrypt_credentials_envelope(
                credentials_encrypted=ct,
                dek_wrapped=dek_wrapped,
                key_version=version,
                registry=registry,
            )
        assert version == 2
        assert decrypted == creds
        # Each operation makes exactly one KMS call (encrypt for wrap,
        # decrypt for unwrap). The credentials ciphertext stays
        # in-process — KMS only sees the DEK.
        assert client.encrypt.call_count == 1
        assert client.decrypt.call_count == 1


# ---------------------------------------------------------------------------
# Rotation — local → KMS via the existing rotate_kek_version surface
# ---------------------------------------------------------------------------


class TestRotateLocalToKms:
    def test_rewrap_dek_from_local_v1_to_kms_v2(self):
        """The existing rotation infrastructure works unchanged for the
        local→KMS migration: rewrap_dek unwraps under v1 (local Fernet),
        re-wraps under v2 (KMS). credentials_encrypted is untouched —
        only the DEK wrapper moves."""
        local_v1 = _local_kek()
        registry = KEKRegistry(
            entries={
                1: KEKEntry(version=1, kind="local", material=local_v1),
                2: KEKEntry(version=2, kind="kms", material=_KMS_RESOURCE),
            },
            active_version=1,  # writes still go to v1; rotation moves to v2
        )
        # Simulate a row wrapped under v1 (local).
        creds = {"k": "v"}
        client = _mock_kms_client()
        with patch(
            "cyrenza.connectors.crypto_envelope_kms._get_client",
            return_value=client,
        ):
            ct, v1_wrapped, _ = encrypt_credentials_envelope(creds, registry)
            # No KMS calls yet — encrypt under v1 is local-only.
            assert client.encrypt.call_count == 0

            # Rotate the DEK from v1 to v2 (the KMS version).
            v2_wrapped, new_version = rewrap_dek(
                dek_wrapped=v1_wrapped,
                from_version=1,
                to_version=2,
                registry=registry,
            )
            assert new_version == 2
            # Rotation made one KMS encrypt call (re-wrap under v2).
            assert client.encrypt.call_count == 1

            # The row now decrypts via KMS at v2.
            decrypted = decrypt_credentials_envelope(
                credentials_encrypted=ct,
                dek_wrapped=v2_wrapped,
                key_version=2,
                registry=registry,
            )
            assert decrypted == creds
            assert client.decrypt.call_count == 1


# ---------------------------------------------------------------------------
# Settings → registry wiring
# ---------------------------------------------------------------------------


class TestRegistryLoadFromSettings:
    def test_load_kek_registry_includes_kms_when_resource_and_version_set(
        self, monkeypatch,
    ):
        from cyrenza.connectors.crypto_envelope import load_kek_registry
        from cyrenza.config import get_settings

        # Patch the settings instance the loader reads.
        settings = get_settings()
        monkeypatch.setattr(
            settings, "connector_kek_kms_resource", _KMS_RESOURCE,
        )
        monkeypatch.setattr(settings, "connector_kek_kms_version", 5)

        registry = load_kek_registry()
        kms_entry = registry.get(5)
        assert kms_entry.kind == "kms"
        assert kms_entry.material == _KMS_RESOURCE

    def test_load_kek_registry_skips_kms_when_resource_empty(
        self, monkeypatch,
    ):
        """Local-dev default — empty resource means no KMS entry,
        behaviour byte-identical to pre-Plan-3 single-KEK mode."""
        from cyrenza.connectors.crypto_envelope import load_kek_registry
        from cyrenza.config import get_settings

        settings = get_settings()
        monkeypatch.setattr(settings, "connector_kek_kms_resource", "")
        monkeypatch.setattr(settings, "connector_kek_kms_version", 99)

        registry = load_kek_registry()
        # v99 must NOT be registered when resource is empty.
        with pytest.raises(ConnectorError, match="Unknown KEK version 99"):
            registry.get(99)
