"""CI gate: keep the repository at zero Ruff violations."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent

# An empty baseline means every enabled rule has a maximum of zero.
_RUFF_BASELINE: dict[str, int] = {}

_STAT_RE = re.compile(r"^\s*(\d+)\s+([A-Z]+\d+)\b")


def _ruff_counts() -> dict[str, int]:
    """Per-rule violation counts from ``ruff check . --statistics``."""
    cmd = ["ruff", "check", ".", "--statistics", "--no-cache"]
    if shutil.which("ruff") is None:
        cmd = [sys.executable, "-m", "ruff", *cmd[1:]]
    proc = subprocess.run(cmd, cwd=_REPO_ROOT, capture_output=True, text=True)
    if proc.returncode not in (0, 1):
        raise AssertionError(f"ruff failed to run: {proc.stderr.strip()}")
    counts: dict[str, int] = {}
    for line in proc.stdout.splitlines():
        m = _STAT_RE.match(line)
        if m:
            counts[m.group(2)] = int(m.group(1))
    return counts


def test_no_ruff_rule_exceeds_baseline() -> None:
    """No rule may have MORE violations than its frozen baseline. A rule
    absent from the baseline is allowed 0 — so a new rule's first violation
    fails too."""
    counts = _ruff_counts()
    violations = [
        f"{rule}: {n} (baseline allows {_RUFF_BASELINE.get(rule, 0)})"
        for rule, n in sorted(counts.items())
        if n > _RUFF_BASELINE.get(rule, 0)
    ]
    assert not violations, (
        "New ruff violations above baseline:\n  "
        + "\n  ".join(violations)
        + "\n\nFix them (preferred), or if genuinely intentional, raise the entry "
        "in _RUFF_BASELINE in this file."
    )


def test_ruff_baseline_not_stale() -> None:
    """If a rule's current count is BELOW its baseline, someone fixed some —
    ratchet the baseline down so the gain is locked in."""
    counts = _ruff_counts()
    stale = [
        f"{rule}: now {counts.get(rule, 0)}, baseline {allowed} — ratchet down."
        for rule, allowed in sorted(_RUFF_BASELINE.items())
        if counts.get(rule, 0) < allowed
    ]
    assert not stale, "\n".join(stale)
