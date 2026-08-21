"""Prevent unreviewed drift in the public backend contract."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from cyrenza.app import app

LOCK_PATH = Path(__file__).parents[1] / "docs" / "api" / "openapi.lock.sha256"


def test_openapi_contract_matches_reviewed_lock() -> None:
    expected = LOCK_PATH.read_text(encoding="utf-8").split()[0]
    canonical = json.dumps(
        app.openapi(),
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    actual = hashlib.sha256(canonical).hexdigest()

    assert actual == expected, (
        "The public OpenAPI contract changed. Regenerate the frontend types, "
        "review the contract diff, and update docs/api/openapi.lock.sha256."
    )
