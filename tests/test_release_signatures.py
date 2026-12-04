"""A file hash is not release authority; only a configured signer is trusted."""
import json
from types import SimpleNamespace

import pytest

from cyrenza.security.release_signatures import verify_release_signature
from tests.release_signing import PUBLIC_KEYS, sign_release


@pytest.fixture
def trust(monkeypatch):
    settings=SimpleNamespace(release_signing_public_keys_json=json.dumps(PUBLIC_KEYS))
    monkeypatch.setattr("cyrenza.security.release_signatures.get_settings",lambda:settings)
    return settings


def test_signature_binds_payload_and_revocation_is_immediate(trust):
    bundle=sign_release({"release_id":"controlled","commit_sha":"a"*40,"environment":"production"})
    assert verify_release_signature(bundle)=="controlled-test-signer"
    bundle["commit_sha"]="b"*40
    with pytest.raises(ValueError,match="signature"):
        verify_release_signature(bundle)
    bundle["commit_sha"]="a"*40
    trust.release_signing_public_keys_json="{}"
    with pytest.raises(ValueError,match="trust anchor"):
        verify_release_signature(bundle)


@pytest.mark.parametrize("change",["unsigned","self_trusted","algorithm","corrupt"])
def test_untrusted_approvals_fail_closed(trust,change):
    bundle=sign_release({"release_id":"controlled"})
    if change=="unsigned":
        bundle.pop("signature")
    elif change=="self_trusted":
        bundle["public_keys"]=PUBLIC_KEYS
        trust.release_signing_public_keys_json="{}"
    elif change=="algorithm":
        bundle["signature"]["algorithm"]="none"
    else:
        bundle["signature"]["value"]="not base64"
    with pytest.raises(ValueError):
        verify_release_signature(bundle)
