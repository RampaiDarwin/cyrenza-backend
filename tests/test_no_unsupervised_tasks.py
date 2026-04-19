"""PR3.D1 CI gate — no unsupervised fire-and-forget tasks.

Every background task should go through
:func:`cyrenza.observability.task_manager.spawn`. Bare
``asyncio.create_task(...)`` and ``loop.create_task(...)`` calls
silently swallow exceptions: if the task body crashes, nobody finds
out, the failure doesn't tick
``cyrenza_background_task_failed_total``, and ops debug from logs that
look fine.

This gate AST-walks the repo and fails on every bare ``create_task``
call. To allowlist a legitimate non-fire-and-forget pattern (e.g.
``asyncio.create_task(coro)`` whose result is awaited via
``asyncio.gather`` or held in a manager-internal var), add a
``# noqa: supervised — <reason>`` marker on the same line or the line
above.

The task_manager module itself is exempt — it owns the canonical
``asyncio.create_task`` call inside ``TaskManager.spawn``.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CYRENZA_DIR = REPO_ROOT / "cyrenza"
EXEMPT_MARKER = re.compile(r"#\s*noqa:\s*supervised")
TASK_MANAGER_FILE = CYRENZA_DIR / "observability" / "task_manager.py"


def _is_create_task_call(node: ast.AST) -> bool:
    """Detect ``X.create_task(...)`` calls — captures both
    ``asyncio.create_task`` and ``loop.create_task`` shapes."""
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if isinstance(func, ast.Attribute) and func.attr == "create_task":
        return True
    return False


def test_no_bare_create_task_outside_task_manager():
    failures: list[str] = []
    for py_file in CYRENZA_DIR.rglob("*.py"):
        if py_file.resolve() == TASK_MANAGER_FILE.resolve():
            continue
        src = py_file.read_text()
        if "create_task" not in src:
            continue
        tree = ast.parse(src)
        src_lines = src.splitlines()
        for node in ast.walk(tree):
            if not _is_create_task_call(node):
                continue
            # Allow exemption marker on the call line or the line above.
            exempted = False
            for line_idx in (node.lineno - 1, node.lineno - 2):
                if 0 <= line_idx < len(src_lines):
                    if EXEMPT_MARKER.search(src_lines[line_idx]):
                        exempted = True
                        break
            if exempted:
                continue
            failures.append(
                f"{py_file.relative_to(REPO_ROOT)}:{node.lineno} uses "
                "a bare create_task — replace with "
                "cyrenza.observability.task_manager.spawn() so failures "
                "tick cyrenza_background_task_failed_total. If this is a "
                "result-awaited or gather-managed task, add a "
                "`# noqa: supervised — <reason>` marker."
            )
    assert not failures, "Unsupervised-task gate failed:\n" + "\n".join(failures)
