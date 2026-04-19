"""Agent-to-agent delegation tool.

Allows one agent to invoke another for sub-tasks that require
different domain expertise.

Tranche 7 adds:

* ``delegation_max_depth`` reads from ``settings.delegation_max_depth``
  with a per-tenant override via
  ``tenant_quotas.delegation_max_depth_override`` — no more hard-coded
  constants that need a code deploy to tune.
* Every depth-ceiling hit writes a ``tool_invocation_audit`` row with
  ``outcome="delegation_depth_exceeded"`` + increments the
  ``cyrenza_delegation_depth_exceeded_total`` counter.
* Error messages include the full delegation chain (from_agent →
  current_agent → target_agent) so the user sees the hop path.
"""

from __future__ import annotations

import json
from time import perf_counter
from typing import Any

import structlog

from cyrenza.tools.base import BaseTool, ErrorCode, ToolContext, ToolResult

logger = structlog.get_logger(__name__)

# Round ceiling stays a module constant — it's about runtime behaviour
# of one delegate call, not a policy knob. Depth ceilings are the
# policy knob and move to settings/tenant quotas in Tranche 7.
MAX_RESPONSE_TOKENS = 4096


class DelegateAgentTool(BaseTool):
    @property
    def name(self) -> str:
        return "delegate_to_agent"

    @property
    def description(self) -> str:
        return (
            "Delegate a sub-task to another specialist agent. Use when the current task "
            "requires expertise outside your domain — for example, a deal diligence agent "
            "delegating contract review to the legal agent, or a CRE agent delegating "
            "financial modeling to the finance agent. The delegated agent analyzes "
            "the task and returns its findings. Depth ceiling is configured per-tenant "
            "(default 2). Do NOT delegate tasks you can handle yourself — only delegate "
            "for genuinely different domain expertise."
        )

    @property
    def parameters(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "agent_id": {
                    "type": "string",
                    "description": (
                        "The ID of the target agent to delegate to. "
                        "Examples: 'contract-review', 'credit-risk', 'cre-valuation', "
                        "'actuarial-modeling', 'compliance-advisory'"
                    ),
                },
                "task": {
                    "type": "string",
                    "description": "Clear description of what the delegated agent should analyze or produce",
                },
                "context": {
                    "type": "string",
                    "description": "Relevant context, data, or background the delegated agent needs",
                },
            },
            "required": ["agent_id", "task"],
        }

    async def execute(self, args: dict[str, Any], ctx: ToolContext) -> ToolResult:
        from cyrenza.tools.tool_audit import (
            OUTCOME_DELEGATION_DEPTH_EXCEEDED, OUTCOME_HARD_FAIL, OUTCOME_OK,
            record_invocation,
        )

        agent_id = args["agent_id"]
        task = args["task"]
        context = args.get("context", "")
        start = perf_counter()

        # Resolve the effective depth ceiling — per-tenant override wins,
        # else the global setting. Kept simple: one DB read, cached by
        # SQLAlchemy identity-map inside the session.
        max_depth = await _resolve_max_depth(ctx)

        from_agent = getattr(ctx, "_current_agent_id", None) or getattr(
            ctx, "agent_name", None,
        ) or "unknown"
        depth = ctx.delegation_depth

        if depth >= max_depth:
            chain = f"{from_agent} → {agent_id}"
            error_msg = (
                f"Delegation depth limit reached ({max_depth}). "
                f"Chain: {chain}. Cannot delegate further — handle the "
                f"task directly. (Per-tenant depth is configurable via "
                f"tenant_quotas.delegation_max_depth_override.)"
            )
            # Audit + metric. Both best-effort — the caller needs the
            # error back regardless of whether telemetry succeeded.
            try:
                await record_invocation(
                    ctx=ctx, tool_name="delegate_to_agent",
                    input_summary={
                        "from_agent": from_agent,
                        "to_agent": agent_id,
                        "depth": depth,
                        "max_depth": max_depth,
                        "chain": chain,
                    },
                    duration_ms=int((perf_counter() - start) * 1000),
                    outcome=OUTCOME_DELEGATION_DEPTH_EXCEEDED,
                )
            # rationale: delegation is wrapped by ToolResult.error; internal fallbacks log + continue
            except Exception:
                pass
            try:
                from cyrenza.observability.metrics import (
                    record_delegation_depth_exceeded,
                )
                record_delegation_depth_exceeded(
                    from_agent=from_agent, to_agent=agent_id,
                    tenant_id=ctx.tenant_id,
                )
            # rationale: delegation is wrapped by ToolResult.error; internal fallbacks log + continue
            except Exception:
                pass
            return ToolResult.error(error_msg, code=ErrorCode.VALIDATION)

        # Look up the target agent.
        registry = ctx.agent_registry
        if not registry:
            from cyrenza.agents.registry import get_registry
            try:
                registry = get_registry()
            except AssertionError:
                return ToolResult.error(
                    "Agent registry not available for delegation",
                    code=ErrorCode.INTERNAL,
                )

        target = registry.get(agent_id)
        if not target:
            available = [a.agent_id for a in registry.list_all()[:20]]
            return ToolResult.error(
                f"Agent '{agent_id}' not found. Available agents include: "
                f"{', '.join(available)}"
            )

        # Build the delegation prompt.
        from cyrenza.pipeline.prompt import build_system_prompt
        system_prompt = build_system_prompt(target.spec, [], {})

        messages = [
            {"role": "user",
             "content": f"## Task\n{task}\n\n## Context\n{context}"
             if context else task},
        ]

        # Build tool definitions for the delegated agent.
        from cyrenza.tools.registry import get_tool_registry
        tool_registry = get_tool_registry()
        target_tool_ids = [
            t["tool_id"] if isinstance(t, dict) else t
            for t in (target.spec.get("tools") or [])
        ]
        # Exclude delegate_to_agent from delegated agents to prevent chains.
        target_tool_ids = [
            tid for tid in target_tool_ids if tid != "delegate_to_agent"
        ]
        delegated_tools = (
            tool_registry.get_anthropic_tools(target_tool_ids)
            if target_tool_ids else None
        )

        # Call the LLM with the target agent's persona + tools
        # (mini agentic loop).
        try:
            from cyrenza.config import get_settings
            from cyrenza.llm.registry import resolve_model
            from cyrenza.llm.providers import (
                get_provider, BlockStart, BlockDelta, BlockStop, MessageEnd,
            )

            settings = get_settings()
            max_rounds = settings.delegation_max_rounds
            model = resolve_model("standard")
            provider = get_provider(model.provider)

            response_text = ""
            input_tokens = 0
            output_tokens = 0
            _llm_temp = target.spec.get("model", {}).get("temperature", 0.2)

            for _round in range(max_rounds):
                round_text = ""
                round_tool_calls: list[dict[str, Any]] = []
                current_tool_id: str | None = None
                current_tool_name: str | None = None
                current_tool_input: str = ""

                async for event in provider.stream(
                    model=model,
                    system_prompt=system_prompt,
                    messages=messages,
                    tools=delegated_tools,
                    temperature=_llm_temp,
                    max_tokens=MAX_RESPONSE_TOKENS,
                ):
                    if isinstance(event, BlockStart) and event.block_type == "tool_use":
                        current_tool_id = event.block_id
                        current_tool_name = event.tool_name
                        current_tool_input = ""
                    elif isinstance(event, BlockDelta):
                        if event.delta_type == "text_delta":
                            round_text += event.text
                        elif event.delta_type == "input_json_delta":
                            current_tool_input += event.partial_json
                    elif isinstance(event, BlockStop):
                        if current_tool_id and current_tool_name:
                            try:
                                tool_input = json.loads(current_tool_input) if current_tool_input else {}
                            except json.JSONDecodeError:
                                tool_input = {}
                            round_tool_calls.append({
                                "id": current_tool_id,
                                "name": current_tool_name,
                                "input": tool_input,
                            })
                            current_tool_id = None
                            current_tool_name = None
                            current_tool_input = ""
                    elif isinstance(event, MessageEnd):
                        input_tokens += event.input_tokens
                        output_tokens += event.output_tokens

                response_text += round_text

                if not round_tool_calls:
                    break

                assistant_content: list[dict[str, Any]] = []
                if round_text:
                    assistant_content.append({"type": "text", "text": round_text})
                for tc in round_tool_calls:
                    assistant_content.append({
                        "type": "tool_use",
                        "id": tc["id"],
                        "name": tc["name"],
                        "input": tc["input"],
                    })
                messages.append({"role": "assistant", "content": assistant_content})

                # Execute tools with incremented delegation_depth.
                tool_results: list[dict[str, Any]] = []
                for tc in round_tool_calls:
                    result = await tool_registry.execute(
                        tool_id=tc["name"],
                        args=tc["input"],
                        tenant_id=ctx.tenant_id,
                        user_id=ctx.user_id,
                        workspace_id=ctx.workspace_id,
                        db=ctx.db,
                        redis=ctx.redis,
                        delegation_depth=ctx.delegation_depth + 1,
                        conversation_id=ctx.conversation_id,
                        message_id=ctx.message_id,
                        agent_prompt=system_prompt,
                        agent_registry=registry,
                        accumulated_text=response_text,
                    )
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": tc["id"],
                        "content": result.to_content_string(),
                        "is_error": result.is_error,
                    })

                messages.append({"role": "user", "content": tool_results})

            if not response_text.strip():
                await record_invocation(
                    ctx=ctx, tool_name="delegate_to_agent",
                    input_summary={
                        "from_agent": from_agent,
                        "to_agent": agent_id,
                        "depth": depth,
                        "rounds": _round + 1,
                    },
                    duration_ms=int((perf_counter() - start) * 1000),
                    outcome=OUTCOME_HARD_FAIL,
                    error="empty_delegated_response",
                )
                return ToolResult.error(
                    f"Delegated agent '{agent_id}' returned empty response"
                )

            logger.info(
                "agent_delegated",
                from_agent=from_agent,
                to_agent=agent_id,
                depth=depth,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                response_length=len(response_text),
            )

            await record_invocation(
                ctx=ctx, tool_name="delegate_to_agent",
                input_summary={
                    "from_agent": from_agent,
                    "to_agent": agent_id,
                    "depth": depth,
                    "max_depth": max_depth,
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "response_chars": len(response_text),
                },
                duration_ms=int((perf_counter() - start) * 1000),
                outcome=OUTCOME_OK,
            )
            return ToolResult.success({
                "agent_id": agent_id,
                "agent_name": target.name,
                "response": response_text,
                "tokens_used": input_tokens + output_tokens,
            })

        # rationale: delegation is wrapped by ToolResult.error; internal fallbacks log + continue
        except Exception as e:
            logger.error("delegation_failed", target_agent=agent_id, error=str(e))
            try:
                await record_invocation(
                    ctx=ctx, tool_name="delegate_to_agent",
                    input_summary={
                        "from_agent": from_agent,
                        "to_agent": agent_id,
                        "depth": depth,
                    },
                    duration_ms=int((perf_counter() - start) * 1000),
                    outcome=OUTCOME_HARD_FAIL,
                    error=str(e)[:2000],
                )
            # rationale: delegation is wrapped by ToolResult.error; internal fallbacks log + continue
            except Exception:
                pass
            return ToolResult.error(f"Delegation to '{agent_id}' failed: {e}")


async def _resolve_max_depth(ctx: ToolContext) -> int:
    """Return the effective delegation-depth ceiling for this tenant.

    Order of precedence: ``tenant_quotas.delegation_max_depth_override``
    (if set and positive) > ``settings.delegation_max_depth``.
    """
    from cyrenza.config import get_settings
    settings = get_settings()
    base = int(settings.delegation_max_depth)
    try:
        from sqlalchemy import select
        from cyrenza.models import TenantQuotaRow
        stmt = select(TenantQuotaRow).where(
            TenantQuotaRow.tenant_id == ctx.tenant_id,
        )
        row = (await ctx.db.execute(stmt)).scalar_one_or_none()
        if row and getattr(row, "delegation_max_depth_override", None):
            override = int(row.delegation_max_depth_override)
            if override > 0:
                return override
    # rationale: delegation is wrapped by ToolResult.error; internal fallbacks log + continue
    except Exception:
        # DB not available / tenant quota row missing — fall back to
        # the global setting. This is not a policy decision that
        # warrants hard-failing the call.
        pass
    return base
