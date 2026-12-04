#!/usr/bin/env python3
"""OpenAPI contract drift gate (Tranche 4).

Re-generates the OpenAPI spec from the live FastAPI app, computes its
SHA-256 hash, and compares against ``docs/api/openapi.lock.sha256``.
Fails the build (exit code 1) on drift so PR authors are forced to
acknowledge contract changes before merge — and FE codegen consumers
get a stable spec to pin.

Usage:
  # CI mode — fails on drift
  python tools/openapi_contract_check.py

  # Update the lock + spec after intentional contract changes
  python tools/openapi_contract_check.py --update
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = REPO_ROOT / "docs" / "api" / "openapi.json"
LOCK_PATH = REPO_ROOT / "docs" / "api" / "openapi.lock.sha256"


def _generate_spec() -> tuple[str, str]:
    """Build readable spec text and the canonical compact-spec SHA-256."""
    sys.path.insert(0, str(REPO_ROOT))
    from cyrenza.app import create_app

    app = create_app()
    spec = app.openapi()
    # ``servers`` and a few transient fields drift between local and CI;
    # strip before hashing.
    spec.pop("servers", None)
    readable = json.dumps(spec, indent=2, sort_keys=True)
    canonical = json.dumps(spec, sort_keys=True, separators=(",", ":"))
    sha = hashlib.sha256(canonical.encode()).hexdigest()
    return readable, sha


def _read_lock() -> str | None:
    if not LOCK_PATH.exists():
        return None
    return LOCK_PATH.read_text().split()[0].strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--update", action="store_true",
        help="Overwrite docs/api/openapi.json + lock with the current spec.",
    )
    args = parser.parse_args()

    canonical, sha = _generate_spec()
    locked = _read_lock()

    if args.update:
        SPEC_PATH.parent.mkdir(parents=True, exist_ok=True)
        SPEC_PATH.write_text(canonical)
        LOCK_PATH.write_text(f"{sha}  openapi.json\n")
        print(f"updated {SPEC_PATH.relative_to(REPO_ROOT)} (sha {sha[:16]}...)")
        return 0

    if locked is None:
        print(
            "ERROR: no committed lock file. Run with --update to create one.",
            file=sys.stderr,
        )
        return 1

    if locked != sha:
        print(
            "ERROR: OpenAPI spec drifted from committed lock.\n"
            f"  Committed: {locked}\n"
            f"  Generated: {sha}\n\n"
            "If the contract change is intentional, run:\n"
            "  python tools/openapi_contract_check.py --update\n"
            "and commit the updated docs/api/openapi.{json,lock.sha256} files.",
            file=sys.stderr,
        )
        return 1

    print(f"openapi spec matches lock ({sha[:16]}...)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
