"""
File content validation — verify file type by magic bytes, not just extension.
Prevents upload of malicious files disguised with innocent extensions.
"""

from __future__ import annotations

import structlog

logger = structlog.get_logger(__name__)

# Magic byte signatures for supported file types
_SIGNATURES: dict[str, list[bytes]] = {
    "pdf": [b"%PDF"],
    "docx": [b"PK\x03\x04"],   # ZIP-based (OOXML)
    "xlsx": [b"PK\x03\x04"],   # ZIP-based (OOXML)
    "pptx": [b"PK\x03\x04"],   # ZIP-based (OOXML)
    "doc": [b"\xd0\xcf\x11\xe0"],  # OLE2 compound
    "xls": [b"\xd0\xcf\x11\xe0"],  # OLE2 compound
    "png": [b"\x89PNG"],
    "jpg": [b"\xff\xd8\xff"],
    "jpeg": [b"\xff\xd8\xff"],
    "gif": [b"GIF87a", b"GIF89a"],
    "zip": [b"PK\x03\x04"],
    "html": [b"<!DOCTYPE", b"<html", b"<!doctype"],
}

# Types that don't have reliable magic bytes (text-based)
_TEXT_TYPES = {
    "txt", "csv", "markdown", "md", "json", "html", "htm", "eml",
}


def validate_file_content(
    content: bytes,
    claimed_type: str,
    filename: str = "",
) -> bool:
    """
    Validate that file content matches the claimed type.
    Returns True if valid, raises ValueError if mismatch detected.

    Text-based types (csv, txt, json, md) are always allowed since they
    don't have reliable magic byte signatures.
    """
    claimed = claimed_type.lower().strip(".")

    # Text-based types: no signature to check
    if claimed in _TEXT_TYPES:
        return True

    # Empty files: allow (might be created intentionally)
    if len(content) < 4:
        return True

    # Check if claimed type has known signatures
    if claimed not in _SIGNATURES:
        # Unknown type — allow but log
        logger.debug("file_validation_unknown_type", claimed_type=claimed, filename=filename)
        return True

    # Verify magic bytes match
    expected_sigs = _SIGNATURES[claimed]
    for sig in expected_sigs:
        if content[:len(sig)] == sig:
            return True

    # Mismatch: content doesn't match claimed type
    logger.warning(
        "file_content_mismatch",
        claimed_type=claimed,
        filename=filename,
        first_bytes=content[:8].hex(),
    )
    raise ValueError(
        f"File content does not match claimed type '{claimed}'. "
        f"The file may be corrupted or have an incorrect extension."
    )
