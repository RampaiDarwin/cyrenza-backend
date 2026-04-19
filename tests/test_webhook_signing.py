"""PR1.A4 — webhook HMAC signing format + verifier.

The audit's #4 finding: the dispatcher signed only the body and the
verifier compared signatures with ``==`` (timing-leaking). This file
locks in the new contract:

  * Dispatch sets ``X-Webhook-Timestamp: <unix_seconds>`` and signs
    over ``f"{timestamp}.{body}"``.
  * :func:`verify_webhook_signature` uses :func:`hmac.compare_digest`
    and rejects timestamps outside ``±SIGNATURE_MAX_AGE_SECONDS``.
"""

from __future__ import annotations

import hmac
import time

from cyrenza.webhooks.dispatch import (
    SIGNATURE_MAX_AGE_SECONDS,
    _compute_signature,
    verify_webhook_signature,
)

SECRET = "shared-test-secret-do-not-use-in-prod"
BODY = '{"event":"test","timestamp":"2026-04-19T00:00:00Z","data":{"x":1}}'


def test_verify_accepts_fresh_signature():
    ts = str(int(time.time()))
    sig = _compute_signature(SECRET, ts, BODY)
    assert verify_webhook_signature(BODY, ts, sig, SECRET) is True


def test_verify_rejects_tampered_signature():
    ts = str(int(time.time()))
    sig = _compute_signature(SECRET, ts, BODY)
    bad_sig = sig[:-1] + ("0" if sig[-1] != "0" else "1")
    assert verify_webhook_signature(BODY, ts, bad_sig, SECRET) is False


def test_verify_rejects_tampered_body():
    ts = str(int(time.time()))
    sig = _compute_signature(SECRET, ts, BODY)
    assert verify_webhook_signature(BODY + "x", ts, sig, SECRET) is False


def test_verify_rejects_old_timestamp():
    """Timestamp older than the max-age window is rejected even when
    the signature is otherwise valid for that timestamp."""
    old_ts = str(int(time.time()) - SIGNATURE_MAX_AGE_SECONDS - 1)
    sig = _compute_signature(SECRET, old_ts, BODY)
    assert verify_webhook_signature(BODY, old_ts, sig, SECRET) is False


def test_verify_rejects_future_timestamp_outside_window():
    """Timestamps too far in the future are also rejected — bounds the
    skew an attacker can claim if they try to capture-and-prepend."""
    future_ts = str(int(time.time()) + SIGNATURE_MAX_AGE_SECONDS + 1)
    sig = _compute_signature(SECRET, future_ts, BODY)
    assert verify_webhook_signature(BODY, future_ts, sig, SECRET) is False


def test_verify_rejects_non_numeric_timestamp():
    sig = _compute_signature(SECRET, "not-a-timestamp", BODY)
    assert verify_webhook_signature(BODY, "not-a-timestamp", sig, SECRET) is False


def test_verify_uses_compare_digest(monkeypatch):
    """The verifier must route the comparison through
    :func:`hmac.compare_digest` (constant-time). A naive ``==`` would
    leak signature bytes via timing."""
    calls = {"n": 0}
    real = hmac.compare_digest

    def _spy(a, b):
        calls["n"] += 1
        return real(a, b)

    monkeypatch.setattr("cyrenza.webhooks.dispatch.hmac.compare_digest", _spy)

    ts = str(int(time.time()))
    sig = _compute_signature(SECRET, ts, BODY)
    verify_webhook_signature(BODY, ts, sig, SECRET)

    assert calls["n"] == 1, "verify_webhook_signature must call hmac.compare_digest"


def test_replay_with_captured_signature_outside_window_fails():
    """End-to-end replay scenario: attacker captured a signed request
    one hour ago and replays it now. Even though the (timestamp,
    signature) pair was originally valid, the timestamp falls outside
    the receiver's window → reject."""
    captured_ts = str(int(time.time()) - 3600)
    captured_sig = _compute_signature(SECRET, captured_ts, BODY)
    # Original request would have been accepted at the time it was sent;
    # replayed an hour later the verifier rejects on the age window.
    assert verify_webhook_signature(BODY, captured_ts, captured_sig, SECRET) is False
