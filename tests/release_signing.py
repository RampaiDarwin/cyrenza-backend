"""Ephemeral test-only release signer; never a deployment trust anchor."""
import base64

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from cyrenza.security.release_signatures import release_signature_payload

KEY=Ed25519PrivateKey.generate()
PUBLIC_KEYS={"controlled-test-signer":base64.b64encode(KEY.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)).decode()}


def sign_release(payload):
    result=dict(payload)
    result["signature"]={"algorithm":"Ed25519","key_id":"controlled-test-signer",
        "value":base64.b64encode(KEY.sign(release_signature_payload(payload))).decode()}
    return result
