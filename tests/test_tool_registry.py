"""Cyrenza exposes a small authoritative CRE capability surface."""

from unittest.mock import AsyncMock

import pytest

from cyrenza.tools.base import BaseTool, ToolContext, ToolResult
from cyrenza.tools.registry import ToolRegistry, init_tool_registry

EXPECTED_TOOL_NAMES = [
    "deal_context",
    "vault_evidence",
    "tabular",
    "transaction_analysis",
    "decision_material",
    "professional_production",
    "firm_intelligence",
    "market_data",
    "request_user_action",
]


def test_registry_is_exactly_the_authoritative_domain_surface() -> None:
    registry = init_tool_registry()
    assert [tool.name for tool in registry.list_all()] == EXPECTED_TOOL_NAMES


def test_every_registered_tool_has_an_anthropic_schema() -> None:
    registry = init_tool_registry()
    schemas = registry.get_anthropic_tools(EXPECTED_TOOL_NAMES)
    assert [schema["name"] for schema in schemas] == EXPECTED_TOOL_NAMES
    for schema in schemas:
        assert schema["description"]
        assert schema["input_schema"]["type"] == "object"


def test_unknown_tool_is_not_returned() -> None:
    registry = init_tool_registry()
    assert registry.get("generic_workflow") is None
    assert registry.get_anthropic_tools(["generic_workflow"]) == []


def test_registry_can_register_one_domain_tool() -> None:
    registry = ToolRegistry()
    tool = init_tool_registry().get("deal_context")
    assert tool is not None
    registry.register(tool)
    assert registry.get("deal_context") is tool


@pytest.mark.asyncio
async def test_registry_threads_exact_instruction_files_into_tool_context() -> None:
    """Home attachments reach Tabular as evidence, without creating a Deal."""

    class CaptureContextTool(BaseTool):
        @property
        def name(self) -> str:
            return "capture_context"

        @property
        def description(self) -> str:
            return "Capture the exact instruction context for a contract test."

        @property
        def parameters(self) -> dict:
            return {"type": "object", "properties": {}, "additionalProperties": False}

        async def execute(self, args: dict, ctx: ToolContext) -> ToolResult:
            return ToolResult.success({"vault_file_ids": list(ctx.vault_file_ids),
                                       "user_instruction": ctx.user_instruction})

    registry = ToolRegistry()
    registry.register(CaptureContextTool())
    result = await registry.execute(
        "capture_context",
        {},
        tenant_id="tenant-1",
        user_id="user-1",
        workspace_id="workspace-1",
        db=AsyncMock(),
        redis=AsyncMock(),
        vault_file_ids=["file-a", "file-b", "file-a"],
        user_instruction="Compare the supplied proposals.",
        enforce_authorization=False,
    )

    assert result.is_error is False
    assert result.data == {"vault_file_ids": ["file-a", "file-b"],
                           "user_instruction": "Compare the supplied proposals."}
