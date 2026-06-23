"""Opaque, tenant-scoped citation handles.

The pre-2026-05-20 streaming citation payload embedded the raw
``chunk_id`` and ``source_file_id`` (a vault UUID) in every
``citation_delta`` SSE frame, every ``message_delta.citations`` entry,
and on the persisted message read path. That made the "file_id must
never render as visible text" rule a *convention* the FE had to
enforce — one missed substitution and a UUID leaks.

This module replaces the raw-id surface with an opaque HMAC token.
The wire still carries everything the FE needs to render the
footnote drawer (``filename`` / ``section_path`` / ``page`` /
``preview``) plus an opaque ``handle``; the FE can only resolve the
handle back to a preview URL via the authenticated resolution
endpoint, and only for citations issued to its own tenant.

Threat model:

* A leaked handle outside its tenant is unredeemable — the HMAC
  payload binds the handle to ``tenant_id``, and the resolution
  endpoint refuses cross-tenant lookups.
* A leaked handle inside the tenant resolves to the same preview
  URL the user would already get from the citation card; nothing
  new is granted.
* The HMAC key is the dedicated ``citation_handle_secret`` setting,
  falling back to the JWT signing key so dev environments work
  without extra configuration.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
from typing import Any


def _secret_bytes() -> bytes:
    from cyrenza.config import get_settings
    s = get_settings()
    secret = (s.citation_handle_secret or s.jwt_secret or "").encode("utf-8")
    if not secret:
        # Defensive — should never happen because jwt_secret has a default.
        raise RuntimeError("citation_handle_secret / jwt_secret are both empty")
    return secret


def _b64url_encode(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode("ascii").rstrip("=")


def _b64url_decode(s: str) -> bytes:
    pad = (-len(s)) % 4
    return base64.urlsafe_b64decode(s + ("=" * pad))


def sign_citation_handle(
    *,
    tenant_id: str,
    kind: str,
    chunk_id: str,
    source_file_id: str,
    page: int,
) -> str:
    """Build a tenant-scoped opaque handle that the FE can present to
    the resolution endpoint. The handle is base64url ``payload.signature``;
    both parts are decoded server-side and the HMAC is verified before
    any vault lookup runs."""
    payload = {
        "t": tenant_id,
        "k": kind,
        "c": chunk_id,
        "f": source_file_id,
        "p": int(page or 0),
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    sig = hmac.new(_secret_bytes(), raw, hashlib.sha256).digest()
    return f"{_b64url_encode(raw)}.{_b64url_encode(sig)}"


def verify_citation_handle(
    handle: str, *, expected_tenant: str,
) -> dict[str, Any] | None:
    """Return the decoded payload if the handle's HMAC verifies AND
    the embedded tenant matches ``expected_tenant``. Returns ``None``
    on any failure — callers should map ``None`` to ``404 Not Found``
    so a forged handle is indistinguishable from a missing one."""
    if not handle or "." not in handle:
        return None
    try:
        payload_b64, _, sig_b64 = handle.partition(".")
        raw = _b64url_decode(payload_b64)
        sig = _b64url_decode(sig_b64)
        expected_sig = hmac.new(_secret_bytes(), raw, hashlib.sha256).digest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        payload = json.loads(raw.decode("utf-8"))
    # rationale: handle verification — any decode / parse failure must surface as None, not raise
    except Exception:
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("t") != expected_tenant:
        return None
    return payload


def to_wire_citation(
    citation_dict: dict[str, Any], *, tenant_id: str,
) -> dict[str, Any]:
    """Convert an internal citation dict (with raw ``chunk_id`` /
    ``source_file_id``) into the FE-facing wire shape: same fields
    minus the raw vault ids, plus an opaque ``handle`` the FE passes
    back to ``GET /v1/citations/{handle}/preview-url``.

    PROV is the only kind whose id surface was a file UUID; WEB and
    FACT are passed through unchanged (their identifiers are already
    public values like URL / fact_id).
    """
    out = dict(citation_dict)
    kind = out.get("kind")
    if kind == "prov":
        chunk_id = str(out.get("chunk_id") or "")
        source_file_id = str(out.get("source_file_id") or "")
        page = int(out.get("page") or 0)
        if chunk_id and source_file_id:
            out["handle"] = sign_citation_handle(
                tenant_id=tenant_id, kind="prov",
                chunk_id=chunk_id,
                source_file_id=source_file_id,
                page=page,
            )
        # Strip raw vault ids from the wire so the FE can't leak them.
        out.pop("chunk_id", None)
        out.pop("source_file_id", None)
    # WEB / FACT — no raw-id stripping; their identifiers are not
    # tenant-private. (FACT's source_id is the WEB url_hash or similar,
    # already public.)
    return out


__all__ = [
    "sign_citation_handle",
    "to_wire_citation",
    "verify_citation_handle",
]
