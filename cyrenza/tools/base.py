"""
BaseTool protocol — execute(args, ctx) → ToolResult.
Every tool implements this. No framework, no magic.

Includes: input validation, error classification, structured logging.
"""

from __future__ import annotations

import asyncio
import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import structlog
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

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
    CONFLICT = "conflict"                # Basis changed during execution

    # Stable error buckets keep operational, cost, and authentication
    # failures distinct in alerts and API responses.
    RATE_LIMIT_TENANT = "rate_limit_tenant"        # per-minute bucket
    RATE_LIMIT_DAILY = "rate_limit_daily"          # per-day bucket
    PROVIDER_AUTH = "provider_auth"                # 401 / 403 / key invalid
    PROVIDER_TRANSIENT = "provider_transient"      # 408 / 429 / 5xx / network
    QUOTA_EXCEEDED = "quota_exceeded"


@dataclass
class ToolContext:
    """Execution context passed to every tool."""
    tenant_id: str
    user_id: str
    workspace_id: str
    db: AsyncSession
    redis: Redis
    # Human authority is threaded from the authenticated chat request.  The
    # effective workspace role/capabilities are resolved by the shared tool
    # authorization boundary before production execution.
    tenant_role: str = "user"
    principal_type: str = "human"
    auth_scopes: tuple[str, ...] = ()
    workspace_role: str | None = None
    capabilities: frozenset[str] = frozenset()
    enforce_authorization: bool = False
    conversation_id: str | None = None  # Correct FK for ArtifactRow
    collection_id: str | None = None  # Optional continuing context; not an access grant
    message_id: str | None = None       # Links artifact to assistant message
    deal_id: str | None = None          # Active CRE deal, when the action is deal-scoped
    professional_work_id: str | None = None
    # Exact Vault files supplied with the current instruction. Domain tools may
    # admit them deliberately; merely attaching a file does not create a Deal.
    vault_file_ids: tuple[str, ...] = ()
    active_surface: str | None = None
    active_component_id: str | None = None
    active_selection: dict[str, Any] | None = None
    # Authored by the professional, never reconstructed from model tool args.
    user_instruction: str = ""
    accumulated_text: str = ""          # Full LLM response text so far (for artifact content)
    agent_prompt: str = ""              # Calling capability's prompt (for artifact production)
    agent_name: str = ""               # Display name of calling agent (for document cover pages)
    # Calling agent's industry slug (commercial_real_estate). Used by
    # create_artifact to dispatch to the per-industry reviewer overlay.
    agent_industry: str = ""
    artifact_template_id: str | None = None
    # Cross-tool metadata threading. The agentic loop populates this after
    # each tool execution with a compact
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
    # Optional progress channel for long-running tools. The stream layer
    # creates a bounded queue (maxsize=16; drop-oldest on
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
    """Result from a tool execution.

    Phase D (2026-05-15) adds ``preview_text`` — a ≤120-char one-line
    summary surfaced on the ``tool_result`` SSE chip alongside
    ``display_label`` + ``is_error`` + ``execution_time_ms``. The audit
    flagged that an earlier "output_summary" field was removed because
    "Harvey-grade working logs don't show outcomes for every tool" —
    that bar is correct, but it removed the signal callers need for
    HIGH-SIGNAL outcomes: zero-hit vault searches, web_search
    fallbacks and negative-cache short-circuits,
    negative-cache short-circuits. ``preview_text`` is the targeted
    replacement: tools set it ONLY when the outcome carries
    information the user can't infer from the display_label alone.
    Most tools leave it None and the chip stays the existing minimal
    Harvey-style bullet.
    """
    data: dict[str, Any] = field(default_factory=dict)
    error_message: str | None = None
    error_code: str | None = None
    is_error: bool = False
    execution_time_ms: float = 0.0
    # Phase D (2026-05-15) — optional ≤120-char preview surfaced on the
    # tool_result SSE chip. See dataclass docstring for the rationale.
    preview_text: str | None = None
    # Deliberate customer-facing structure. Raw ``data`` remains model-facing
    # and available to privileged result inspection; the frontend renders only
    # this narrow, tool-authored projection when it is present.
    presentation: dict[str, Any] | None = None
    # A pre-execution schema rejection is not an uncertain action outcome.
    # Only the trusted execution boundary sets this; model-facing data cannot
    # declare that an effect did not happen. Runtime/domain errors remain false.
    effect_not_started: bool = False

    def to_content_string(self) -> str:
        """Format result for the LLM."""
        if self.is_error:
            content = f"Error ({self.error_code or 'unknown'}): {self.error_message}"
            if self.data.get("retrieval_state") in {"found", "empty", "denied", "processing", "degraded", "failed"}:
                # Recovery requires the exact state and authorized file target,
                # not rejected text, private storage URLs or backend ownership.
                # The same representation is used live and in durable receipts.
                metadata = {key: self.data[key] for key in
                            ("retrieval_state", "file_id", "filename", "unreadable_pages") if key in self.data}
                content += "\nFailure metadata (not citable evidence):\n" + json.dumps(metadata, default=str, ensure_ascii=False)
            return content
        return json.dumps(self.data, default=str, ensure_ascii=False)

    @classmethod
    def success(
        cls,
        data: dict[str, Any],
        execution_time_ms: float = 0.0,
        preview_text: str | None = None,
        presentation: dict[str, Any] | None = None,
    ) -> ToolResult:
        return cls(
            data=data,
            execution_time_ms=execution_time_ms,
            preview_text=preview_text,
            presentation=presentation,
        )

    @classmethod
    def error(
        cls,
        message: str,
        code: str = ErrorCode.INTERNAL,
        execution_time_ms: float = 0.0,
        preview_text: str | None = None,
        effect_not_started: bool = False,
    ) -> ToolResult:
        return cls(
            error_message=message, error_code=code,
            is_error=True, execution_time_ms=execution_time_ms,
            preview_text=preview_text,
            effect_not_started=effect_not_started,
        )


class BaseTool(ABC):
    """
    Base class for all tools.

    Subclasses must implement:
    - name: str — unique tool ID (matches tool_id in agent YAML)
    - description: str — what the tool does (shown to LLM)
    - parameters: dict — JSON Schema for the tool's input
    - execute(args, ctx) — the actual implementation

    Subclasses MAY override:
    - user_visible: bool — whether the FE should render a working-log
      chip when this tool runs. Defaults to True (tool surfaces as a
      chip). Set to False for internal mechanisms — memory recall,
      firm-knowledge lookups, control-flow signals, etc. — whose
      effect should be felt in the AGENT'S OUTPUT, not announced
      mid-stream. See 2026-05-11 chip-visibility audit:

        VISIBLE:
          - the eleven authoritative Assistant domain actions

        SILENT (Tier 2 — internal mechanisms; the work product is
        the surface, not a chip):
          - low-level retrieval, calculation, rendering and policy machinery

      Telemetry (audit rows, metrics, traces) fires for all tools
      regardless of visibility — only the SSE chip emission is
      suppressed for silent tools.
    """

    # Default: visible. Subclasses opt out via `user_visible = False`.
    user_visible: bool = True

    def authorization_requirement(
        self, args: dict[str, Any],
    ):
        """Return the minimum human authority for this specific action.

        Read-only is the safe default. Mutating tools override this method;
        production Assistant execution always invokes the shared boundary.
        """
        from cyrenza.tools.authorization import ToolAuthorizationRequirement

        return ToolAuthorizationRequirement()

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
            return ToolResult.error(validation_error, code=ErrorCode.VALIDATION,
                execution_time_ms=elapsed, effect_not_started=True)

        # 1b. Resolve the authenticated human's workspace authority.  This is
        # enabled on the production streaming path; isolated unit tests can
        # exercise pure tool mechanics without constructing identity rows.
        if ctx.enforce_authorization:
            try:
                from cyrenza.tools.authorization import require_tool_authority

                await require_tool_authority(
                    ctx, self.authorization_requirement(args),
                )
            except PermissionError as e:
                elapsed = (time.monotonic() - start) * 1000
                logger.warning(
                    "tool_authorization_failed",
                    tool=self.name,
                    tenant_id=ctx.tenant_id,
                    workspace_id=ctx.workspace_id,
                    user_id=ctx.user_id,
                    error=str(e),
                )
                return ToolResult.error(
                    str(e), code=ErrorCode.PERMISSION,
                    execution_time_ms=elapsed,
                )

        # 2. Execute with classified error handling
        try:
            result = await self.execute(args, ctx)
            result.execution_time_ms = (time.monotonic() - start) * 1000

            logger.info("tool_complete", tool=self.name, success=not result.is_error,
                         duration_ms=round(result.execution_time_ms, 1))
            return result

        except StaleDataError:
            await ctx.db.rollback()
            return ToolResult.error(
                "The Deal changed during this operation. Read its current state before retrying; the stale write was not saved.",
                code=ErrorCode.CONFLICT,
                execution_time_ms=(time.monotonic() - start) * 1000,
            )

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
            from cyrenza.exceptions import CyrenzaError, ProviderError, ToolError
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
        """Validate the JSON-schema subset used by Assistant capabilities."""
        schema = self.parameters
        if not schema:
            return None
        return _validate_schema_value(args, schema, path="parameter")

    def to_anthropic_tool(self) -> dict[str, Any]:
        """Convert to Anthropic API tool definition."""
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.parameters,
        }


def _validate_schema_value(value: Any, schema: dict[str, Any], *, path: str) -> str | None:
    """Validate only the bounded JSON Schema vocabulary our tools publish.

    This deliberately avoids a second schema framework while still making the
    contract real at the execution boundary: types, enums, required members,
    nested objects/arrays, lengths, ranges and closed objects are enforced.
    """
    declared = schema.get("type")
    expected = list(declared) if isinstance(declared, list) else [declared] if declared else []
    if value is None:
        return None if "null" in expected or not expected else f"{path} must not be null"

    matches_type = {
        "string": lambda item: isinstance(item, str),
        "integer": lambda item: isinstance(item, int) and not isinstance(item, bool),
        "number": lambda item: isinstance(item, (int, float)) and not isinstance(item, bool),
        "boolean": lambda item: isinstance(item, bool),
        "array": lambda item: isinstance(item, list),
        "object": lambda item: isinstance(item, dict),
        "null": lambda item: item is None,
    }
    known = [name for name in expected if name in matches_type]
    if known and not any(matches_type[name](value) for name in known):
        return f"{path} must be {' or '.join(expected)}, got {type(value).__name__}"

    if "enum" in schema and value not in schema["enum"]:
        return f"{path} must be one of: {', '.join(map(str, schema['enum']))}"

    if isinstance(value, str):
        if schema.get("minLength") is not None and len(value.strip()) < int(schema["minLength"]):
            return f"{path} cannot be empty"
        if schema.get("maxLength") is not None and len(value) > int(schema["maxLength"]):
            return f"{path} exceeds maximum length"

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if schema.get("minimum") is not None and value < schema["minimum"]:
            return f"{path} must be at least {schema['minimum']}"
        if schema.get("maximum") is not None and value > schema["maximum"]:
            return f"{path} must be at most {schema['maximum']}"

    if isinstance(value, list):
        if schema.get("minItems") is not None and len(value) < int(schema["minItems"]):
            return f"{path} requires at least {schema['minItems']} item(s)"
        if schema.get("maxItems") is not None and len(value) > int(schema["maxItems"]):
            return f"{path} allows at most {schema['maxItems']} item(s)"
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for index, item in enumerate(value):
                error = _validate_schema_value(item, item_schema, path=f"{path}[{index}]")
                if error:
                    return error

    if isinstance(value, dict):
        properties = schema.get("properties") or {}
        required = schema.get("required") or []
        for name in required:
            if name not in value or value[name] is None:
                return f"Missing required {path}: '{name}'"
            child = properties.get(name) or {}
            if child.get("type") == "string" and isinstance(value[name], str) and not value[name].strip():
                return f"{path}.{name} cannot be empty"
        unknown = set(value) - set(properties)
        if unknown and schema.get("additionalProperties") is False:
            return f"Unknown {path}: '{sorted(unknown)[0]}'"
        for name, item in value.items():
            child = properties.get(name)
            if child is None:
                logger.warning("tool_extra_field", field=f"{path}.{name}")
                continue
            error = _validate_schema_value(item, child, path=f"{path}.{name}")
            if error:
                return error
    return None
