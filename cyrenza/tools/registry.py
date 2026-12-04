"""
Tool registry — register, lookup, execute.
"""

from __future__ import annotations

from typing import Any

import structlog
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult

logger = structlog.get_logger(__name__)


class ToolSchemaError(ValueError):
    """Raised at registry init when a tool's ``to_anthropic_tool()``
    returns a structurally invalid schema. The registry refuses to
    register the tool so boot fails loudly rather than shipping a
    malformed schema to the Claude API."""


def _validate_anthropic_tool_schema(tool: BaseTool) -> None:
    """Structural check on the output of ``BaseTool.to_anthropic_tool``.

    Not a full JSON-Schema validator (no ``jsonschema`` dep) — just
    the shape the Anthropic Messages API requires: a dict with
    ``name`` (str), ``description`` (str), ``input_schema`` (dict of
    type ``object`` with optional ``properties`` + ``required``).

    Catches the common authoring mistakes:
      * forgetting to override ``to_anthropic_tool``
      * returning ``None`` or a non-dict
      * mistyping ``input_schema`` → ``inputSchema`` / ``schema``
      * ``properties`` as a list instead of a dict
      * ``required`` as a dict instead of a list
    """
    try:
        schema = tool.to_anthropic_tool()
    # rationale: tool authors may raise arbitrary errors from to_anthropic_tool(); we wrap into ToolSchemaError so registry boot fails with a typed signal naming the offending tool
    except Exception as e:
        raise ToolSchemaError(f"{type(tool).__name__}.to_anthropic_tool() raised: {e}") from e

    if not isinstance(schema, dict):
        raise ToolSchemaError(
            f"{type(tool).__name__}.to_anthropic_tool() must return a dict, got {type(schema).__name__}"
        )

    for field, expected_type in (("name", str), ("description", str)):
        value = schema.get(field)
        if not isinstance(value, expected_type) or not value:
            raise ToolSchemaError(
                f"{type(tool).__name__}.to_anthropic_tool() must set a "
                f"non-empty {expected_type.__name__} for '{field}', "
                f"got {value!r}"
            )

    input_schema = schema.get("input_schema")
    if not isinstance(input_schema, dict):
        raise ToolSchemaError(
            f"{type(tool).__name__}.to_anthropic_tool() must set "
            f"'input_schema' to a dict, got {type(input_schema).__name__}"
        )
    if input_schema.get("type") != "object":
        raise ToolSchemaError(
            f"{type(tool).__name__} 'input_schema.type' must be 'object', got {input_schema.get('type')!r}"
        )
    unsupported = {"oneOf", "allOf", "anyOf"} & input_schema.keys()
    if unsupported:
        raise ToolSchemaError(
            f"{type(tool).__name__} input_schema cannot use top-level {', '.join(sorted(unsupported))}; "
            "providers reject these alternatives before any Assistant work can run."
        )
    if "properties" in input_schema and not isinstance(input_schema["properties"], dict):
        raise ToolSchemaError(f"{type(tool).__name__} 'input_schema.properties' must be a dict")
    if "required" in input_schema and not isinstance(input_schema["required"], list):
        raise ToolSchemaError(f"{type(tool).__name__} 'input_schema.required' must be a list")


class ToolRegistry:
    """Registry of all available tools."""

    def __init__(self) -> None:
        self._tools: dict[str, BaseTool] = {}

    def is_user_visible(self, tool_name: str) -> bool:
        """Return True if ``tool_name`` should surface as a user-facing
        chip on the SSE stream. Unknown names fail closed: removed or
        hallucinated plumbing must never appear as a product action.

        Used by the streaming layer (``_tool_execution.py`` + ``stream.py``)
        to suppress removed or internal mechanism names. Internal services
        execute only behind one of the eleven domain actions.
        """
        tool = self._tools.get(tool_name)
        if tool is None:
            return False
        return bool(getattr(tool, "user_visible", True))

    def register(self, tool: BaseTool) -> None:
        _validate_anthropic_tool_schema(tool)
        self._tools[tool.name] = tool

    def get(self, tool_id: str) -> BaseTool | None:
        return self._tools.get(tool_id)

    def list_all(self) -> list[BaseTool]:
        return list(self._tools.values())

    async def execute(
        self,
        tool_id: str,
        args: dict[str, Any],
        tenant_id: str,
        user_id: str,
        workspace_id: str,
        db: AsyncSession,
        redis: Redis,
        conversation_id: str | None = None,
        collection_id: str | None = None,
        message_id: str | None = None,
        deal_id: str | None = None,
        professional_work_id: str | None = None,
        vault_file_ids: list[str] | tuple[str, ...] | None = None,
        active_surface: str | None = None,
        active_component_id: str | None = None,
        active_selection: dict[str, Any] | None = None,
        user_instruction: str = "",
        accumulated_text: str = "",
        agent_prompt: str = "",
        agent_name: str = "",
        agent_industry: str = "",
        artifact_template_id: str | None = None,
        tool_results_this_turn: dict | None = None,
        progress_queue: Any = None,
        tool_use_id: str | None = None,
        tenant_role: str = "user",
        principal_type: str = "human",
        auth_scopes: list[str] | tuple[str, ...] | None = None,
        workspace_role: str | None = None,
        enforce_authorization: bool = True,
    ) -> ToolResult:
        """Execute a tool by ID with context.

        `tool_results_this_turn` (T12.P1) is the turn-level log of
        compact tool-result projections populated by the agentic
        loop (cyrenza.pipeline.stream). It lets downstream tools
        look up prior tool calls by stable id — create_artifact
        reads web_search results by url_hash to enrich
        ArtifactProvenanceRow.provenance_detail with titles + URLs
        that would otherwise be lost at marker parse time. When
        None, the tool sees an empty dict and the lookup is a miss.
        """
        tool = self._tools.get(tool_id)
        if not tool:
            return ToolResult.error(f"Unknown tool: {tool_id}", code=ErrorCode.NOT_FOUND)

        ctx = ToolContext(
            tenant_id=tenant_id,
            user_id=user_id,
            workspace_id=workspace_id,
            db=db,
            redis=redis,
            tenant_role=tenant_role,
            principal_type=principal_type,
            auth_scopes=tuple(auth_scopes or ()),
            workspace_role=workspace_role,
            enforce_authorization=enforce_authorization,
            conversation_id=conversation_id,
            collection_id=collection_id,
            message_id=message_id,
            deal_id=deal_id,
            professional_work_id=professional_work_id,
            vault_file_ids=tuple(dict.fromkeys(vault_file_ids or ())),
            active_surface=active_surface,
            active_component_id=active_component_id,
            active_selection=active_selection,
            user_instruction=user_instruction,
            accumulated_text=accumulated_text,
            agent_prompt=agent_prompt,
            agent_name=agent_name,
            agent_industry=agent_industry,
            artifact_template_id=artifact_template_id,
            tool_results_this_turn=tool_results_this_turn or {},
            progress_queue=progress_queue,
            _tool_use_id=tool_use_id,
            _tool_name_hint=tool_id,
        )
        from cyrenza.observability.tracing import span as _span

        with _span(
            "tool.execute",
            {
                "cyrenza.tool_name": tool_id,
                "cyrenza.tenant_id": tenant_id,
                "cyrenza.workspace_id": workspace_id,
            },
        ):
            return await tool.safe_execute(args, ctx)

    def get_anthropic_tools(self, tool_ids: list[str]) -> list[dict[str, Any]]:
        """Get Anthropic API tool definitions for the given tool IDs."""
        tools = []
        for tid in tool_ids:
            tool = self._tools.get(tid)
            if tool:
                tools.append(tool.to_anthropic_tool())
        return tools


# Module-level singleton
_registry: ToolRegistry | None = None


def init_tool_registry() -> ToolRegistry:
    """Initialize and register all built-in tools."""
    global _registry

    from cyrenza.tools.deal_context import DealContextTool
    from cyrenza.tools.decision_material import DecisionMaterialTool
    from cyrenza.tools.dialogue_tools import RequestUserActionTool
    from cyrenza.tools.firm_intelligence import FirmIntelligenceTool
    from cyrenza.tools.market_data import MarketDataTool
    from cyrenza.tools.professional_production import ProfessionalProductionTool
    from cyrenza.tools.review_tools import TabularAssistantTool
    from cyrenza.tools.transaction_analysis import TransactionAnalysisTool
    from cyrenza.tools.vault_evidence import VaultEvidenceTool

    _registry = ToolRegistry()

    tool_classes: tuple[type[BaseTool], ...] = (
        DealContextTool,
        VaultEvidenceTool,
        TabularAssistantTool,
        TransactionAnalysisTool,
        DecisionMaterialTool,
        ProfessionalProductionTool,
        FirmIntelligenceTool,
        MarketDataTool,
        RequestUserActionTool,
    )
    for tool_cls in tool_classes:
        _registry.register(tool_cls())

    logger.info(f"Tool registry: {len(_registry._tools)} tools registered")
    return _registry


def get_tool_registry() -> ToolRegistry:
    global _registry
    if _registry is None:
        _registry = init_tool_registry()
    return _registry
