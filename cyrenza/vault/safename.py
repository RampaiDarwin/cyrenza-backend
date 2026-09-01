"""Filename sanitisation for vault uploads — Phase 7 remediation B1.

The upload path interpolates the user-supplied filename directly into a
storage path like::

    vault/<tenant_id>/<workspace_id>/<file_id>/<filename>

Before remediation, a crafted filename such as ``../../../etc/passwd`` or
one carrying null bytes or Unicode right-to-left overrides could escape
the tenant's storage prefix on the local backend (and still end up as a
weird key on GCS/S3). :func:`sanitize_filename` forces the input to a
safe leaf name before any storage interpolation.

Contract:

* Accepts raw user input (HTTP multipart filename).
* Returns a safe leaf name: no path separators, no control chars, no
  reserved Windows names, UTF-8 length ≤ 255 bytes.
* Raises :class:`UnsafeFilenameError` on unrecoverable input (empty,
  all-punctuation after stripping, too long even after truncation).

Callers should sanitise BEFORE any storage-path construction. The
function is deterministic and fast; tests cover the known attack
classes plus the happy path.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import PurePosixPath, PureWindowsPath
from urllib.parse import quote


class UnsafeFilenameError(ValueError):
    """Raised when a filename can't be rescued into a safe leaf name."""


# Control characters (0x00-0x1F and 0x7F) — null byte being the most
# common injection vector, but the whole block is illegal in filenames
# on every major filesystem.
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

# Unicode bidirectional override and embedding characters — used in the
# "document-looking-like-a-PDF-but-actually-an-.exe" class of attacks
# (e.g. ``report\u202Efdp.exe`` renders as ``reportexe.pdf``).
_BIDI_OVERRIDES = re.compile(
    "["
    "\u202a\u202b\u202c\u202d\u202e"  # LRE, RLE, PDF, LRO, RLO
    "\u2066\u2067\u2068\u2069"        # LRI, RLI, FSI, PDI
    "\u200e\u200f"                    # LRM, RLM
    "]"
)

# Windows reserved device names — uploading ``CON.txt`` to a Windows
# host can crash some tooling. Uppercase-safe match.
_WIN_RESERVED = frozenset({
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
})

# Collapsed whitespace pattern — NFKC-normalised filenames with multiple
# adjacent spaces look suspicious and are normalised to a single space.
_MULTI_WS = re.compile(r"\s+")

# Generous cap matching most filesystem limits (ext4, APFS, NTFS all
# land around 255 bytes). Expressed in bytes because UTF-8 multibyte
# chars can blow character-count checks.
_MAX_BYTES = 255


def _strip_leafward(name: str) -> str:
    """Reduce *name* to the last path component under BOTH Windows and
    POSIX separator rules. Catches mixed-OS traversal like ``a/b\\..\\c``.
    """
    # Windows path first — handles ``..\\``, UNC paths ``\\\\?\\``, drive
    # prefixes ``C:``. Then POSIX on the result for ``/`` separators.
    cleaned = PureWindowsPath(name).name
    cleaned = PurePosixPath(cleaned).name
    return cleaned


def sanitize_filename(name: str) -> str:
    """Return a safe leaf filename or raise :class:`UnsafeFilenameError`.

    Steps applied, in order:

    1. Normalise to NFKC so look-alike Unicode codepoints collapse to
       canonical form (``\\u2044`` fraction-slash → ``/``, which is then
       caught by step 3).
    2. Strip control characters and bidirectional overrides.
    3. Take the final path component under both Windows and POSIX
       separator rules (``..\\..\\foo.exe`` → ``foo.exe``).
    4. Collapse runs of whitespace to single spaces.
    5. Reject empty / whitespace-only / all-dots results.
    6. Reject Windows reserved device names.
    7. Truncate to 255 bytes (UTF-8) preserving the extension when
       possible.
    """
    if not isinstance(name, str):
        raise UnsafeFilenameError(
            f"filename must be a string, got {type(name).__name__}"
        )

    # Step 1: Unicode normalisation — collapse look-alike codepoints.
    cleaned = unicodedata.normalize("NFKC", name)

    # Step 2: strip control chars + BIDI overrides.
    cleaned = _CONTROL_CHARS.sub("", cleaned)
    cleaned = _BIDI_OVERRIDES.sub("", cleaned)

    # Step 3: kill traversal via both separator conventions.
    cleaned = _strip_leafward(cleaned)

    # Step 4: whitespace normalisation + surrounding whitespace strip.
    cleaned = _MULTI_WS.sub(" ", cleaned).strip()

    # Step 5: reject unrecoverable inputs.
    if not cleaned:
        raise UnsafeFilenameError("filename is empty after sanitisation")
    # ``..`` or ``.`` alone would be stripped by Step 3 (PurePath.name
    # returns "" for them), so if we get here with only dots it's
    # something like ``...`` which is still unsafe-looking.
    if set(cleaned) <= {"."}:
        raise UnsafeFilenameError("filename consists only of dots")

    # Step 6: Windows reserved name check — strip extension first.
    stem = cleaned.rsplit(".", 1)[0].upper()
    if stem in _WIN_RESERVED:
        raise UnsafeFilenameError(
            f"filename {cleaned!r} uses a Windows reserved device name"
        )

    # Step 7: byte-length cap. Try to preserve the extension.
    encoded = cleaned.encode("utf-8")
    if len(encoded) > _MAX_BYTES:
        # Split on last dot to preserve extension; if no dot, truncate
        # the name and call it done.
        ext_idx = cleaned.rfind(".")
        if ext_idx > 0:
            stem, ext = cleaned[:ext_idx], cleaned[ext_idx:]
            ext_bytes = ext.encode("utf-8")
            if len(ext_bytes) >= _MAX_BYTES - 8:
                # Pathological extension — drop it.
                cleaned = _truncate_bytes(cleaned, _MAX_BYTES)
            else:
                budget = _MAX_BYTES - len(ext_bytes)
                cleaned = _truncate_bytes(stem, budget) + ext
        else:
            cleaned = _truncate_bytes(cleaned, _MAX_BYTES)

    # Final validation — if truncation collapsed us back to empty or
    # pure-dots, reject.
    if not cleaned or set(cleaned) <= {"."}:
        raise UnsafeFilenameError(
            "filename unrecoverable after byte-length truncation"
        )
    return cleaned


def content_disposition(disposition: str, filename: str) -> str:
    """Return an RFC 6266/5987 header value that is safe for ASGI headers.

    Starlette encodes response headers as latin-1. Vault names and generated
    work-product titles legitimately contain em dashes, currency symbols and
    non-Latin characters, so the display name cannot be written directly to a
    ``filename=`` parameter. Keep an ASCII fallback for legacy clients and
    carry the complete UTF-8 name in ``filename*``.
    """
    if not re.fullmatch(r"[A-Za-z]+", disposition):
        raise ValueError("invalid Content-Disposition type")
    if not isinstance(filename, str):
        raise TypeError("filename must be a string")

    ascii_name = unicodedata.normalize("NFKD", filename)
    ascii_name = ascii_name.encode("ascii", "ignore").decode("ascii")
    ascii_name = _CONTROL_CHARS.sub("", ascii_name)
    ascii_name = ascii_name.replace("\\", "_").replace('"', "'").strip()
    if not ascii_name:
        ascii_name = "download"
    encoded_name = quote(filename, safe="")
    return (
        f'{disposition}; filename="{ascii_name}"; '
        f"filename*=UTF-8''{encoded_name}"
    )


def _truncate_bytes(s: str, max_bytes: int) -> str:
    """Truncate *s* so its UTF-8 encoding fits in *max_bytes*, without
    splitting a multibyte character."""
    encoded = s.encode("utf-8")
    if len(encoded) <= max_bytes:
        return s
    # Decode-with-errors='ignore' trims the partial final codepoint.
    return encoded[:max_bytes].decode("utf-8", errors="ignore")
