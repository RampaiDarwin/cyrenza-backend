"""PR3.D2 — OTel tool spans close on every exit path.

Pre-fix, the OTel span for tool execution in pipeline/stream.py was
opened with ``_tracer.start_span(...)`` and closed via a bare
``_tool_span.end()`` AFTER the tool returned. If the tool raised or
the task got cancelled, the span never closed and silently leaked.

The fix wraps tool execution in ``except BaseException: ... raise``
that closes the span (with ``tool.success=False``) before
re-raising, plus the existing happy-path close — guarded by
``_tool_span_closed`` so the span ends exactly once.

This test file pins the source-level structure of the guard
because the actual tool execution path in stream.py is deeply
nested in ``run_pipeline`` and a behaviour test would require
dozens of mocks. AST-level pinning catches regressions where
someone removes the except branch or the idempotency flag.
"""

from __future__ import annotations

import ast
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
# PR-S1 — the tool-execution block (and with it the OTel span
# lifecycle) moved from stream.py into _tool_execution.py.
TOOL_EXECUTION = REPO_ROOT / "cyrenza" / "pipeline" / "_tool_execution.py"


def test_tool_span_has_idempotency_flag():
    """``_tool_span_closed = False`` must initialise alongside
    every ``_tool_span = tracer.start_span(...)``. Without the
    flag, the close-in-except branch runs even after the happy-path
    close already ran (or vice versa) and the span ends twice."""
    src = TOOL_EXECUTION.read_text()
    assert "tracer.start_span" in src
    assert "_tool_span_closed = False" in src


def test_tool_execution_has_except_branch_that_closes_span():
    """The agentic-loop block that wraps ``tool_registry.execute``
    must include an ``except BaseException`` branch that:
      * Calls ``_tool_span.end()``
      * Sets ``_tool_span_closed = True``
      * Re-raises so the caller still sees the failure.
    """
    src = TOOL_EXECUTION.read_text()
    tree = ast.parse(src)
    found_pattern = False
    for node in ast.walk(tree):
        if not isinstance(node, ast.Try):
            continue
        # STALE (2026-07): the "race the tool task against the progress
        # queue" refactor moved the tool call into a preceding
        # ``_exec_task = asyncio.create_task(tool_registry.execute(...))``
        # statement; the try/except that owns the span lifecycle now awaits
        # ``_exec_task`` rather than containing the literal
        # ``tool_registry.execute`` text. Match on the try-block that awaits
        # ``_exec_task`` (the task running the tool) instead — the guarantee
        # under test (except BaseException closes the span exactly once and
        # re-raises) is unchanged.
        body_src = ast.unparse(node)
        if "_exec_task" not in body_src:
            continue
        # Walk handlers for an except BaseException that ends the span
        for handler in node.handlers:
            handler_src = ast.unparse(handler)
            if (
                "BaseException" in handler_src
                and "_tool_span.end" in handler_src
                and "_tool_span_closed = True" in handler_src
                and "raise" in handler_src
            ):
                found_pattern = True
                break
        if found_pattern:
            break
    assert found_pattern, (
        "_tool_execution.py must wrap the tool-exec task (which runs "
        "tool_registry.execute) in a try/except BaseException that closes "
        "_tool_span and re-raises. The guard ensures spans close on the "
        "cancellation / exception path."
    )


def test_happy_path_close_is_idempotent_against_exception_close():
    """The happy-path close (``_tool_span.set_attribute(tool.success, ...)``)
    must guard on ``not _tool_span_closed`` so it doesn't double-end
    after the except branch ran."""
    src = TOOL_EXECUTION.read_text()
    assert "if _tool_span and not _tool_span_closed:" in src
