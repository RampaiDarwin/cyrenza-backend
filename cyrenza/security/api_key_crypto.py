"""API key hashing.

New keys are hashed with bcrypt (cost factor 12 — ~100ms per verify on
server-class hardware, tuned so brute-force against a stolen DB dump
is uneconomical). Legacy keys stored with SHA256 continue to verify
via the ``sha256`` algorithm branch so existing tenants don't need to
rotate at deploy time.

:func:`hash_new_api_key` is the **only** path that produces a hash; it
always returns bcrypt. :func:`verify_api_key` dispatches on the
per-row ``key_hash_algo`` column so legacy rows (pre-migration 045)
verify via SHA256 and new rows verify via bcrypt.
"""

from __future__ import annotations

import hashlib
import hmac

import bcrypt


ALGO_BCRYPT = "bcrypt"
ALGO_SHA256 = "sha256"

_BCRYPT_ROUNDS = 12


def hash_new_api_key(raw_key: str) -> tuple[str, str]:
    """Return ``(hash, algo)`` for a freshly-generated API key.

    Always bcrypt. The algo string is recorded alongside the hash so
    :func:`verify_api_key` knows which comparator to use.
    """
    hash_bytes = bcrypt.hashpw(raw_key.encode("utf-8"), bcrypt.gensalt(_BCRYPT_ROUNDS))
    return hash_bytes.decode("ascii"), ALGO_BCRYPT


def verify_api_key(raw_key: str, stored_hash: str, algo: str | None) -> bool:
    """Return True iff ``raw_key`` matches ``stored_hash`` under ``algo``.

    ``algo`` is tolerated as ``None`` so pre-migration rows that lack
    the column still verify under the legacy SHA256 path.
    """
    if not raw_key or not stored_hash:
        return False

    effective_algo = (algo or ALGO_SHA256).lower()

    if effective_algo == ALGO_BCRYPT:
        try:
            return bcrypt.checkpw(raw_key.encode("utf-8"), stored_hash.encode("ascii"))
        except (ValueError, TypeError):
            return False

    if effective_algo == ALGO_SHA256:
        expected = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
        return hmac.compare_digest(expected, stored_hash)

    return False


def legacy_sha256_hash(raw_key: str) -> str:
    """Used by the migration to backfill ``key_hash_algo`` on existing
    rows and by tests that assert legacy-path compatibility."""
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
