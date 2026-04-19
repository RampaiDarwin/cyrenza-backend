"""
BaseTool protocol — execute(args, ctx) → ToolResult.
Every tool implements this. No framework, no magic.

Includes: input validation, error classification, structured logging.
"""

from __future__ import annotations

import asyncio
import time
import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import structlog
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)


# =============================================================================
# Error Classification
# =============================================================================

class ErrorCode:
    VALIDATION = "validation_error"      # Bad input from LLM
    NOT_FOUND = "not_found"              # Resource doesn't exist
    PERMISSION = "permission_denied"     # Tenant isolation violation
    TIMEOUT = "timeout"                  # External service too slow
    PROVIDER = "provider_error"          # External API error
    INTERNAL = "internal_error"          # Unexpected exception

    # Remediation Phase 5.5 — dedicated codes for the paths that
    # used to share the opaque "provider_error" bucket. Stable
    # strings so alerting + error-budget burn can separate
    # operational from cost / auth failures.
    RATE_LIMIT_TENANT = "rate_limit_tenant"        # per-minute bucket
    RATE_LIMIT_DAILY = "rate_limit_daily"          # per-day bucket
    PROVIDER_AUTH = "provider_auth"                # 401 / 403 / key invalid
    PROVIDER_TRANSIENT = "provider_transient"      # 408 / 429 / 5xx / network


@dataclass
class ToolContext:
    """Execution context passed to every tool."""
    tenant_id: str
    user_id: str
    workspace_id: str
    db: AsyncSession
    redis: Redis
    delegation_depth: int = 0           # Tracks agent-to-agent delegation depth
    agent_registry: Any = None          # For delegate_agent tool
    conversation_id: str | None = None  # Correct FK for ArtifactRow
    message_id: str | None = None       # Links artifact to assistant message
    accumulated_text: str = ""          # Full LLM response text so far (for artifact content)
    agent_prompt: str = ""              # Calling agent's system prompt (for batch extraction)
    agent_name: str = ""               # Display name of calling agent (for document cover pages)
    # D2: calling agent's industry slug (e.g. "legal", "finance",
    # "residential_real_estate", "commercial_real_estate"). Used by
    # create_artifact to dispatch to the per-industry reviewer overlay.
    agent_industry: str = ""
    # Workflow output template binding (Slice 2 of Cyrenza Workflows).
    # When set, create_artifact will use this specific template instead
    # of the default (tenant, format) lookup. Allows a workflow to bind
    # a specific firm-branded template that travels with every run.
    workflow_template_id: str | None = None
    # T12.P1 — cross-tool metadata threading. The agentic loop
    # populates this after each tool execution with a COMPACT
    # projection of the tool's result (per D8 — no full payloads).
    # Consumers are downstream tools that need to look up a prior
    # tool-call's metadata by stable id; the canonical use case is
    # create_artifact enriching ArtifactProvenanceRow.provenance_detail
    # with {url, title, snippet, published_at} from web_search
    # results so the rendered Sources appendix can show titles +
    # links instead of just domain + date (closes D3).
    #
    # Shape: ``{tool_name: [compact_result_dict, ...]}``. Each
    # compact dict is ~5-7 fields (~400 bytes), not the full tool
    # result payload. A 10-turn conversation with 20 hits/turn
    # stays under 100KB. Mutating this from a tool is allowed —
    # stream.py writes after each execution; downstream tools
    # read; the pipeline resets it when the turn ends.
    tool_results_this_turn: dict[str, list[dict[str, Any]]] = field(
        default_factory=dict,
    )
    # Phase 7 — optional progress channel for long-running tools. The
    # stream layer creates a bounded queue (maxsize=16; drop-oldest on
    # overflow) and assigns it here before execute() runs, then drains
    # it alongside execution and yields each event as a
    # ``tool_progress`` SSE. Tools that don't emit progress see a
    # ``None`` and are no-ops; tools that do should call
    # ``ctx.emit_progress(phase=..., percent=..., message=...)`` rather
    # than push to the queue directly.
    progress_queue: asyncio.Queue | None = None
    # Set by the stream layer before calling execute(); tools use it to
    # label the progress events so the FE can correlate to the right
    # tool_use block.
    _tool_use_id: str | None = None
    _tool_name_hint: str | None = None

    async def emit_progress(
        self,
        phase: str,
        percent: float | None = None,
        message: str | None = None,
    ) -> None:
        """Put a progress event on the queue if one is wired. Never
        raises — progress is best-effort. Drops silently on overflow
        rather than blocking the tool.
        """
        q = self.progress_queue
        if q is None:
            return
        payload = {
            "tool_use_id": self._tool_use_id or "",
            "tool_name": self._tool_name_hint or "",
            "phase": phase,
            "percent": percent,
            "message": message,
        }
        try:
            q.put_nowait(payload)
        except asyncio.QueueFull:
            # Drop oldest, push newest — progress is inherently lossy,
            # so a stale first event is worse than a missing latest.
            try:
                _ = q.get_nowait()
                q.put_nowait(payload)
            # rationale: tool base guard; wrapped by ToolResult.error at the outer boundary
            except Exception:
                pass


@dataclass
class ToolResult:
    """Result from a tool execution."""
    data: dict[str, Any] = field(default_factory=dict)
    error_message: str | None = None
    error_code: str | None = None
    is_error: bool = False
    execution_time_ms: float = 0.0

    def to_content_string(self) -> str:
        """Format result for the LLM."""
        if self.is_error:
            return f"Error ({self.error_code or 'unknown'}): {self.error_message}"
        return json.dumps(self.data, default=str, ensure_ascii=False)

    @classmethod
    def success(cls, data: dict[str, Any], execution_time_ms: float = 0.0) -> ToolResult:
        return cls(data=data, execution_time_ms=execution_time_ms)

    @classmethod
    def error(
        cls, message: str, code: str = ErrorCode.INTERNAL, execution_time_ms: float = 0.0,
    ) -> ToolResult:
        return cls(
            error_message=message, error_code=code,
            is_error=True, execution_time_ms=execution_time_ms,
        )


class BaseTool(ABC):
    """
    Base class for all tools.

    Subclasses must implement:
    - name: str — unique tool ID (matches tool_id in agent YAML)
    - description: str — what the tool does (shown to LLM)
    - parameters: dict — JSON Schema for the tool's input
    - execute(args, ctx) — the actual implementation
    """

    @property
    @abstractmethod
    def name(self) -> str: ...

    @property
    @abstractmethod
    def description(self) -> str: ...

    @property
    @abstractmethod
    def parameters(self) -> dict[str, Any]: ...

    @abstractmethod
    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult: ...

    async def safe_execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        """Execute with input validation, timing, error classification, and logging."""
        start = time.monotonic()

        logger.info("tool_start", tool=self.name, args_keys=list(args.keys()),
                     tenant_id=ctx.tenant_id)

        # 1. Validate inputs against JSON schema
        validation_error = self._validate_inputs(args)
        if validation_error:
            elapsed = (time.monotonic() - start) * 1000
            logger.warning("tool_validation_failed", tool=self.name, error=validation_error)
            return ToolResult.error(validation_error, code=ErrorCode.VALIDATION, execution_time_ms=elapsed)

        # 2. Execute with classified error handling
        try:
            result = await self.execute(args, ctx)
            result.execution_time_ms = (time.monotonic() - start) * 1000

            logger.info("tool_complete", tool=self.name, success=True,
                         duration_ms=round(result.execution_time_ms, 1))
            return result

        except (ValueError, KeyError, TypeError) as e:
            elapsed = (time.monotonic() - start) * 1000
            logger.warning("tool_error", tool=self.name, error_code=ErrorCode.VALIDATION, error=str(e))
            return ToolResult.error(str(e), code=ErrorCode.VALIDATION, execution_time_ms=elapsed)

        except TimeoutError as e:
            elapsed = (time.monotonic() - start) * 1000
            logger.warning("tool_error", tool=self.name, error_code=ErrorCode.TIMEOUT, error=str(e))
            return ToolResult.error(f"Operation timed out: {e}", code=ErrorCode.TIMEOUT, execution_time_ms=elapsed)

        except PermissionError as e:
            elapsed = (time.monotonic() - start) * 1000
            logger.warning("tool_error", tool=self.name, error_code=ErrorCode.PERMISSION, error=str(e))
            return ToolResult.error(str(e), code=ErrorCode.PERMISSION, execution_time_ms=elapsed)

        # rationale: tool base guard; wrapped by ToolResult.error at the outer boundary
        except Exception as e:
            elapsed = (time.monotonic() - start) * 1000
            # Map exception types to error codes
            error_code = ErrorCode.INTERNAL
            from cyrenza.exceptions import ToolError, ProviderError, CyrenzaError
            if isinstance(e, ToolError):
                error_code = ErrorCode.INTERNAL
            elif isinstance(e, ProviderError):
                error_code = ErrorCode.PROVIDER
            elif isinstance(e, CyrenzaError):
                error_code = e.code
            else:
                try:
                    import httpx
                    if isinstance(e, (httpx.HTTPStatusError, httpx.TimeoutException,
                                      httpx.ConnectError)):
                        error_code = ErrorCode.PROVIDER
                except ImportError:
                    pass

            logger.error("tool_error", tool=self.name, error_code=error_code,
                          error=str(e), exc_info=True)
            return ToolResult.error(str(e), code=error_code, execution_time_ms=elapsed)

    def _validate_inputs(self, args: dict[str, Any]) -> str | None:
        """
        Validate args against the tool's JSON schema.
        Returns error message string or None if valid.
        """
        schema = self.parameters
        if not schema:
            return None

        # Check required fields
        required = schema.get("required", [])
        properties = schema.get("properties", {})

        for field_name in required:
            if field_name not in args or args[field_name] is None:
                return f"Missing required parameter: '{field_name}'"
            # Check for empty strings on required string fields
            prop = properties.get(field_name, {})
            if prop.get("type") == "string" and isinstance(args[field_name], str) and not args[field_name].strip():
                return f"Parameter '{field_name}' cannot be empty"

        # Check types for provided values
        type_map = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}

        for field_name, value in args.items():
            if field_name not in properties:
                logger.warning("tool_extra_field", tool=self.name, field=field_name,
                               hint="Not in tool schema — possible typo")
                continue
            expected_type = properties[field_name].get("type")
            if expected_type and expected_type in type_map:
                python_type = type_map[expected_type]
                if not isinstance(value, python_type):
                    return f"Parameter '{field_name}' must be {expected_type}, got {type(value).__name__}"

        return None

    def to_anthropic_tool(self) -> dict[str, Any]:
        """Convert to Anthropic API tool definition."""
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.parameters,
        }
