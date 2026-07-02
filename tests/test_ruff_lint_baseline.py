"""CI gate: freeze the ruff lint count so new violations can't creep in.

The 2026-06-04 cleanup took ruff from 3,448 -> ~500 (auto-fix of imports /
pyupgrade / unused-imports + a FastAPI-aware B008 config). The remainder is a
manual tail (N806 domain variable names, B904 exception chaining, F841, E402
lazy imports, naming conventions) that is low-ROI / risky to mass-edit right
now. This records the current per-RULE count and fails when any rule's count
goes UP — a cheap regression gate that doesn't force the full cleanup today.

Reductions are rewarded: ``test_ruff_baseline_not_stale`` reminds you to
ratchet the baseline DOWN as you fix things, so regressions can't creep back.

Mirrors ``tests/test_no_raw_sql_in_routers.py``. A brand-new rule code that
isn't in the baseline defaults to 0 allowed, so any first-time violation of a
new rule also fails — no separate coverage test needed.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent

# Baseline captured 2026-06-04 after the P2 ruff cleanup. ruff rule code ->
# MAXIMUM acceptable count across the repo (cyrenza/ + tests/). New violations
# (count up) fail CI; reductions should be ratcheted down here. The long-lived
# goal is for every entry to decay toward zero.
_RUFF_BASELINE: dict[str, int] = {
    "N806": 167,  # non-lowercase var (mostly domain names: matrices, models)
    "B904": 52,   # raise-without-from — ratcheted 53->52 (gdpr export now chains `from e`)
    "F841": 52,   # ratcheted 2026-07-02   # unused variable ruff couldn't auto-fix — needs judgment
    "F401": 27,   # ratcheted 45->27, 2026-07-02 debt burn   # unused import (incl. intentional re-exports in 3 __init__.py)
    "I001": 5,    # ratcheted 38->5, 2026-07-02   # unsorted imports (in files excluded from the auto-fix pass)
    "E402": 22,   # module-import-not-at-top (often deliberate lazy imports)
    "B017": 20,   # ratcheted 21->20, 2026-07-02   # assert pytest.raises(Exception) — too broad, in tests
    "B007": 14,   # unused loop control variable
    "N814": 13,   # camelcase-imported-as-constant
    "UP017": 0,   # ratcheted 2026-07-02  # datetime.timezone.utc (in excluded files)
    "B905": 9,    # zip-without-explicit-strict
    "N802": 5,    # ratcheted 8->5, 2026-07-02 (mini-DSL scripts noqa'd)    # invalid-function-name
    "N803": 7,    # invalid-argument-name
    "N818": 7,    # error-suffix-on-exception-name
    "E701": 6,    # multiple-statements-on-one-line-colon
    "F821": 6,    # undefined-name (runtime-safe forward-refs; see test_no_undefined_names)
    "E731": 5,    # lambda-assignment
    "E702": 4,    # multiple-statements-on-one-line-semicolon
    "E712": 3,    # true-false-comparison
    "E741": 2,    # ratcheted 3->2, 2026-07-02    # ambiguous-variable-name
    "B023": 1,    # function-uses-loop-variable
    "F811": 0,    # ratcheted 1->0, 2026-07-02 (dead dup route + dup test removed)    # redefined-while-unused
    "N817": 1,    # camelcase-imported-as-acronym
    "UP007": 1,   # non-pep604-annotation-union
    "UP031": 1,   # printf-string-formatting
    "UP035": 0,   # ratcheted 2026-07-02   # deprecated-import
    "UP037": 0,   # ratcheted 2026-07-02   # quoted-annotation
    "UP041": 0,   # ratcheted 2026-07-02   # timeout-error-alias
}

_STAT_RE = re.compile(r"^\s*(\d+)\s+([A-Z]+\d+)\b")


def _ruff_counts() -> dict[str, int]:
    """Per-rule violation counts from ``ruff check . --statistics``."""
    cmd = ["ruff", "check", ".", "--statistics", "--no-cache"]
    if shutil.which("ruff") is None:
        cmd = [sys.executable, "-m", "ruff", *cmd[1:]]
    proc = subprocess.run(cmd, cwd=_REPO_ROOT, capture_output=True, text=True)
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
    assert counts, "ruff produced no statistics — is ruff installed and configured?"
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
