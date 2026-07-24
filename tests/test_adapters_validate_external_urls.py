"""PR1.A3 CI gate — output adapters must validate user-supplied URLs.

Adapters under ``cyrenza/adapters/`` push artifacts to external systems
based on a ``destination_config`` dict supplied by the user (or by a
workflow). When that config carries a URL (Slack incoming webhook,
generic HTTPS push, etc.), the adapter MUST validate it via
:func:`cyrenza.security.validators.validate_external_url` before
issuing the HTTP request — otherwise the adapter becomes an SSRF
oracle into the Cyrenza network.

This gate AST-walks every adapter module, finds functions that issue
``httpx`` requests against a URL derived from a parameter or
``destination_config``, and asserts that ``validate_external_url`` was
called somewhere in the same function body.

Adapters whose URL is constant (e.g. Google Sheets always hits
``sheets.googleapis.com``) are exempt — their URL doesn't come from
user input. Mark such functions with a
``# adapter-ssrf-exempt: <reason>`` comment immediately above the
function definition.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ADAPTERS_DIR = REPO_ROOT / "cyrenza" / "adapters"
EXEMPT_MARKER = re.compile(r"#\s*adapter-ssrf-exempt:")

_USER_URL_NAMES = {"webhook_url", "url", "endpoint_url", "callback_url", "destination_url"}
_HTTP_METHODS = {"post", "put", "patch", "delete", "get", "request"}


def _is_user_supplied_url_call(call: ast.Call) -> bool:
    """Heuristic: an httpx ``client.post(url, ...)`` (or similar) where
    the URL argument is a plain Name lookup whose identifier suggests
    user-controlled input."""
    func = call.func
    if not isinstance(func, ast.Attribute):
        return False
    if func.attr not in _HTTP_METHODS:
        return False
    if not call.args:
        # Could be url= keyword
        for kw in call.keywords:
            if kw.arg == "url" and isinstance(kw.value, ast.Name):
                return kw.value.id in _USER_URL_NAMES
        return False
    first = call.args[0]
    if isinstance(first, ast.Name):
        return first.id in _USER_URL_NAMES
    return False


def _function_calls_validator(func_node: ast.AsyncFunctionDef | ast.FunctionDef) -> bool:
    for sub in ast.walk(func_node):
        if isinstance(sub, ast.Call):
            target = sub.func
            if isinstance(target, ast.Name) and target.id == "validate_external_url":
                return True
            if isinstance(target, ast.Attribute) and target.attr == "validate_external_url":
                return True
    return False


def _function_is_exempt(src_lines: list[str], node: ast.AsyncFunctionDef | ast.FunctionDef) -> bool:
    earliest = node.lineno
    for deco in node.decorator_list:
        if deco.lineno < earliest:
            earliest = deco.lineno
    for offset in (1, 2, 3):
        idx = earliest - offset - 1
        if idx < 0:
            break
        if EXEMPT_MARKER.search(src_lines[idx]):
            return True
    return False


def test_every_adapter_validates_user_supplied_urls():
    failures: list[str] = []
    for py_file in ADAPTERS_DIR.rglob("*.py"):
        if py_file.name in {"base.py", "registry.py", "__init__.py"}:
            continue
        src = py_file.read_text()
        tree = ast.parse(src)
        src_lines = src.splitlines()
        for node in ast.walk(tree):
            if not isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)):
                continue
            # Find any user-URL HTTP call inside this function body.
            has_user_url_call = False
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call) and _is_user_supplied_url_call(sub):
                    has_user_url_call = True
                    break
            if not has_user_url_call:
                continue
            if _function_is_exempt(src_lines, node):
                continue
            if not _function_calls_validator(node):
                failures.append(
                    f"{py_file.relative_to(REPO_ROOT)}::{node.name} "
                    f"(line {node.lineno}) issues an HTTP request against "
                    "a user-supplied URL but never calls "
                    "validate_external_url(...). Add the validator call "
                    "before the request, or add a "
                    "`# adapter-ssrf-exempt: <reason>` marker if the URL "
                    "is genuinely constant."
                )
    assert not failures, "Adapter SSRF gate failed:\n" + "\n".join(failures)
