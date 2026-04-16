"""
Error classification and input validation tests.
Verifies that BaseTool.safe_execute() maps exceptions to the correct
ErrorCode and that _validate_inputs catches malformed arguments.
"""

from __future__ import annotations

import pytest
from unittest.mock import AsyncMock
from typing import Any

from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult


# ---------------------------------------------------------------------------
# Stub tool that raises a configurable exception
# ---------------------------------------------------------------------------


class _RaisingTool(BaseTool):
    """Test-only tool that raises a given exception on execute()."""

    def __init__(self, exc: Exception | None = None):
        self._exc = exc

    @property
    def name(self) -> str:
        return "raising_tool"

    @property
    def description(self) -> str:
        return "Raises a configured exception for testing error classification."

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Required param"},
                "count": {"type": "integer", "description": "Optional int"},
            },
            "required": ["query"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        if self._exc:
            raise self._exc
        return ToolResult.success({"echo": args.get("query", "")})


def _make_ctx() -> ToolContext:
    return ToolContext(
        tenant_id="t-1",
        workspace_id="ws-1",
        user_id="u-1",
        conversation_id="conv-1",
        db=AsyncMock(),
        redis=AsyncMock(),
    )


# ---------------------------------------------------------------------------
# Error classification
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestToolErrorClassification:
    """safe_execute() maps known exceptions to correct ErrorCode."""

    async def test_timeout_error(self):
        tool = _RaisingTool(exc=TimeoutError("LLM call timed out"))
        result = await tool.safe_execute({"query": "test"}, _make_ctx())
        assert result.is_error
        assert result.error_code == ErrorCode.TIMEOUT

    async def test_value_error_classified_as_validation(self):
        tool = _RaisingTool(exc=ValueError("bad value"))
        result = await tool.safe_execute({"query": "test"}, _make_ctx())
        assert result.is_error
        assert result.error_code == ErrorCode.VALIDATION

    async def test_permission_error(self):
        tool = _RaisingTool(exc=PermissionError("access denied"))
        result = await tool.safe_execute({"query": "test"}, _make_ctx())
        assert result.is_error
        assert result.error_code == ErrorCode.PERMISSION


# ---------------------------------------------------------------------------
# Input validation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestInputValidation:
    """_validate_inputs catches malformed arguments before execute() runs."""

    async def test_missing_required_param(self):
        tool = _RaisingTool(exc=RuntimeError("should not reach execute"))
        result = await tool.safe_execute({}, _make_ctx())
        assert result.is_error
        assert result.error_code == ErrorCode.VALIDATION
        assert "query" in result.error_message.lower()

    async def test_wrong_type_param(self):
        tool = _RaisingTool(exc=RuntimeError("should not reach execute"))
        result = await tool.safe_execute(
            {"query": "ok", "count": "not_a_number"}, _make_ctx()
        )
        assert result.is_error
        assert result.error_code == ErrorCode.VALIDATION
        assert "count" in result.error_message.lower()

    async def test_empty_string_required(self):
        tool = _RaisingTool(exc=RuntimeError("should not reach execute"))
        result = await tool.safe_execute({"query": ""}, _make_ctx())
        assert result.is_error
        assert result.error_code == ErrorCode.VALIDATION
