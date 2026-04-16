#!/usr/bin/env python3
"""Scaffolding sunset audit (Tranche 7).

Scans the codebase for transitional scaffolding and flags anything
past its sunset date. Used by the pre-merge gate at every tranche.

Recognised markers:

* TRANCHE-N-SUNSET (prefixed with a comment ``#``) — new canonical
  marker. Format::

      # TRANCHE_7_SUNSET: reason

  (Dashes used in the real marker; underscores shown here so this
  docstring doesn't match itself.) The number is the tranche at
  which the code should be deleted. If the current tranche is at
  or past N, the scanner fails.

* Plain keyword markers — legacy transitional notices that existed
  before this script. ``# deprecated``, ``# alias``,
  ``# back-compat``, ``# legacy``. These are flagged as candidates
  but don't fail the build (grace period for the first run).

Usage::

    python scripts/scaffolding_sunset.py --check --current-tranche 7
    python scripts/scaffolding_sunset.py --list            # all markers
    python scripts/scaffolding_sunset.py --legacy-only     # just the
                                                           # soft candidates
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCAN_DIRS = [
    REPO_ROOT / "cyrenza",
    REPO_ROOT / "tests",
    REPO_ROOT / "tools",
    REPO_ROOT / "scripts",
]
SKIP_DIRS = {"__pycache__", ".venv", "venv", ".git"}

_TRANCHE_MARKER = re.compile(r"#\s*TRANCHE-(\d+)-SUNSET\s*:\s*(.*)")
_LEGACY_PATTERNS = (
    re.compile(r"#\s*deprecated\b", re.IGNORECASE),
    re.compile(r"#\s*alias\b", re.IGNORECASE),
    re.compile(r"#\s*back[-\s]?compat\b", re.IGNORECASE),
    re.compile(r"#\s*legacy\b", re.IGNORECASE),
)


@dataclass
class Hit:
    path: Path
    line_num: int
    line: str
    tranche: int | None  # None for legacy markers
    reason: str


def _iter_py_files():
    for base in SCAN_DIRS:
        if not base.exists():
            continue
        for p in base.rglob("*.py"):
            if any(part in SKIP_DIRS for part in p.parts):
                continue
            yield p


def _scan() -> list[Hit]:
    hits: list[Hit] = []
    for p in _iter_py_files():
        try:
            lines = p.read_text().splitlines()
        except (UnicodeDecodeError, OSError):
            continue
        for i, line in enumerate(lines, 1):
            tm = _TRANCHE_MARKER.search(line)
            if tm:
                hits.append(Hit(
                    path=p, line_num=i, line=line.strip(),
                    tranche=int(tm.group(1)),
                    reason=tm.group(2).strip(),
                ))
                continue
            for lp in _LEGACY_PATTERNS:
                if lp.search(line):
                    hits.append(Hit(
                        path=p, line_num=i, line=line.strip(),
                        tranche=None, reason="legacy marker",
                    ))
                    break
    return hits


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true",
                   help="Exit 1 if any TRANCHE-N-SUNSET is at/past current tranche.")
    p.add_argument("--current-tranche", type=int, default=7,
                   help="Current tranche number (default 7).")
    p.add_argument("--list", action="store_true",
                   help="List every marker found, regardless of status.")
    p.add_argument("--legacy-only", action="store_true",
                   help="Show only the legacy (non-TRANCHE) markers.")
    args = p.parse_args()

    hits = _scan()
    tranche_hits = [h for h in hits if h.tranche is not None]
    legacy_hits = [h for h in hits if h.tranche is None]

    if args.list:
        print(f"Scaffolding audit — {len(hits)} total markers")
        for h in sorted(hits, key=lambda h: (h.path, h.line_num)):
            tag = f"T{h.tranche}" if h.tranche else "legacy"
            print(f"  [{tag:>6}] {h.path.relative_to(REPO_ROOT)}:{h.line_num}  "
                  f"{h.line[:100]}")
        return 0

    if args.legacy_only:
        print(f"Legacy markers — {len(legacy_hits)} hits:")
        for h in sorted(legacy_hits, key=lambda h: (h.path, h.line_num)):
            print(f"  {h.path.relative_to(REPO_ROOT)}:{h.line_num}  "
                  f"{h.line[:100]}")
        return 0

    if args.check:
        overdue = [
            h for h in tranche_hits
            if h.tranche <= args.current_tranche
        ]
        if overdue:
            print(
                f"SUNSET OVERDUE — {len(overdue)} scaffolding marker(s) "
                f"at or past current tranche T{args.current_tranche}:"
            )
            for h in sorted(overdue, key=lambda h: (h.tranche, h.path, h.line_num)):
                print(f"  T{h.tranche}  {h.path.relative_to(REPO_ROOT)}:{h.line_num}"
                      f"  {h.reason}")
            return 1
        print(
            f"OK — {len(tranche_hits)} TRANCHE markers found, "
            f"none overdue for T{args.current_tranche}. "
            f"({len(legacy_hits)} legacy markers not enforced.)"
        )
        return 0

    # Default: short summary.
    print(f"{len(hits)} markers ({len(tranche_hits)} TRANCHE, "
          f"{len(legacy_hits)} legacy)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
