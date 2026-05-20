"""ExecutionPlan — the input to ``executor.execute``.

Encapsulates the primary model + ordered fallback chain + every
per-call knob the streaming path needs (messages, tools, tool_choice,
temperature, max_tokens, thinking_*). Pure data; the executor walks it.

Keeping the plan as a single typed object lets Phase 2's router emit
one — and Phase 6's policy loader mutate one — without each caller
growing a long kwargs list.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from cyrenza.llm.registry import ModelInfo


@dataclass(frozen=True)
class ExecutionPlan:
    """Ordered primary + fallback walk plus the prompt/tool payload."""

    primary: ModelInfo
    """First-choice model. Executor tries this + ``llm_retry_max_attempts``
    retries before walking ``fallbacks``."""

    fallbacks: tuple[ModelInfo, ...] = ()
    """Ordered tuple of fallback models to try after the primary +
    retries exhaust. Phase 1 sources this from
    ``registry.get_fallback_models(primary.provider)``; Phase 2 replaces
    that with a capability-aware router pick."""

    # --- Payload ----------------------------------------------------------
    system_prompt: str | list[dict[str, Any]] = ""
    """System prompt. Block-list shape is accepted for Anthropic-style
    cache_control; non-Anthropic providers collapse it at the edge."""

    messages: tuple[dict[str, Any], ...] = ()
    """Message history. Frozen as a tuple so the dataclass stays
    hashable. Executor converts back to list before SDK handoff."""

    tools: tuple[dict[str, Any], ...] | None = None
    """Tool schemas or ``None`` if the turn is tool-free."""

    temperature: float = 0.7
    max_tokens: int = 4096
    thinking_budget: int | None = None
    thinking_effort: str | None = None
    tool_choice: Any = None
    """Anthropic-native ``tool_choice`` (``"auto"`` / ``"any"`` /
    ``{"type": "tool", "name": ...}``). OpenAI + Google adapters translate."""

    # --- Tenancy ----------------------------------------------------------
    tenant_id: str = ""
    agent_id: str = ""
    """Phase 0 foundation fields — populated when the caller has them,
    otherwise left blank. Phase 2's router needs tenant_id for policy
    pins; until then it's threaded through for the RoutingDecision."""

    @classmethod
    def from_kwargs(
        cls,
        *,
        model: ModelInfo,
        fallbacks: list[ModelInfo] | tuple[ModelInfo, ...] = (),
        system_prompt: str | list[dict[str, Any]] = "",
        messages: list[dict[str, Any]] | tuple[dict[str, Any], ...] = (),
        tools: list[dict[str, Any]] | tuple[dict[str, Any], ...] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
        thinking_budget: int | None = None,
        thinking_effort: str | None = None,
        tool_choice: Any = None,
        tenant_id: str = "",
        agent_id: str = "",
    ) -> ExecutionPlan:
        """Convenience constructor that accepts list-shaped inputs (the
        common caller style) and freezes them to tuples internally.
        """
        return cls(
            primary=model,
            fallbacks=tuple(fallbacks),
            system_prompt=system_prompt,
            messages=tuple(messages),
            tools=tuple(tools) if tools is not None else None,
            temperature=temperature,
            max_tokens=max_tokens,
            thinking_budget=thinking_budget,
            thinking_effort=thinking_effort,
            tool_choice=tool_choice,
            tenant_id=tenant_id,
            agent_id=agent_id,
        )
