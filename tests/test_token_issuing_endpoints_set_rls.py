"""PR1.A1 CI gate — token-issuing endpoints must set RLS context.

Every router function that returns ``TokenResponse`` (login, signup,
refresh, accept-invite, plus any future token-mint endpoint) must call
:func:`cyrenza.db.set_current_tenant` somewhere in its body. Without
that call, the SQLAlchemy session inherits whatever ``ContextVar`` value
the previous request left, or ``None`` — both of which can leak rows
across tenants under PostgreSQL Row-Level Security.

This is a presence check, not an ordering check. The audit's #1 finding
(refresh endpoint never set tenant context at all) would have been
caught by either; ordering errors are vanishingly rare and would be
caught by behaviour tests in ``test_auth_refresh_tenant_binding.py``.

Adding a new token-mint endpoint? Either call ``set_current_tenant(...)``
inside it, or add a ``# token-issuing-rls-exempt: <reason>`` comment
adjacent to the function definition.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ROUTERS_DIR = REPO_ROOT / "cyrenza" / "routers"
EXEMPT_MARKER = re.compile(r"#\s*token-issuing-rls-exempt:")


def _function_returns_token_response(node: ast.AsyncFunctionDef | ast.FunctionDef) -> bool:
    """Return True if the function is a router that mints a TokenResponse.

    Detected via either the ``response_model=TokenResponse`` decorator
    keyword or a literal ``-> TokenResponse`` return annotation.
    """
    for deco in node.decorator_list:
        if isinstance(deco, ast.Call):
            for kw in deco.keywords:
                if kw.arg == "response_model" and isinstance(kw.value, ast.Name):
                    if kw.value.id == "TokenResponse":
                        return True
    if node.returns and isinstance(node.returns, ast.Name) and node.returns.id == "TokenResponse":
        return True
    return False


def _function_calls_set_current_tenant(node: ast.AsyncFunctionDef | ast.FunctionDef) -> bool:
    """Return True if the function body calls ``set_current_tenant(...)``."""
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call):
            func = sub.func
            if isinstance(func, ast.Name) and func.id == "set_current_tenant":
                return True
            if isinstance(func, ast.Attribute) and func.attr == "set_current_tenant":
                return True
    return False


def _function_is_exempt(src_lines: list[str], node: ast.AsyncFunctionDef | ast.FunctionDef) -> bool:
    """Look for ``# token-issuing-rls-exempt: <reason>`` on the line
    above the function (or above any of its decorators)."""
    # Earliest line of decorators or function def.
    earliest = node.lineno
    for deco in node.decorator_list:
        if deco.lineno < earliest:
            earliest = deco.lineno
    # Check the few lines immediately above for the exemption marker.
    for offset in (1, 2, 3):
        idx = earliest - offset - 1  # 1-indexed → 0-indexed, then look up
        if idx < 0:
            break
        if EXEMPT_MARKER.search(src_lines[idx]):
            return True
    return False


def _collect_token_issuing_endpoints() -> list[tuple[Path, ast.AsyncFunctionDef | ast.FunctionDef]]:
    found: list[tuple[Path, ast.AsyncFunctionDef | ast.FunctionDef]] = []
    for py_file in ROUTERS_DIR.rglob("*.py"):
        src = py_file.read_text()
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)):
                if _function_returns_token_response(node):
                    found.append((py_file, node))
    return found


def test_at_least_one_token_issuing_endpoint_exists():
    """Sanity: this gate would silently pass if it found zero
    endpoints. Make sure auth.py contributes at least three (login,
    signup, refresh)."""
    endpoints = _collect_token_issuing_endpoints()
    assert len(endpoints) >= 3, (
        f"Expected ≥3 TokenResponse-returning endpoints, found {len(endpoints)}. "
        "Did the discovery query break?"
    )


def test_every_token_issuing_endpoint_sets_tenant_context():
    """Every TokenResponse-returning endpoint must call
    ``set_current_tenant(...)`` in its body (or carry an exemption
    comment). This catches the audit's #1 finding."""
    failures: list[str] = []
    for py_file, node in _collect_token_issuing_endpoints():
        src_lines = py_file.read_text().splitlines()
        if _function_is_exempt(src_lines, node):
            continue
        if not _function_calls_set_current_tenant(node):
            failures.append(
                f"{py_file.relative_to(REPO_ROOT)}::{node.name} (line {node.lineno}) "
                "returns TokenResponse but never calls set_current_tenant(...). "
                "Add the call before any session.* operation, or add a "
                "`# token-issuing-rls-exempt: <reason>` marker above the function."
            )
    assert not failures, "RLS gate failed:\n" + "\n".join(failures)
