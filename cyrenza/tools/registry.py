"""
Tool registry — register, lookup, execute.
"""

from __future__ import annotations

import structlog
from typing import Any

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
    except Exception as e:
        raise ToolSchemaError(
            f"{type(tool).__name__}.to_anthropic_tool() raised: {e}"
        ) from e

    if not isinstance(schema, dict):
        raise ToolSchemaError(
            f"{type(tool).__name__}.to_anthropic_tool() must return a dict, "
            f"got {type(schema).__name__}"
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
            f"{type(tool).__name__} 'input_schema.type' must be 'object', "
            f"got {input_schema.get('type')!r}"
        )
    if "properties" in input_schema and not isinstance(
        input_schema["properties"], dict
    ):
        raise ToolSchemaError(
            f"{type(tool).__name__} 'input_schema.properties' must be a dict"
        )
    if "required" in input_schema and not isinstance(
        input_schema["required"], list
    ):
        raise ToolSchemaError(
            f"{type(tool).__name__} 'input_schema.required' must be a list"
        )


class ToolRegistry:
    """Registry of all available tools."""

    def __init__(self) -> None:
        self._tools: dict[str, BaseTool] = {}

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
        delegation_depth: int = 0,
        agent_registry: Any = None,
        conversation_id: str | None = None,
        message_id: str | None = None,
        accumulated_text: str = "",
        agent_prompt: str = "",
        agent_name: str = "",
        agent_industry: str = "",
        workflow_template_id: str | None = None,
        tool_results_this_turn: dict | None = None,
        progress_queue: Any = None,
        tool_use_id: str | None = None,
    ) -> ToolResult:
        """Execute a tool by ID with context.

        `workflow_template_id` is set when the request was invoked via a
        saved Cyrenza Workflow with an output_template_id binding. Used
        by `create_artifact` to honor the workflow's bound template.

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
            delegation_depth=delegation_depth,
            agent_registry=agent_registry,
            conversation_id=conversation_id,
            message_id=message_id,
            accumulated_text=accumulated_text,
            agent_prompt=agent_prompt,
            agent_name=agent_name,
            agent_industry=agent_industry,
            workflow_template_id=workflow_template_id,
            tool_results_this_turn=tool_results_this_turn or {},
            progress_queue=progress_queue,
            _tool_use_id=tool_use_id,
            _tool_name_hint=tool_id,
        )
        from cyrenza.observability.tracing import span as _span
        with _span("tool.execute", {
            "cyrenza.tool_name": tool_id,
            "cyrenza.tenant_id": tenant_id,
            "cyrenza.workspace_id": workspace_id,
            "cyrenza.delegation_depth": delegation_depth,
        }):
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

    from cyrenza.tools.web_search import WebSearchTool
    from cyrenza.tools.web_fetch import WebFetchTool
    from cyrenza.tools.calculator import CalculatorTool
    # Tranche 7: the old 4-mode vault_fetch is split into 3 focused tools.
    from cyrenza.tools.vault_fetch_file import VaultFetchFileTool
    from cyrenza.tools.vault_fetch_chunks import VaultFetchChunksTool
    from cyrenza.tools.vault_fetch_folder import VaultFetchFolderTool
    from cyrenza.tools.vault_search import VaultSearchTool
    from cyrenza.tools.rag_query import RAGQueryTool
    from cyrenza.tools.create_artifact import CreateArtifactTool
    from cyrenza.tools.document_extract import DocumentExtractTool
    from cyrenza.tools.batch import BatchProcessTool
    from cyrenza.tools.delegate_agent import DelegateAgentTool
    # Tranche 6 Phase C: folder-wide analysis shortcut.
    from cyrenza.tools.vault_analyze_folder import VaultAnalyzeFolderTool
    # Tier B1: corpus-scale analysis (100–10K docs via map-reduce).
    from cyrenza.tools.vault_analyze_corpus import VaultAnalyzeCorpusTool
    # Tranche 8 Loop C: agent-facing memory-save tool.
    from cyrenza.tools.remember import RememberTool
    # Tranche 9 9B: agent-facing watcher-setup tool.
    from cyrenza.tools.create_watcher import CreateWatcherTool
    # Tier C1: entity-graph search (legal discovery).
    from cyrenza.tools.vault_entity_search import VaultEntitySearchTool
    # Tier E3: drill into one cluster inside a corpus run.
    from cyrenza.tools.vault_corpus_cluster_details import (
        VaultCorpusClusterDetailsTool,
    )
    # Capability 4 — domain-native runtime-connector tools.
    # BYO-credential; falls back to free public sources when the
    # tenant has no subscription. Each tool's to_anthropic_tool()
    # schema passes the registry's structural validator at register().
    from cyrenza.tools.capiq_query import CapIQQueryTool
    from cyrenza.tools.westlaw_query import WestlawQueryTool
    from cyrenza.tools.costar_query import CoStarQueryTool
    # Verification-Before-Denial (2026-04). Dedicated tool for
    # checking prior firm-generated work. The tool's existence
    # signals to the model that the check is non-optional before
    # categorical claims about firm history.
    from cyrenza.tools.firm_knowledge_check import FirmKnowledgeCheckTool

    _registry = ToolRegistry()

    for tool_cls in [
        WebSearchTool,
        WebFetchTool,
        CalculatorTool,
        VaultFetchFileTool,
        VaultFetchChunksTool,
        VaultFetchFolderTool,
        VaultSearchTool,
        RAGQueryTool,
        CreateArtifactTool,
        DocumentExtractTool,
        BatchProcessTool,
        DelegateAgentTool,
        VaultAnalyzeFolderTool,
        VaultAnalyzeCorpusTool,
        RememberTool,
        CreateWatcherTool,
        VaultEntitySearchTool,
        VaultCorpusClusterDetailsTool,
        CapIQQueryTool,
        WestlawQueryTool,
        CoStarQueryTool,
        FirmKnowledgeCheckTool,
    ]:
        _registry.register(tool_cls())

    logger.info(f"Tool registry: {len(_registry._tools)} tools registered")
    return _registry


def get_tool_registry() -> ToolRegistry:
    global _registry
    if _registry is None:
        _registry = init_tool_registry()
    return _registry


def get_tool(tool_id: str) -> BaseTool | None:
    """Convenience accessor used by meta-tools (Tranche 6) that
    dispatch to another tool by name. Thin wrapper around
    :meth:`ToolRegistry.get` on the default registry."""
    return get_tool_registry().get(tool_id)
