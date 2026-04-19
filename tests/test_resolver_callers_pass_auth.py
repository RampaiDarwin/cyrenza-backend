"""PR2.B1 CI gate — every ``resolve_folder_to_file_ids`` call passes auth.

The resolver applies ACL via :func:`apply_vault_acl` only if the caller
threads an ``auth`` argument through. Passing ``auth=None`` or omitting
it means restricted / confidential files leak into the returned ID
list — exactly the audit's #5 finding.

This gate AST-walks the repo for every call to
``resolve_folder_to_file_ids`` and asserts an ``auth=`` keyword is
present. The function signature already enforces ``auth`` as a
required keyword argument, so any miss raises ``TypeError`` at runtime
— but a static gate makes the contract visible at review time and
catches dynamic-call patterns that would otherwise slip past.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CYRENZA_DIR = REPO_ROOT / "cyrenza"
EXEMPT_MARKER = re.compile(r"#\s*resolver-auth-exempt:")


def test_every_resolver_call_passes_auth():
    failures: list[str] = []
    for py_file in CYRENZA_DIR.rglob("*.py"):
        # Skip the resolver itself — its signature defines the
        # contract, no caller-shape check applies.
        if py_file.name == "resolver.py":
            continue
        src = py_file.read_text()
        if "resolve_folder_to_file_ids" not in src:
            continue
        tree = ast.parse(src)
        src_lines = src.splitlines()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = None
            if isinstance(func, ast.Name):
                name = func.id
            elif isinstance(func, ast.Attribute):
                name = func.attr
            if name != "resolve_folder_to_file_ids":
                continue
            # Check for explicit auth= kwarg.
            has_auth_kw = any(kw.arg == "auth" for kw in node.keywords)
            if has_auth_kw:
                continue
            # Allow exemption marker on the call line or one above.
            exempted = False
            for line_idx in (node.lineno - 1, node.lineno - 2):
                if 0 <= line_idx < len(src_lines):
                    if EXEMPT_MARKER.search(src_lines[line_idx]):
                        exempted = True
                        break
            if exempted:
                continue
            failures.append(
                f"{py_file.relative_to(REPO_ROOT)}:{node.lineno} calls "
                "resolve_folder_to_file_ids without an auth= kwarg. Pass "
                "the AuthContext / ToolContext, or add a "
                "`# resolver-auth-exempt: <reason>` comment if the "
                "caller intentionally bypasses ACL."
            )
    assert not failures, "Resolver-auth gate failed:\n" + "\n".join(failures)
