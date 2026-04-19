"""PR1.A4 CI gate — no naive HMAC comparisons.

Any code that compares an HMAC hexdigest against a candidate using
``==`` or ``!=`` leaks the digest byte-by-byte via timing. The canonical
fix is :func:`hmac.compare_digest`, which is constant-time.

This gate AST-walks the repo and fails if it finds a ``Compare`` node
whose operands look like ``hmac.new(...).hexdigest()`` against anything
else. New equality comparisons of computed HMACs must go through
``hmac.compare_digest`` instead.

To grant an exemption (e.g. legitimate string-equality of a constant
placeholder), add a ``# hmac-compare-exempt: <reason>`` comment on the
same or previous line.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CYRENZA_DIR = REPO_ROOT / "cyrenza"
EXEMPT_MARKER = re.compile(r"#\s*hmac-compare-exempt:")


def _is_hmac_hexdigest_call(node: ast.AST) -> bool:
    """Detect ``hmac.new(...).hexdigest()`` as an AST expression."""
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if not isinstance(func, ast.Attribute):
        return False
    if func.attr != "hexdigest":
        return False
    # ``.hexdigest()`` target is the inner ``hmac.new(...)`` call.
    inner = func.value
    if not isinstance(inner, ast.Call):
        return False
    inner_func = inner.func
    if isinstance(inner_func, ast.Attribute) and inner_func.attr == "new":
        if isinstance(inner_func.value, ast.Name) and inner_func.value.id == "hmac":
            return True
    return False


def test_no_naive_hmac_hexdigest_comparison():
    failures: list[str] = []
    for py_file in CYRENZA_DIR.rglob("*.py"):
        src = py_file.read_text()
        tree = ast.parse(src)
        src_lines = src.splitlines()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Compare):
                continue
            # Look at the left operand and any comparator for the pattern.
            operands = [node.left] + list(node.comparators)
            if not any(_is_hmac_hexdigest_call(op) for op in operands):
                continue
            # Check for exemption marker on this or the previous line.
            exempted = False
            for line_idx in (node.lineno - 1, node.lineno - 2):
                if 0 <= line_idx < len(src_lines):
                    if EXEMPT_MARKER.search(src_lines[line_idx]):
                        exempted = True
                        break
            if exempted:
                continue
            failures.append(
                f"{py_file.relative_to(REPO_ROOT)}:{node.lineno} "
                "compares an ``hmac.new(...).hexdigest()`` value using "
                "``==``/``!=``. Replace with hmac.compare_digest(...) "
                "to avoid leaking the signature via timing."
            )
    assert not failures, "Naive HMAC comparison gate failed:\n" + "\n".join(failures)
