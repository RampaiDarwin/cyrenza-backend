"""Connector callback URL signing tests (T-AE Phase 1 P1.8).

Covers:

  * Issue-verify round trip succeeds.
  * Every binding field is bound — mutating tenant_id / connector_id /
    event_type / nonce / timestamp after issuance invalidates the
    signature.
  * Replay window: timestamps older than 300s are rejected; future
    timestamps beyond the window are also rejected.
  * Tamper detection: mutating the signature by one character fails
    verification.
  * Per-secret isolation — a signature issued under secret A does
    NOT verify under secret B.
  * URL shape: query string carries ts, nonce, connector_id,
    event_type, tenant_id, sig. Works with base URLs that already
    carry a query string (``?foo=1``) — the helper appends with
    ``&`` instead of ``?``.
"""
from __future__ import annotations

import urllib.parse

import pytest

from cyrenza.vault.signed_urls import (
    CALLBACK_SIGNATURE_MAX_AGE_SECONDS,
    ConnectorCallbackClaims,
    issue_connector_callback_url,
    verify_connector_callback_signature,
)


_TENANT = "t-callback"
_CONNECTOR = "c-imanage"
_EVENT = "document.created"


def _parse_qs(url: str) -> dict[str, str]:
    parsed = urllib.parse.urlparse(url)
    return {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}


# ---------------------------------------------------------------------------
# Round-trip.
# ---------------------------------------------------------------------------


class TestRoundTrip:

    def test_issue_returns_url_with_expected_query_params(self):
        url, claims = issue_connector_callback_url(
            tenant_id=_TENANT, connector_id=_CONNECTOR,
            event_type=_EVENT,
            base_url="https://api.cyrenza.com/v1/connectors/webhook/imanage",
            secret="test-secret",
        )
        qs = _parse_qs(url)
        assert qs["tenant_id"] == _TENANT
        assert qs["connector_id"] == _CONNECTOR
        assert qs["event_type"] == _EVENT
        assert qs["nonce"] == claims.nonce
        assert qs["ts"] == str(claims.issued_at)
        assert len(qs["sig"]) == 64  # SHA-256 hex digest length

    def test_verify_valid_signature_returns_true(self):
        url, claims = issue_connector_callback_url(
            tenant_id=_TENANT, connector_id=_CONNECTOR,
            event_type=_EVENT,
            base_url="https://api.cyrenza.com/v1/connectors/webhook/imanage",
            secret="test-secret",
        )
        qs = _parse_qs(url)
        assert verify_connector_callback_signature(
            tenant_id=qs["tenant_id"],
            connector_id=qs["connector_id"],
            event_type=qs["event_type"],
            nonce=qs["nonce"],
            timestamp=qs["ts"],
            signature=qs["sig"],
            secret="test-secret",
        ) is True

    def test_claims_expose_binding(self):
        _, claims = issue_connector_callback_url(
            tenant_id=_TENANT, connector_id=_CONNECTOR,
            event_type=_EVENT,
            base_url="https://x",
            secret="s",
        )
        assert isinstance(claims, ConnectorCallbackClaims)
        assert claims.tenant_id == _TENANT
        assert claims.connector_id == _CONNECTOR
        assert claims.event_type == _EVENT
        assert claims.nonce


# ---------------------------------------------------------------------------
# Binding enforcement.
# ---------------------------------------------------------------------------


class TestBindingEnforcement:
    """Mutating any bound field invalidates the signature."""

    def _issue(self):
        url, _ = issue_connector_callback_url(
            tenant_id=_TENANT, connector_id=_CONNECTOR,
            event_type=_EVENT,
            base_url="https://x", secret="s",
        )
        return _parse_qs(url)

    def test_wrong_tenant_fails(self):
        qs = self._issue()
        assert verify_connector_callback_signature(
            tenant_id="t-other",
            connector_id=qs["connector_id"],
            event_type=qs["event_type"],
            nonce=qs["nonce"], timestamp=qs["ts"],
            signature=qs["sig"], secret="s",
        ) is False

    def test_wrong_connector_fails(self):
        qs = self._issue()
        assert verify_connector_callback_signature(
            tenant_id=qs["tenant_id"],
            connector_id="c-other",
            event_type=qs["event_type"],
            nonce=qs["nonce"], timestamp=qs["ts"],
            signature=qs["sig"], secret="s",
        ) is False

    def test_wrong_event_type_fails(self):
        qs = self._issue()
        assert verify_connector_callback_signature(
            tenant_id=qs["tenant_id"],
            connector_id=qs["connector_id"],
            event_type="document.deleted",
            nonce=qs["nonce"], timestamp=qs["ts"],
            signature=qs["sig"], secret="s",
        ) is False

    def test_wrong_nonce_fails(self):
        qs = self._issue()
        assert verify_connector_callback_signature(
            tenant_id=qs["tenant_id"],
            connector_id=qs["connector_id"],
            event_type=qs["event_type"],
            nonce="tampered-nonce",
            timestamp=qs["ts"],
            signature=qs["sig"], secret="s",
        ) is False

    def test_tampered_signature_fails(self):
        qs = self._issue()
        # Flip one character in the signature.
        tampered_sig = (
            ("0" if qs["sig"][0] != "0" else "1") + qs["sig"][1:]
        )
        assert verify_connector_callback_signature(
            tenant_id=qs["tenant_id"],
            connector_id=qs["connector_id"],
            event_type=qs["event_type"],
            nonce=qs["nonce"], timestamp=qs["ts"],
            signature=tampered_sig, secret="s",
        ) is False


# ---------------------------------------------------------------------------
# Replay window.
# ---------------------------------------------------------------------------


class TestReplayWindow:

    def test_old_timestamp_rejected(self):
        url, claims = issue_connector_callback_url(
            tenant_id=_TENANT, connector_id=_CONNECTOR,
            event_type=_EVENT,
            base_url="https://x", secret="s",
        )
        qs = _parse_qs(url)
        # Pretend the clock has advanced past the replay window.
        future_now = claims.issued_at + CALLBACK_SIGNATURE_MAX_AGE_SECONDS + 5
        assert verify_connector_callback_signature(
            tenant_id=qs["tenant_id"],
            connector_id=qs["connector_id"],
            event_type=qs["event_type"],
            nonce=qs["nonce"], timestamp=qs["ts"],
            signature=qs["sig"], secret="s",
            now=future_now,
        ) is False

    def test_future_timestamp_rejected(self):
        """A caller forging a timestamp too far in the future also fails
        — the replay window is symmetric."""
        url, claims = issue_connector_callback_url(
            tenant_id=_TENANT, connector_id=_CONNECTOR,
            event_type=_EVENT,
            base_url="https://x", secret="s",
        )
        qs = _parse_qs(url)
        past_now = claims.issued_at - CALLBACK_SIGNATURE_MAX_AGE_SECONDS - 5
        assert verify_connector_callback_signature(
            tenant_id=qs["tenant_id"],
            connector_id=qs["connector_id"],
            event_type=qs["event_type"],
            nonce=qs["nonce"], timestamp=qs["ts"],
            signature=qs["sig"], secret="s",
            now=past_now,
        ) is False

    def test_non_numeric_timestamp_rejected(self):
        assert verify_connector_callback_signature(
            tenant_id=_TENANT, connector_id=_CONNECTOR,
            event_type=_EVENT, nonce="n", timestamp="not-a-number",
            signature="x" * 64, secret="s",
        ) is False


# ---------------------------------------------------------------------------
# Secret isolation.
# ---------------------------------------------------------------------------


class TestSecretIsolation:

    def test_signature_issued_under_secret_a_fails_under_secret_b(self):
        url, _ = issue_connector_callback_url(
            tenant_id=_TENANT, connector_id=_CONNECTOR,
            event_type=_EVENT,
            base_url="https://x", secret="secret-A",
        )
        qs = _parse_qs(url)
        assert verify_connector_callback_signature(
            tenant_id=qs["tenant_id"],
            connector_id=qs["connector_id"],
            event_type=qs["event_type"],
            nonce=qs["nonce"], timestamp=qs["ts"],
            signature=qs["sig"],
            secret="secret-B",  # different!
        ) is False


# ---------------------------------------------------------------------------
# URL shape — composition with existing query strings.
# ---------------------------------------------------------------------------


class TestUrlShape:

    def test_base_url_without_query_uses_question_mark(self):
        url, _ = issue_connector_callback_url(
            tenant_id=_TENANT, connector_id=_CONNECTOR,
            event_type=_EVENT,
            base_url="https://api.cyrenza.com/v1/cb",
            secret="s",
        )
        assert "?" in url

    def test_base_url_with_query_uses_ampersand(self):
        url, _ = issue_connector_callback_url(
            tenant_id=_TENANT, connector_id=_CONNECTOR,
            event_type=_EVENT,
            base_url="https://api.cyrenza.com/v1/cb?foo=bar",
            secret="s",
        )
        # Starts with the original ?foo=bar, appends with &.
        assert "?foo=bar&" in url
        assert url.count("?") == 1

    def test_two_issuances_same_inputs_produce_different_urls(self):
        """Nonces are freshly generated on every issue — two calls with
        the same binding must produce different URLs so audit trails
        can distinguish them."""
        url_1, _ = issue_connector_callback_url(
            tenant_id=_TENANT, connector_id=_CONNECTOR,
            event_type=_EVENT, base_url="https://x", secret="s",
        )
        url_2, _ = issue_connector_callback_url(
            tenant_id=_TENANT, connector_id=_CONNECTOR,
            event_type=_EVENT, base_url="https://x", secret="s",
        )
        assert url_1 != url_2
