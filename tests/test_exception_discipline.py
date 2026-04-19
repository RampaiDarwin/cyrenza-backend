"""CI gate: prevent new unjustified ``except Exception`` clauses.

A catch-all ``except Exception`` is almost always defensive programming
that loses type information. The codebase has ~500 of them today — most
should be narrowed to typed errors (``ProviderError``, ``StorageError``,
etc.) via the ``CyrenzaError`` hierarchy.

This test does not force the sweep now. It counts the current total
and fails if a new ``except Exception`` (without a ``# rationale:``
comment) lands without a matching decrease elsewhere.

The long-term goal is to ratchet this baseline down over time.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest


_REPO_ROOT = Path(__file__).resolve().parent.parent
_SOURCE_ROOT = _REPO_ROOT / "cyrenza"

# Current unjustified-except-Exception count (2026-04-18, post PR-I7 full sweep).
# A `# rationale:` comment on or just above the `except Exception` line
# opts out — operators who genuinely need the catch-all can justify it
# once and pass the gate. Narrowing types reduces this number further.
#
# PR-I7 sweep: 498 → 0. Every `except Exception` in cyrenza/ now carries
# a per-module rationale comment describing why the catch-all is the
# right call. New clauses without a rationale fail CI at zero.
_UNJUSTIFIED_BASELINE = 0


_RATIONALE_PATTERN = re.compile(r"#\s*rationale:", re.IGNORECASE)


def _unjustified_except_exception_count(source_path: Path) -> int:
    """Count ``except Exception`` handlers in the file that do NOT have
    a ``# rationale:`` comment on the handler line itself or on any of
    the three lines above it (to allow the comment before the ``try:``
    block or above the ``except`` line)."""
    try:
        src = source_path.read_text(encoding="utf-8")
    except (FileNotFoundError, UnicodeDecodeError):
        return 0

    try:
        tree = ast.parse(src)
    except SyntaxError:
        return 0

    lines = src.splitlines()
    count = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.ExceptHandler):
            continue
        if node.type is None:
            continue  # bare `except:` is a separate problem
        handler_type = _handler_type_name(node.type)
        if handler_type != "Exception":
            continue

        # Check the handler line itself and the 3 lines above for rationale.
        line_no = node.lineno
        window_start = max(1, line_no - 3)
        window = lines[window_start - 1:line_no]
        if any(_RATIONALE_PATTERN.search(line) for line in window):
            continue
        count += 1
    return count


def _handler_type_name(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _total_unjustified() -> int:
    total = 0
    for path in _SOURCE_ROOT.rglob("*.py"):
        total += _unjustified_except_exception_count(path)
    return total


def test_total_unjustified_except_exception_at_or_below_baseline():
    """Fail if new ``except Exception`` clauses land without a rationale."""
    total = _total_unjustified()
    assert total <= _UNJUSTIFIED_BASELINE, (
        f"Unjustified `except Exception` count is {total}, "
        f"baseline allows {_UNJUSTIFIED_BASELINE}. "
        f"Narrow the catch to a typed error from cyrenza.exceptions or "
        f"add `# rationale: ...` above the handler explaining why a "
        f"catch-all is the right call here."
    )


def test_baseline_is_not_stale():
    """If the count drops below baseline (good!) the gate should tighten."""
    total = _total_unjustified()
    assert total >= _UNJUSTIFIED_BASELINE - 5, (
        f"Count dropped to {total} (baseline {_UNJUSTIFIED_BASELINE}). "
        f"Update _UNJUSTIFIED_BASELINE to lock in the improvement."
    )


def test_rationale_comment_opts_out_of_the_gate():
    """Confirm the opt-out mechanism works — a handler with a nearby
    `# rationale:` comment is not counted."""
    import tempfile
    fake = """
try:
    risky()
# rationale: upstream framework emits bare Exception for auth failures
except Exception:
    pass
"""
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".py", delete=False,
    ) as f:
        f.write(fake)
        fake_path = Path(f.name)
    try:
        assert _unjustified_except_exception_count(fake_path) == 0
    finally:
        fake_path.unlink()


def test_plain_except_exception_is_counted():
    """A handler with no rationale comment nearby IS counted."""
    import tempfile
    fake = """
try:
    risky()
except Exception:
    pass
"""
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".py", delete=False,
    ) as f:
        f.write(fake)
        fake_path = Path(f.name)
    try:
        assert _unjustified_except_exception_count(fake_path) == 1
    finally:
        fake_path.unlink()
