"""Connector credential envelope encryption (PR-F1).

The legacy ``cyrenza/connectors/crypto.py`` wraps the credentials dict
directly with the global Fernet KEK. That model has two structural
problems:

  1. Rotating the KEK requires decrypting + re-encrypting every row
     under load — an error mid-sweep silently leaves rows
     undecryptable until the next deploy.
  2. A leaked KEK exposes EVERY tenant's credentials at once.

This module replaces it with a versioned KEK envelope:

  DEK              = Fernet.generate_key()              # per-row
  credentials_enc  = Fernet(DEK).encrypt(json(creds))
  dek_wrapped      = Fernet(KEK_v_active).encrypt(DEK)
  key_version      = v_active

Read path: unwrap DEK with ``KEK_v[key_version]``, decrypt
credentials with DEK. Rotation re-wraps DEKs only — credentials
ciphertext never moves.

Backwards compatibility: rows where ``key_version IS NULL`` use the
legacy single-KEK path in :mod:`cyrenza.connectors.crypto`. The
PR-F2 admin endpoint ships a backfill that converts them.

Settings (cyrenza/config.py):
  * ``connector_encryption_key`` — KEK v1 (existing). Always present.
  * ``connector_encryption_keks_extra`` — list of
    ``[{"version": int, "key": str}]`` for v2+. Empty by default.
  * ``connector_encryption_active_version`` — which KEK version
    wraps NEW writes. Defaults to 1. Setting to 0 disables envelope
    (writes fall back to the legacy single-KEK path — emergency
    escape hatch only).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import structlog
from cryptography.fernet import Fernet, InvalidToken

from cyrenza.exceptions import ConnectorError

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class KEKRegistry:
    """Versioned map of KEKs the encrypt/decrypt paths consult.

    ``keys[v]`` returns the base64 Fernet key for that version.
    ``active_version`` is what NEW writes use; older versions stay
    in the registry until rotation finishes and operators retire
    them.
    """
    keys: dict[int, str]
    active_version: int

    def get(self, version: int) -> str:
        try:
            return self.keys[version]
        except KeyError as exc:
            raise ConnectorError(
                f"Unknown KEK version {version} — operator must register "
                "this version in connector_encryption_keks_extra before "
                "decrypting rows wrapped at this version."
            ) from exc

    @property
    def is_envelope_active(self) -> bool:
        return self.active_version > 0


def load_kek_registry() -> KEKRegistry:
    """Build the registry from settings. v1 is always
    ``settings.connector_encryption_key`` (the legacy single-KEK,
    re-purposed as v1). v2+ come from
    ``settings.connector_encryption_keks_extra``."""
    from cyrenza.config import get_settings

    settings = get_settings()
    keys: dict[int, str] = {}
    primary = getattr(settings, "connector_encryption_key", "") or ""
    if primary:
        keys[1] = primary
    extra = list(getattr(settings, "connector_encryption_keks_extra", []) or [])
    for entry in extra:
        if not isinstance(entry, dict):
            continue
        version = entry.get("version")
        key = entry.get("key")
        if not isinstance(version, int) or version < 1 or not key:
            continue
        keys[version] = str(key)
    active = int(getattr(settings, "connector_encryption_active_version", 1) or 0)
    return KEKRegistry(keys=keys, active_version=active)


def encrypt_credentials_envelope(
    data: dict, registry: KEKRegistry,
) -> tuple[str, str, int]:
    """Encrypt credentials under a fresh DEK; wrap the DEK with the
    active KEK. Returns ``(credentials_enc, dek_wrapped, key_version)``.

    Raises :class:`ConnectorError` when the active KEK is not in the
    registry (operator misconfigured rotation) or when the active
    version is 0 (envelope disabled — caller should fall back to the
    legacy path).
    """
    if registry.active_version == 0:
        raise ConnectorError(
            "Envelope encryption is disabled (active_version=0). "
            "Caller should use the legacy single-KEK path."
        )
    kek = registry.get(registry.active_version)
    try:
        dek = Fernet.generate_key()
        creds_payload = json.dumps(data, separators=(",", ":")).encode()
        credentials_enc = Fernet(dek).encrypt(creds_payload).decode()
        dek_wrapped = Fernet(
            kek.encode() if isinstance(kek, str) else kek,
        ).encrypt(dek).decode()
        return credentials_enc, dek_wrapped, registry.active_version
    except (ValueError, TypeError) as e:
        raise ConnectorError(
            f"Envelope encryption failed: invalid key or value: {e}"
        ) from e


def decrypt_credentials_envelope(
    *,
    credentials_encrypted: str,
    dek_wrapped: str,
    key_version: int,
    registry: KEKRegistry,
) -> dict[str, Any]:
    """Unwrap the DEK with the matching KEK, decrypt the credentials.

    Raises :class:`ConnectorError` on:
      * unknown ``key_version`` (operator removed the KEK before
        rotation finished)
      * tampered or corrupt ``dek_wrapped`` / ``credentials_encrypted``
      * any cryptographic failure
    """
    if not credentials_encrypted or not dek_wrapped:
        raise ConnectorError(
            "Envelope decrypt requires both credentials_encrypted "
            "and dek_wrapped — one is missing"
        )
    kek = registry.get(key_version)
    try:
        dek = Fernet(
            kek.encode() if isinstance(kek, str) else kek,
        ).decrypt(dek_wrapped.encode())
    except InvalidToken as exc:
        raise ConnectorError(
            f"DEK unwrap failed at key_version={key_version} — KEK "
            "may be corrupted or the wrong version registered."
        ) from exc
    try:
        decrypted = Fernet(dek).decrypt(credentials_encrypted.encode())
    except InvalidToken as exc:
        raise ConnectorError(
            "Credentials decrypt failed under unwrapped DEK — "
            "ciphertext may be corrupted."
        ) from exc
    try:
        return json.loads(decrypted)
    except (ValueError, json.JSONDecodeError) as e:
        raise ConnectorError(f"Credential payload not valid JSON: {e}") from e


def rewrap_dek(
    *,
    dek_wrapped: str,
    from_version: int,
    to_version: int,
    registry: KEKRegistry,
) -> tuple[str, int]:
    """Re-wrap a DEK from one KEK version to another. Used by the
    rotation tool. Returns ``(new_dek_wrapped, to_version)``.

    Credentials ciphertext is never touched — only the DEK wrapper
    moves to the new KEK.
    """
    if from_version == to_version:
        return dek_wrapped, to_version
    from_kek = registry.get(from_version)
    to_kek = registry.get(to_version)
    try:
        dek = Fernet(
            from_kek.encode() if isinstance(from_kek, str) else from_kek,
        ).decrypt(dek_wrapped.encode())
        new_wrapped = Fernet(
            to_kek.encode() if isinstance(to_kek, str) else to_kek,
        ).encrypt(dek).decode()
        return new_wrapped, to_version
    except InvalidToken as exc:
        raise ConnectorError(
            f"Re-wrap failed: DEK could not be unwrapped at "
            f"from_version={from_version}. Either the source KEK is "
            "wrong or the row was never wrapped at that version."
        ) from exc


async def backfill_legacy_rows(
    *,
    dry_run: bool,
    batch_size: int,
    registry: KEKRegistry,
    db: Any,
) -> dict[str, int]:
    """PR-F2 — convert every connector_config row with
    ``key_version IS NULL`` to envelope form at the active version.

    Per-batch transactional: a failure mid-sweep leaves the DB
    consistent (already-converted rows stay converted; the rest
    stay legacy and the next run picks them up).

    Returns ``{"converted": N, "skipped": M, "failed": F}``.
    """
    from sqlalchemy import select, update

    from cyrenza.config import get_settings
    from cyrenza.models import ConnectorConfigRow

    if not registry.is_envelope_active:
        raise ConnectorError(
            "Envelope encryption is disabled (active_version=0). "
            "Enable it before backfilling."
        )

    settings = get_settings()
    legacy_kek = getattr(settings, "connector_encryption_key", "") or ""
    if not legacy_kek:
        raise ConnectorError(
            "settings.connector_encryption_key is empty — cannot decrypt "
            "legacy rows for backfill."
        )

    converted = 0
    skipped = 0
    failed = 0

    while True:
        stmt = (
            select(ConnectorConfigRow)
            .where(ConnectorConfigRow.key_version.is_(None))
            .where(ConnectorConfigRow.credentials_encrypted.isnot(None))
            .limit(batch_size)
        )
        rows = list((await db.execute(stmt)).scalars().all())
        if not rows:
            break

        for row in rows:
            try:
                # Legacy decrypt: single-KEK Fernet over the credentials.
                creds = _legacy_decrypt(row.credentials_encrypted, legacy_kek)
                # Re-encrypt under the active envelope.
                ct, dek_wrapped, version = encrypt_credentials_envelope(
                    creds, registry,
                )
                if dry_run:
                    skipped += 1
                    continue
                await db.execute(
                    update(ConnectorConfigRow)
                    .where(ConnectorConfigRow.id == row.id)
                    .values(
                        credentials_encrypted=ct,
                        dek_wrapped=dek_wrapped,
                        key_version=version,
                    )
                )
                converted += 1
            # rationale: backfill best-effort; one row's decrypt failure
            # must not stop the sweep — a corrupt row is logged and
            # left as-is for operator inspection
            except Exception as e:
                failed += 1
                logger.warning(
                    "envelope_backfill_row_failed",
                    row_id=row.id, error=str(e)[:200],
                )

        if not dry_run:
            await db.commit()
        # If dry-run, the SELECT will keep returning the same rows;
        # break after one batch.
        if dry_run:
            break

    logger.info(
        "envelope_backfill_complete",
        converted=converted, skipped=skipped, failed=failed,
        dry_run=dry_run,
    )
    return {"converted": converted, "skipped": skipped, "failed": failed}


async def rotate_kek_version(
    *,
    from_version: int,
    to_version: int,
    dry_run: bool,
    batch_size: int,
    registry: KEKRegistry,
    db: Any,
) -> dict[str, int]:
    """PR-F2 — re-wrap every row at ``from_version`` to
    ``to_version``. Credentials ciphertext is never touched — only
    ``dek_wrapped`` and ``key_version`` move.

    Both versions must be in the registry; the rotation tool
    refuses to start otherwise. After this completes, the operator
    can remove ``from_version`` from
    ``connector_encryption_keks_extra``.

    Returns ``{"converted": N, "skipped": M, "failed": F}``.
    """
    from sqlalchemy import select, update

    from cyrenza.models import ConnectorConfigRow

    # Pre-flight: both versions must resolve.
    registry.get(from_version)
    registry.get(to_version)
    if from_version == to_version:
        return {"converted": 0, "skipped": 0, "failed": 0}

    converted = 0
    skipped = 0
    failed = 0

    while True:
        stmt = (
            select(ConnectorConfigRow)
            .where(ConnectorConfigRow.key_version == from_version)
            .where(ConnectorConfigRow.dek_wrapped.isnot(None))
            .limit(batch_size)
        )
        rows = list((await db.execute(stmt)).scalars().all())
        if not rows:
            break

        for row in rows:
            try:
                new_wrapped, new_version = rewrap_dek(
                    dek_wrapped=row.dek_wrapped,
                    from_version=from_version,
                    to_version=to_version,
                    registry=registry,
                )
                if dry_run:
                    skipped += 1
                    continue
                await db.execute(
                    update(ConnectorConfigRow)
                    .where(ConnectorConfigRow.id == row.id)
                    .values(
                        dek_wrapped=new_wrapped,
                        key_version=new_version,
                    )
                )
                converted += 1
            # rationale: rotation best-effort per row; a corrupt
            # dek_wrapped is logged and left for operator inspection
            except Exception as e:
                failed += 1
                logger.warning(
                    "envelope_rotate_row_failed",
                    row_id=row.id, error=str(e)[:200],
                )

        if not dry_run:
            await db.commit()
        if dry_run:
            break

    logger.info(
        "envelope_rotate_complete",
        from_version=from_version, to_version=to_version,
        converted=converted, skipped=skipped, failed=failed,
        dry_run=dry_run,
    )
    return {"converted": converted, "skipped": skipped, "failed": failed}


def _legacy_decrypt(ciphertext: str, kek: str) -> dict[str, Any]:
    """Single-KEK Fernet decrypt for backfill of legacy rows. Lives
    here (not in crypto.py) so the backfill is self-contained and
    crypto.py's public ``decrypt_credentials`` doesn't grow a
    "force legacy mode" parameter."""
    try:
        return json.loads(
            Fernet(
                kek.encode() if isinstance(kek, str) else kek,
            ).decrypt(ciphertext.encode())
        )
    except InvalidToken as exc:
        raise ConnectorError(
            "Legacy credentials decrypt failed — KEK rotated before "
            "backfill ran or row is corrupt."
        ) from exc


__all__ = [
    "KEKRegistry",
    "backfill_legacy_rows",
    "decrypt_credentials_envelope",
    "encrypt_credentials_envelope",
    "load_kek_registry",
    "rewrap_dek",
    "rotate_kek_version",
]
