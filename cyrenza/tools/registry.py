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

    def is_user_visible(self, tool_name: str) -> bool:
        """Return True if ``tool_name`` should surface as a user-facing
        chip on the SSE stream. Defaults to True for unknown names so
        we never accidentally hide a real tool's progress.

        Used by the streaming layer (``_tool_execution.py`` + ``stream.py``)
        to suppress chip SSEs for internal-mechanism tools
        (firm_knowledge_check, remember, calculator, delegate_agent,
        update_matter_workplan, declare_*) per the 2026-05-11
        chip-visibility audit. The tool still executes; only the
        user-visible chip frame is suppressed.
        """
        tool = self._tools.get(tool_name)
        if tool is None:
            return True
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
        phase_h_matter_id: str | None = None,
        phase_h_entity_type: str | None = None,
        phase_h_entity_id: str | None = None,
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
        # Phase H Week 3 — matter id for the current turn (when the
        # ChatRequest carried entity_type + entity_id and the matter
        # resolver succeeded). The update_matter_workplan tool reads
        # this so the agent can write to the workplan without being
        # able to spoof a different matter.
        if phase_h_matter_id:
            ctx._phase_h_matter_id = phase_h_matter_id  # type: ignore[attr-defined]
        if phase_h_entity_type:
            ctx._phase_h_entity_type = phase_h_entity_type  # type: ignore[attr-defined]
        if phase_h_entity_id:
            ctx._phase_h_entity_id = phase_h_entity_id  # type: ignore[attr-defined]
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

    from cyrenza.tools.batch import BatchProcessTool
    from cyrenza.tools.calculator import CalculatorTool

    # Capability 4 — domain-native runtime-connector tools.
    # BYO-credential; falls back to free public sources when the
    # tenant has no subscription. Each tool's to_anthropic_tool()
    # schema passes the registry's structural validator at register().
    from cyrenza.tools.capiq_query import CapIQQueryTool
    from cyrenza.tools.costar_query import CoStarQueryTool
    from cyrenza.tools.create_artifact import CreateArtifactTool

    # Tranche 9 9B: agent-facing watcher-setup tool.
    from cyrenza.tools.create_watcher import CreateWatcherTool
    from cyrenza.tools.delegate_agent import DelegateAgentTool

    # Phase D (2026-05-15) — dialogue-control tools. Each emits a
    # structured ``choice`` SSE event via the dialogue-bridge hook in
    # ``_tool_execution`` so back-and-forth between agent and user is
    # mediated by structured affordances instead of prose.
    from cyrenza.tools.dialogue_tools import (
        AskUserTool,
        PauseAtCheckpointTool,
        PresentOptionsTool,
        ProposeNextStepTool,
        RequestVaultUploadTool,
    )
    from cyrenza.tools.document_extract import DocumentExtractTool

    # Verification-Before-Denial (2026-04). Dedicated tool for
    # checking prior firm-generated work. The tool's existence
    # signals to the model that the check is non-optional before
    # categorical claims about firm history.
    from cyrenza.tools.firm_knowledge_check import FirmKnowledgeCheckTool

    # Phase H.4 (2026-05-16) — cross-source unified retrieval.
    # Ranks across every chunk source the tenant has (vault uploads,
    # Cyrenza artifacts, connector syncs, MCP cache, entity-graph
    # mentions) with source-type badges on every hit. Where
    # firm_knowledge_check is narrow (firm work only, Verification-
    # Before-Denial) and vault_search is broad (every vault chunk,
    # unboosted), this is the middle ground.
    from cyrenza.tools.firm_knowledge_corpus_search import (
        FirmKnowledgeCorpusSearchTool,
    )

    # Tranche 8 Loop C: agent-facing memory-save tool.
    from cyrenza.tools.remember import RememberTool

    # Phase H Week 3 — write to the current matter's workplan
    # (decisions, open items, blockers, deadlines, summary, next move).
    from cyrenza.tools.update_matter_workplan import UpdateMatterWorkplanTool

    # Tier B1: corpus-scale analysis (100–10K docs via map-reduce).
    from cyrenza.tools.vault_analyze_corpus import VaultAnalyzeCorpusTool

    # Tranche 6 Phase C: folder-wide analysis shortcut.
    from cyrenza.tools.vault_analyze_folder import VaultAnalyzeFolderTool

    # Tier E3: drill into one cluster inside a corpus run.
    from cyrenza.tools.vault_corpus_cluster_details import (
        VaultCorpusClusterDetailsTool,
    )

    # Tier C1: entity-graph search (legal discovery).
    from cyrenza.tools.vault_entity_search import VaultEntitySearchTool
    from cyrenza.tools.vault_fetch_chunks import VaultFetchChunksTool

    # Tranche 7: the old 4-mode vault_fetch is split into 3 focused tools.
    from cyrenza.tools.vault_fetch_file import VaultFetchFileTool
    from cyrenza.tools.vault_fetch_folder import VaultFetchFolderTool
    from cyrenza.tools.vault_search import VaultSearchTool
    from cyrenza.tools.web_fetch import WebFetchTool
    from cyrenza.tools.web_search import WebSearchTool
    from cyrenza.tools.westlaw_query import WestlawQueryTool
    # Phase D (2026-05-15) — ``DeclareMultiStagePlanTool`` +
    # ``DeclareIncompleteTool`` were schema-validated control-flow
    # directives registered as tools. The audit flagged that putting
    # them on the model's tool choice set polluted the surface — a
    # specialist deciding between vault_search and web_search doesn't
    # benefit from also seeing declare_incomplete. They remain in
    # ``cyrenza.tools.dynamic_response`` as importable classes for the
    # legacy [PLAN:...]/[INCOMPLETE:...] marker handler path; new
    # callers route directly via the dynamic-response handlers rather
    # than dispatching through the tool registry.

    from cyrenza.tools.build_underwriting_model import BuildUnderwritingModelTool

    _registry = ToolRegistry()

    for tool_cls in [
        WebSearchTool,
        WebFetchTool,
        CalculatorTool,
        BuildUnderwritingModelTool,
        VaultFetchFileTool,
        VaultFetchChunksTool,
        VaultFetchFolderTool,
        VaultSearchTool,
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
        FirmKnowledgeCorpusSearchTool,
        UpdateMatterWorkplanTool,
        # Phase D dialogue-control tools — all user_visible=False,
        # the affordance IS the surface (chip would clutter).
        AskUserTool,
        PresentOptionsTool,
        PauseAtCheckpointTool,
        ProposeNextStepTool,
        RequestVaultUploadTool,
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
