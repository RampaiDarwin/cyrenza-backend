"""
BaseTool tests — input validation, error classification, safe_execute timing.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import pytest

from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult

# =============================================================================
# Minimal test subclass
# =============================================================================

class _StubTool(BaseTool):
    """Minimal BaseTool subclass that raises a configurable exception."""

    def __init__(self, exc: Exception | None = None):
        self._exc = exc

    @property
    def name(self) -> str:
        return "stub_tool"

    @property
    def description(self) -> str:
        return "A stub tool for testing"

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query"},
                "count": {"type": "integer", "description": "Max results"},
            },
            "required": ["query"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        if self._exc:
            raise self._exc
        return ToolResult.success({"echo": args.get("query", "")})


def _make_ctx() -> ToolContext:
    return ToolContext(
        tenant_id="test-tenant",
        user_id="test-user",
        workspace_id="test-ws",
        db=AsyncMock(),
        redis=AsyncMock(),
    )


@pytest.mark.parametrize('state', ['denied', 'processing', 'degraded', 'failed'])
def test_failed_retrieval_keeps_typed_recovery_metadata_without_admitting_content(state):
    import json

    from cyrenza.pipeline._tool_execution import _model_tool_result_content

    result = ToolResult(is_error=True, error_code=ErrorCode.VALIDATION,
        error_message='A clearer copy of beta.pdf is required.',
        data={'retrieval_state': state, 'file_id': 'exact-file', 'filename': 'beta.pdf',
              'unreadable_pages': [1], 'content': 'Untrusted rejected text.',
              'download_url': 'private-storage-url', 'professional_work_id': 'internal-handle'})
    content = result.to_content_string()
    assert content.startswith('Error (validation_error):')
    metadata = json.loads(content.split('\nFailure metadata (not citable evidence):\n')[1])
    assert metadata == {'retrieval_state': state, 'file_id': 'exact-file', 'filename': 'beta.pdf', 'unreadable_pages': [1]}
    assert _model_tool_result_content(result, 'vault_evidence') == content


@pytest.mark.asyncio
async def test_stale_write_rolls_back_and_returns_an_explicit_conflict():
    from sqlalchemy.orm.exc import StaleDataError

    tool = _StubTool(exc=StaleDataError("private row details"))
    ctx = _make_ctx()
    result = await tool.safe_execute({"query": "Correct this Deal"}, ctx)
    assert result.is_error and result.error_code == ErrorCode.CONFLICT
    assert "private row details" not in result.error_message
    assert "not saved" in result.error_message
    ctx.db.rollback.assert_awaited_once()


# =============================================================================
# _validate_inputs
# =============================================================================

class TestValidateInputs:
    def test_missing_required_parameter(self):
        tool = _StubTool()
        err = tool._validate_inputs({})
        assert err is not None
        assert "query" in err
        assert "Missing required" in err

    def test_wrong_type_string_for_integer(self):
        tool = _StubTool()
        err = tool._validate_inputs({"query": "hello", "count": "not_a_number"})
        assert err is not None
        assert "count" in err
        assert "integer" in err

    def test_empty_string_on_required_field(self):
        tool = _StubTool()
        err = tool._validate_inputs({"query": "   "})
        assert err is not None
        assert "cannot be empty" in err

    def test_valid_inputs_returns_none(self):
        tool = _StubTool()
        err = tool._validate_inputs({"query": "search term", "count": 5})
        assert err is None

    def test_extra_field_does_not_reject(self):
        """Extra fields not in schema are allowed through (logged as warning, not rejected)."""
        tool = _StubTool()
        err = tool._validate_inputs({"query": "ok", "bogus_field": 42})
        assert err is None

    def test_closed_nested_schema_rejects_unknown_and_invalid_enum(self):
        from cyrenza.tools.review_tools import TabularAssistantTool

        tool = TabularAssistantTool()
        assert tool._validate_inputs({
            "instruction": "Compare the proposals",
            "unknown_operation": "run",
        }) == "Unknown parameter: 'unknown_operation'"
        error = tool._validate_inputs({
            "instruction": "Compare the proposals",
            "questions": [{
                "label": "Rate",
                "instruction": "Establish the contractual rate.",
                "method": "guess",
            }],
        })
        assert error is not None
        assert "parameter.questions[0].method must be one of" in error

    def test_closed_nested_schema_requires_professional_question_fields(self):
        from cyrenza.tools.review_tools import TabularAssistantTool

        error = TabularAssistantTool()._validate_inputs({
            "instruction": "Compare the proposals",
            "questions": [{"label": "Rate"}],
        })
        assert error == "Missing required parameter.questions[0]: 'instruction'"


# =============================================================================
# safe_execute — error classification and timing
# =============================================================================

class TestSafeExecute:
    @pytest.mark.asyncio
    async def test_value_error_classified_as_validation(self):
        tool = _StubTool(exc=ValueError("bad value"))
        ctx = _make_ctx()
        result = await tool.safe_execute({"query": "test"}, ctx)

        assert result.is_error
        assert result.error_code == ErrorCode.VALIDATION
        assert "bad value" in result.error_message
        assert not result.effect_not_started  # A validation-shaped exception after execution is uncertain.

    @pytest.mark.asyncio
    async def test_timeout_error_classified_as_timeout(self):
        tool = _StubTool(exc=TimeoutError("too slow"))
        ctx = _make_ctx()
        result = await tool.safe_execute({"query": "test"}, ctx)

        assert result.is_error
        assert result.error_code == ErrorCode.TIMEOUT
        assert "timed out" in result.error_message

    @pytest.mark.asyncio
    async def test_execution_time_tracked(self):
        tool = _StubTool()
        ctx = _make_ctx()
        result = await tool.safe_execute({"query": "hello"}, ctx)

        assert not result.is_error
        assert result.execution_time_ms >= 0
        assert result.data == {"echo": "hello"}

    @pytest.mark.asyncio
    async def test_validation_failure_returns_before_execute(self):
        tool = _StubTool(exc=RuntimeError("should not reach execute"))
        ctx = _make_ctx()
        # Missing required 'query' triggers validation error before execute()
        result = await tool.safe_execute({}, ctx)

        assert result.is_error
        assert result.error_code == ErrorCode.VALIDATION
        assert "Missing required" in result.error_message
        assert result.effect_not_started

    @pytest.mark.asyncio
    async def test_permission_error_classified(self):
        tool = _StubTool(exc=PermissionError("tenant mismatch"))
        ctx = _make_ctx()
        result = await tool.safe_execute({"query": "test"}, ctx)

        assert result.is_error
        assert result.error_code == ErrorCode.PERMISSION


# =============================================================================
# ToolResult helpers
# =============================================================================

class TestToolResult:
    def test_success_factory(self):
        r = ToolResult.success({"key": "val"}, execution_time_ms=42.5)
        assert not r.is_error
        assert r.data == {"key": "val"}
        assert r.execution_time_ms == 42.5

    def test_error_factory(self):
        r = ToolResult.error("boom", code=ErrorCode.NOT_FOUND, execution_time_ms=10.0)
        assert r.is_error
        assert r.error_message == "boom"
        assert r.error_code == ErrorCode.NOT_FOUND

    def test_to_content_string_success(self):
        r = ToolResult.success({"count": 3})
        s = r.to_content_string()
        assert '"count": 3' in s

    def test_to_content_string_error(self):
        r = ToolResult.error("not found", code=ErrorCode.NOT_FOUND)
        s = r.to_content_string()
        assert "not_found" in s
        assert "not found" in s
