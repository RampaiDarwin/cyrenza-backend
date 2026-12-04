"""
LLM provider abstraction. Each provider implements the same interface.
The pipeline doesn't know or care which provider is active.
"""

from __future__ import annotations

import asyncio
import json
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import structlog

from cyrenza.config import get_settings
from cyrenza.llm.registry import ModelInfo, get_fallback_models

logger = structlog.get_logger(__name__)


# =============================================================================
# Unified stream event types — provider-agnostic
# =============================================================================

@dataclass
class StreamEvent:
    """Normalized event emitted by all providers."""
    type: str  # content_block_start, content_block_delta, content_block_stop, message_delta


@dataclass
class BlockStart(StreamEvent):
    block_type: str  # "text", "thinking", "tool_use"
    block_id: str = ""
    tool_name: str = ""

    def __init__(self, block_type: str, block_id: str = "", tool_name: str = ""):
        super().__init__(type="content_block_start")
        self.block_type = block_type
        self.block_id = block_id
        self.tool_name = tool_name


@dataclass
class BlockDelta(StreamEvent):
    delta_type: str  # "text_delta", "thinking_delta", "input_json_delta", "signature_delta"
    text: str = ""
    thinking: str = ""
    partial_json: str = ""
    signature: str = ""

    def __init__(self, delta_type: str, **kwargs):
        super().__init__(type="content_block_delta")
        self.delta_type = delta_type
        self.text = kwargs.get("text", "")
        self.thinking = kwargs.get("thinking", "")
        self.partial_json = kwargs.get("partial_json", "")
        self.signature = kwargs.get("signature", "")


@dataclass
class BlockStop(StreamEvent):
    def __init__(self):
        super().__init__(type="content_block_stop")


@dataclass
class MessageEnd(StreamEvent):
    stop_reason: str = "end_turn"  # "end_turn", "tool_use", "max_tokens"
    input_tokens: int = 0
    output_tokens: int = 0
    usage_reported: bool = False
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    provider_request_id: str | None = None

    def __init__(self, stop_reason: str = "end_turn", input_tokens: int = 0, output_tokens: int = 0,
                 *, usage_reported: bool | None = None, cache_read_tokens: int = 0, cache_write_tokens: int = 0,
                 provider_request_id: str | None = None):
        super().__init__(type="message_delta")
        self.stop_reason = stop_reason
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.usage_reported = bool(input_tokens or output_tokens) if usage_reported is None else usage_reported
        self.cache_read_tokens = cache_read_tokens
        self.cache_write_tokens = cache_write_tokens
        self.provider_request_id = provider_request_id


# =============================================================================
# Provider protocol
# =============================================================================

class LLMProvider(ABC):
    """
    Interface for LLM providers. Each yields normalized StreamEvents.
    """

    _client: Any

    @property
    @abstractmethod
    def name(self) -> str: ...

    @abstractmethod
    def stream(
        self,
        model: ModelInfo,
        # Tier F1 — ``system_prompt`` accepts either a plain string
        # (legacy, every call site today) or a list of Anthropic-
        # shaped content blocks with optional
        # ``cache_control: {type: "ephemeral"}`` tags on the cacheable
        # prefix. Non-Anthropic providers flatten the list back to a
        # string via :func:`cyrenza.llm.cache_control.coerce_system_prompt_to_text`
        # — the cache_control metadata is silently dropped there.
        system_prompt: str | list[dict[str, Any]],
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        temperature: float,
        max_tokens: int,
        thinking_budget: int | None = None,
        thinking_effort: str | None = None,  # "high", "medium", "low" — for adaptive thinking
        tool_choice: Any = None,  # Phase A3 — None | "auto" | "any" | {"type": "tool", "name": "..."}
    ) -> AsyncIterator[StreamEvent]: ...

    async def close(self) -> None:
        """Release the persistent provider transport, if one was created."""
        client = getattr(self, "_client", None)
        self._client = None
        if client is None:
            return
        close = getattr(client, "close", None)
        if close is None:
            return
        result = close()
        if asyncio.iscoroutine(result):
            await result


# =============================================================================
# Anthropic provider
# =============================================================================

class AnthropicProvider(LLMProvider):
    def __init__(self):
        self._client = None

    def _get_client(self):
        if self._client is None:
            import anthropic
            settings = get_settings()
            if (settings.anthropic_transport or "api").strip().lower() == "bedrock":
                # Claude via Amazon Bedrock — the AWS Activate credits path.
                # Auth comes from the standard AWS credential chain (env vars /
                # shared config); needs the SDK's bedrock extra (boto3/botocore).
                self._client = anthropic.AsyncAnthropicBedrock(
                    aws_region=settings.aws_region or "us-east-1",
                    max_retries=0,
                )
            else:
                self._client = anthropic.AsyncAnthropic(
                    api_key=settings.anthropic_api_key, max_retries=0,
                )
        return self._client

    @property
    def name(self) -> str:
        return "anthropic"

    def wire_model_id(self, model: ModelInfo) -> str:
        settings = get_settings()
        if (settings.anthropic_transport or "api").strip().lower() != "bedrock" or not settings.bedrock_model_id:
            return model.model_id
        if "haiku" in model.model_id.lower():
            return settings.bedrock_model_id_background or settings.bedrock_model_id
        if "opus" in model.model_id.lower():
            return settings.bedrock_model_id_expert or settings.bedrock_model_id
        return settings.bedrock_model_id

    async def stream(
        self,
        model: ModelInfo,
        system_prompt: str | list[dict[str, Any]],
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        temperature: float,
        max_tokens: int,
        thinking_budget: int | None = None,
        thinking_effort: str | None = None,
        tool_choice: Any = None,
    ) -> AsyncIterator[StreamEvent]:
        client = self._get_client()

        model_id = self.wire_model_id(model)

        # Tier F1 — system_prompt may be a block-list with
        # ``cache_control`` tags. Anthropic accepts both shapes on
        # the ``system`` kwarg; the SDK forwards the list verbatim.
        # 2026-06-14 (north-star pillar 5): split the stable agent
        # prefix from the per-turn ## CONTEXT block and tag each with
        # ephemeral cache_control so multi-round loops + repeat turns
        # reuse the prefix at ~10% cost instead of re-billing the full
        # prompt every round. Anthropic API + Bedrock both honor it;
        # a plain string comes back unchanged when nothing qualifies.
        from cyrenza.llm.cache_control import cacheable_system_blocks
        kwargs: dict[str, Any] = {
            "model": model_id,
            "max_tokens": max_tokens,
            "system": cacheable_system_blocks(system_prompt),
            "messages": messages,
        }

        # Thinking configuration — two modes:
        #
        # 1. ADAPTIVE (Opus 4.6, Sonnet 4.6): Claude decides when and how much
        #    to think based on problem complexity. We signal effort level per round.
        #    This preserves prompt cache (consistent thinking type across rounds)
        #    and lets the model skip thinking on trivial status or retrieval rounds.
        #
        # 2. FIXED BUDGET (older models: Opus 4, Sonnet 4, Haiku 4.5): Uses
        #    budget_tokens to cap thinking. max_tokens must cover both thinking
        #    and visible output.
        if model.supports_thinking and (thinking_budget or thinking_effort):
            if model.supports_adaptive_thinking:
                # Adaptive thinking — model self-allocates reasoning depth.
                # CRITICAL: max_tokens still covers both thinking + visible output.
                # The model may use 10-20K thinking tokens, leaving too little for
                # the actual response. Set max_tokens high enough to accommodate both.
                # The model's own max_output_tokens is the hard ceiling.
                kwargs["thinking"] = {"type": "adaptive"}
                effort = thinking_effort or "high"
                kwargs["output_config"] = {"effort": effort}
                kwargs["max_tokens"] = min(max_tokens * 3, model.max_output_tokens)
            else:
                # Fixed budget — older models
                if thinking_budget:
                    kwargs["thinking"] = {
                        "type": "enabled",
                        "budget_tokens": thinking_budget,
                    }
                    # max_tokens covers both thinking + output — add budget on top
                    kwargs["max_tokens"] = max_tokens + thinking_budget
        # Anthropic SDK 1.x removed ``temperature`` from the Messages stream
        # contract. Sending it now fails before any request reaches either the
        # direct API or Bedrock. Cyrenza retains the provider-neutral argument
        # for OpenAI/Google, but Anthropic uses its supported thinking/output
        # controls and otherwise relies on the model default.

        if tools:
            kwargs["tools"] = tools
            # Phase A3 — tool_choice is only meaningful when tools
            # are present. Accepts the Anthropic shape directly:
            #   "auto" | "any" | {"type": "tool", "name": "foo"}
            # A bare None (the default) maps to "auto" implicitly by
            # Anthropic so we just skip the kwarg.
            if tool_choice is not None:
                if isinstance(tool_choice, str):
                    kwargs["tool_choice"] = {"type": tool_choice}
                else:
                    kwargs["tool_choice"] = tool_choice

        async with client.messages.stream(**kwargs) as stream:
            async for event in stream:
                if event.type == "content_block_start":
                    cb = event.content_block
                    if cb.type == "thinking":
                        yield BlockStart("thinking")
                    elif cb.type == "text":
                        yield BlockStart("text")
                    elif cb.type == "tool_use":
                        yield BlockStart("tool_use", block_id=cb.id, tool_name=cb.name)

                elif event.type == "content_block_delta":
                    d = event.delta
                    if d.type == "thinking_delta":
                        yield BlockDelta("thinking_delta", thinking=d.thinking)
                    elif d.type == "signature_delta":
                        yield BlockDelta("signature_delta", signature=d.signature)
                    elif d.type == "text_delta":
                        yield BlockDelta("text_delta", text=d.text)
                    elif d.type == "input_json_delta":
                        yield BlockDelta("input_json_delta", partial_json=d.partial_json)

                elif event.type == "content_block_stop":
                    yield BlockStop()

                elif event.type == "message_delta":
                    sr = getattr(event.delta, "stop_reason", "end_turn") or "end_turn"
                    pass  # Usage emitted after stream ends

            final = await stream.get_final_message()
            sr = final.stop_reason or "end_turn"
            # Tier F1 — emit prompt-cache usage when the response
            # reports it. The Anthropic SDK exposes
            # ``usage.cache_read_input_tokens`` and
            # ``usage.cache_creation_input_tokens`` on Messages
            # requests that included a ``cache_control`` block; both
            # are zero / absent when no caching was attempted.
            try:
                cache_read = int(
                    getattr(final.usage, "cache_read_input_tokens", 0) or 0,
                )
                cache_creation = int(
                    getattr(final.usage, "cache_creation_input_tokens", 0) or 0,
                )
                if cache_read or cache_creation:
                    from cyrenza.observability.metrics import (
                        record_llm_prompt_cache,
                    )
                    record_llm_prompt_cache(
                        provider="anthropic",
                        cache_read=cache_read,
                        cache_creation=cache_creation,
                    )
            # rationale: cache-metric emission best-effort; never block
            # the primary stream completion on a metric import failure.
            except Exception:
                pass
            yield MessageEnd(
                stop_reason=sr,
                input_tokens=final.usage.input_tokens,
                output_tokens=final.usage.output_tokens,
                usage_reported=True,
                cache_read_tokens=int(getattr(final.usage, "cache_read_input_tokens", 0) or 0),
                cache_write_tokens=int(getattr(final.usage, "cache_creation_input_tokens", 0) or 0),
                provider_request_id=getattr(final, "_request_id", None),
            )


# =============================================================================
# OpenAI provider
# =============================================================================

class OpenAIProvider(LLMProvider):
    def __init__(self):
        self._client = None

    def _get_client(self):
        if self._client is None:
            import openai
            settings = get_settings()
            # Gemini free-tier via its OpenAI-compatible endpoint, keyed by
            # GOOGLE_API_KEY — one key var serves chat (here) + embeddings.
            base_url: str | None
            if (getattr(settings, "chat_provider", "") or "").strip().lower() == "gemini":
                base_url = "https://generativelanguage.googleapis.com/v1beta/openai/"
                api_key = settings.google_api_key or ""
            else:
                # When openai_base_url is set (Ollama / Groq / OpenRouter / any
                # OpenAI-compatible endpoint), target it instead of
                # api.openai.com. Local endpoints ignore the key but the SDK
                # requires a non-empty one, so fall back to a placeholder.
                base_url = (settings.openai_base_url or "").strip() or None
                api_key = settings.openai_api_key or ("local" if base_url else "")
            self._client = openai.AsyncOpenAI(api_key=api_key, base_url=base_url, max_retries=0)
        return self._client

    @property
    def name(self) -> str:
        return "openai"

    async def stream(
        self,
        model: ModelInfo,
        system_prompt: str | list[dict[str, Any]],
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        temperature: float,
        max_tokens: int,
        thinking_budget: int | None = None,
        thinking_effort: str | None = None,
        tool_choice: Any = None,
    ) -> AsyncIterator[StreamEvent]:
        client = self._get_client()

        # Tier F1 — OpenAI has no Anthropic-style cache_control. When
        # the caller passes a block-list shape, collapse it to a plain
        # string at the edge. Cache-control metadata is silently
        # dropped — the text survives.
        from cyrenza.llm.cache_control import coerce_system_prompt_to_text
        system_prompt = coerce_system_prompt_to_text(system_prompt)

        # Convert Anthropic format → OpenAI format
        oai_messages = _anthropic_to_openai_messages(system_prompt, messages)
        oai_tools = _anthropic_to_openai_tools(tools) if tools else None

        # Detect o-series reasoning models
        # OpenAI's reasoning + GPT-5 family all reject `max_tokens` and
        # require `max_completion_tokens` instead. o3 / o4 also use
        # reasoning_effort in lieu of temperature.
        is_reasoning_model = model.model_id.startswith(("o3", "o4"))
        is_gpt5_family = model.model_id.startswith("gpt-5")
        uses_max_completion_tokens = is_reasoning_model or is_gpt5_family

        kwargs: dict[str, Any] = {
            "model": model.model_id,
            "messages": oai_messages,
            "stream": True,
            "stream_options": {"include_usage": True},
        }

        if is_reasoning_model:
            # o-series uses reasoning_effort, not temperature.
            if thinking_budget:
                from cyrenza.config import get_settings as _get_settings
                _max_cap = _get_settings().max_thinking_budget
                ratio = thinking_budget / _max_cap if _max_cap > 0 else 0.5
                if ratio >= 0.6:
                    kwargs["reasoning_effort"] = "high"
                elif ratio >= 0.2:
                    kwargs["reasoning_effort"] = "medium"
                else:
                    kwargs["reasoning_effort"] = "low"
            else:
                kwargs["reasoning_effort"] = "medium"
        else:
            # GPT-5 family + non-reasoning models still take temperature.
            kwargs["temperature"] = temperature

        if uses_max_completion_tokens:
            # Reasoning families (o-series + GPT-5) spend tokens on hidden
            # reasoning before any visible output, so a tiny budget gets
            # consumed entirely by reasoning and the call errors with
            # "Could not finish the message because max_tokens ... was
            # reached". The 1-token health probe hit exactly this and
            # mis-marked the only live provider unhealthy. Floor the
            # completion budget so reasoning always has room to finish,
            # capped at the model's hard ceiling.
            _ceiling = model.max_output_tokens or 8192
            kwargs["max_completion_tokens"] = max(max_tokens, min(2048, _ceiling))
        else:
            kwargs["max_tokens"] = max_tokens

        if oai_tools:
            kwargs["tools"] = oai_tools
            # Phase A3 — translate Anthropic-shape tool_choice to OpenAI's.
            # Anthropic "any"    → OpenAI "required"
            # Anthropic "auto"   → OpenAI "auto"
            # Anthropic {type: tool, name: X} → OpenAI {type: function, function: {name: X}}
            if tool_choice is not None:
                if tool_choice == "any":
                    kwargs["tool_choice"] = "required"
                elif tool_choice == "auto":
                    kwargs["tool_choice"] = "auto"
                elif (
                    isinstance(tool_choice, dict)
                    and tool_choice.get("type") == "tool"
                ):
                    kwargs["tool_choice"] = {
                        "type": "function",
                        "function": {"name": tool_choice.get("name", "")},
                    }

        raw_stream = await client.chat.completions.create(**kwargs)

        # Phase 3 — incremental tool-call deltas.
        #
        # OpenAI streams a tool call's JSON arguments in pieces
        # (``delta.tool_calls[].function.arguments`` arrives over
        # several chunks). The pre-fix loop hoarded those strings in
        # ``tool_calls_buffer[idx]["args"]`` and flushed one big
        # ``input_json_delta`` only when ``finish_reason`` fired. That
        # meant the agentic loop could not render a progressive
        # ``input_json_delta`` stream the way the Anthropic provider
        # does, and it added end-of-turn latency equal to the
        # arguments' serialisation size. Now we emit ``BlockStart``
        # on first-sighting of each tool_call index (once its name
        # is known) and ``BlockDelta`` for every ``arguments``
        # fragment, preserving observable stream parity.
        tool_calls_buffer: dict[int, dict[str, Any]] = {}
        input_tokens = 0
        output_tokens = 0
        usage_reported = False
        cache_read_tokens = 0
        text_started = False
        had_tool_calls = False

        try:
            async for chunk in raw_stream:
                choice = chunk.choices[0] if chunk.choices else None

                if choice and choice.delta:
                    delta = choice.delta

                    # Text content
                    if delta.content:
                        if not text_started:
                            yield BlockStart("text")
                            text_started = True
                        yield BlockDelta("text_delta", text=delta.content)

                    # Tool calls — incremental
                    if delta.tool_calls:
                        if text_started:
                            yield BlockStop()
                            text_started = False
                        for tc in delta.tool_calls:
                            idx = tc.index
                            entry = tool_calls_buffer.get(idx)
                            if entry is None:
                                entry = {
                                    "id": tc.id or f"call_{idx}",
                                    "name": "",
                                    "started": False,
                                    # Buffer arguments that arrive before the
                                    # name does — OpenAI *usually* sends name
                                    # first but we cannot rely on it.
                                    "pending_args": "",
                                }
                                tool_calls_buffer[idx] = entry
                            if tc.id and not entry["id"]:
                                entry["id"] = tc.id
                            if tc.function:
                                if tc.function.name:
                                    entry["name"] = tc.function.name
                                # Open the tool_use block the moment we know
                                # the name. All subsequent argument fragments
                                # for this index flow as BlockDelta.
                                if not entry["started"] and entry["name"]:
                                    yield BlockStart(
                                        "tool_use",
                                        block_id=entry["id"],
                                        tool_name=entry["name"],
                                    )
                                    entry["started"] = True
                                    # Flush any arguments that arrived before
                                    # the name did (rare but legal).
                                    if entry["pending_args"]:
                                        yield BlockDelta(
                                            "input_json_delta",
                                            partial_json=entry["pending_args"],
                                        )
                                        entry["pending_args"] = ""
                                if tc.function.arguments:
                                    if entry["started"]:
                                        yield BlockDelta(
                                            "input_json_delta",
                                            partial_json=tc.function.arguments,
                                        )
                                    else:
                                        entry["pending_args"] += tc.function.arguments

                    # Finish
                    if choice.finish_reason:
                        if text_started:
                            yield BlockStop()
                            text_started = False

                        # Close every open (or still-pending) tool block.
                        had_tool_calls = bool(tool_calls_buffer)
                        for entry in tool_calls_buffer.values():
                            if not entry["started"]:
                                # Name never arrived — emit best-effort
                                # open + any buffered args so the caller
                                # still sees a structurally valid block.
                                #
                                # 2026-05-10 — when OpenAI's API doesn't
                                # deliver the function name before
                                # finish_reason fires, ``entry["name"]``
                                # is empty. Emitting tool_name="" downstream
                                # produces "Tool" cards on the FE
                                # post-stream (the FE humanises the empty
                                # string to its worst fallback). Try one
                                # last buffered-args parse to recover the
                                # name from the arguments JSON when the
                                # provider streamed args before name;
                                # otherwise log loudly so the next session
                                # is diagnosable from logs alone.
                                recovered_name = entry.get("name") or ""
                                if not recovered_name and entry.get("pending_args"):
                                    try:
                                        import json as _json
                                        args_obj = _json.loads(
                                            entry["pending_args"]
                                        )
                                        # Some agents include a ``_tool_name``
                                        # hint in their function args as a
                                        # belt-and-suspenders. Cheap to look.
                                        if isinstance(args_obj, dict):
                                            recovered_name = (
                                                args_obj.get("_tool_name")
                                                or ""
                                            )
                                    # rationale: best-effort recovery; bad JSON falls through
                                    except Exception:
                                        pass
                                if not recovered_name:
                                    # Explicit telemetry so the next "Tool"
                                    # x N session is diagnosable from logs.
                                    logger.warning(
                                        "openai_tool_name_missing_at_finish",
                                        block_id=entry.get("id"),
                                        pending_args_len=len(
                                            entry.get("pending_args") or ""
                                        ),
                                    )
                                yield BlockStart(
                                    "tool_use",
                                    block_id=entry["id"],
                                    tool_name=recovered_name,
                                )
                                entry["started"] = True
                                if entry["pending_args"]:
                                    yield BlockDelta(
                                        "input_json_delta",
                                        partial_json=entry["pending_args"],
                                    )
                                    entry["pending_args"] = ""
                            yield BlockStop()
                        tool_calls_buffer.clear()

                # Usage
                if chunk.usage:
                    usage_reported = True
                    input_tokens = getattr(chunk.usage, "prompt_tokens", 0) or 0
                    output_tokens = getattr(chunk.usage, "completion_tokens", 0) or 0
                    cache_read_tokens = int(getattr(getattr(chunk.usage, "prompt_tokens_details", None), "cached_tokens", 0) or 0)

            sr = "tool_use" if had_tool_calls else "end_turn"
            yield MessageEnd(stop_reason=sr, input_tokens=input_tokens, output_tokens=output_tokens,
                             usage_reported=usage_reported, cache_read_tokens=cache_read_tokens,
                             provider_request_id=getattr(getattr(raw_stream, "response", None), "headers", {}).get("x-request-id"))

        finally:
            close = getattr(raw_stream, "close", None) or getattr(raw_stream, "aclose", None)
            if close is not None:
                await close()

# =============================================================================
# Google Gemini provider
# =============================================================================

class GoogleProvider(LLMProvider):
    def __init__(self):
        self._client = None

    def _get_client(self):
        if self._client is None:
            settings = get_settings()
            try:
                from google import genai
                self._client = genai.Client(
                    api_key=settings.google_api_key,
                    http_options={
                        "base_url": "https://generativelanguage.googleapis.com",
                        "retry_options": {"attempts": 1},
                    },
                )
            except ImportError:
                pass  # Will use REST fallback
        return self._client

    @property
    def name(self) -> str:
        return "google"

    async def stream(
        self,
        model: ModelInfo,
        system_prompt: str | list[dict[str, Any]],
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        temperature: float,
        max_tokens: int,
        thinking_budget: int | None = None,
        thinking_effort: str | None = None,
        tool_choice: Any = None,
    ) -> AsyncIterator[StreamEvent]:
        """
        Stream from Gemini via the google-genai SDK.
        Falls back to REST API via httpx if SDK unavailable.

        ``tool_choice`` (Phase A3) — Gemini's equivalent is
        ``tool_config.function_calling_config.mode`` with values
        ``AUTO`` | ``ANY`` | ``NONE``. Anthropic "any" → Gemini "ANY";
        a specific tool pick is expressed via
        ``allowed_function_names``.
        """
        # Tier F1 — Google has no Anthropic-style cache_control
        # mechanism we use here (context caching is a separate API
        # per follow-up plan). Collapse block-list to plain string
        # at the edge; cache_control metadata dropped.
        from cyrenza.llm.cache_control import coerce_system_prompt_to_text
        system_prompt = coerce_system_prompt_to_text(system_prompt)

        try:
            from google.genai import types

            client = self._get_client()
            if not client:
                raise ImportError("google-genai not available")

            # Convert messages to Gemini format
            gemini_contents = _anthropic_to_gemini_contents(messages)

            # Build tool declarations
            gemini_tools = None
            if tools:
                gemini_tools = _anthropic_to_gemini_tools(tools)

            # Phase A3 — translate Anthropic-shape tool_choice to Gemini's.
            gemini_tool_config = None
            if gemini_tools and tool_choice is not None:
                try:
                    if tool_choice == "any":
                        gemini_tool_config = types.ToolConfig(
                            function_calling_config=types.FunctionCallingConfig(
                                mode=types.FunctionCallingConfigMode.ANY,
                            )
                        )
                    elif tool_choice == "auto":
                        gemini_tool_config = types.ToolConfig(
                            function_calling_config=types.FunctionCallingConfig(
                                mode=types.FunctionCallingConfigMode.AUTO,
                            )
                        )
                    elif (
                        isinstance(tool_choice, dict)
                        and tool_choice.get("type") == "tool"
                        and tool_choice.get("name")
                    ):
                        gemini_tool_config = types.ToolConfig(
                            function_calling_config=types.FunctionCallingConfig(
                                mode=types.FunctionCallingConfigMode.ANY,
                                allowed_function_names=[tool_choice["name"]],
                            )
                        )
                # rationale: provider error surfaced to the fallback chain; catch-all is the last stop before AllProvidersFailedError
                except Exception:
                    # If the types module doesn't accept these shapes on
                    # this google-genai version, fall back to default.
                    gemini_tool_config = None

            config = types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=temperature,
                max_output_tokens=max_tokens,
                tools=gemini_tools,
                tool_config=gemini_tool_config,
            )

            input_tokens = 0
            output_tokens = 0
            usage_reported = False
            text_started = False
            had_tool_calls = False

            response_stream = await client.aio.models.generate_content_stream(
                model=model.model_id,
                contents=gemini_contents,
                config=config,
            )
            async for chunk in response_stream:
                if chunk.text:
                    if not text_started:
                        yield BlockStart("text")
                        text_started = True
                    yield BlockDelta("text_delta", text=chunk.text)

                # Tool calls from Gemini
                if chunk.candidates and chunk.candidates[0].content:
                    for part in chunk.candidates[0].content.parts:
                        if hasattr(part, "function_call") and part.function_call:
                            if text_started:
                                yield BlockStop()
                                text_started = False
                            fc = part.function_call
                            args_json = json.dumps(dict(fc.args)) if fc.args else "{}"
                            yield BlockStart("tool_use", block_id=fc.name, tool_name=fc.name)
                            yield BlockDelta("input_json_delta", partial_json=args_json)
                            yield BlockStop()
                            had_tool_calls = True

                if chunk.usage_metadata:
                    usage_reported = True
                    input_tokens = chunk.usage_metadata.prompt_token_count or 0
                    output_tokens = chunk.usage_metadata.candidates_token_count or 0

            if text_started:
                yield BlockStop()

            sr = "tool_use" if had_tool_calls else "end_turn"
            yield MessageEnd(stop_reason=sr, input_tokens=input_tokens, output_tokens=output_tokens,
                             usage_reported=usage_reported)

        except ImportError:
            # Fallback: use REST API via httpx
            async for event in self._stream_via_rest(model, system_prompt, messages, tools, temperature, max_tokens):
                yield event

    async def _stream_via_rest(
        self, model: ModelInfo, system_prompt: str, messages: list[dict], tools: list[dict] | None,
        temperature: float, max_tokens: int,
    ) -> AsyncIterator[StreamEvent]:
        """Fallback REST streaming for Gemini when SDK not installed.

        Phase 3 — tool-call parity with the SDK path. The pre-fix
        fallback took ``tools`` but silently dropped them, so any
        agent whose round needed a tool call while the SDK was
        unavailable produced only text. Now the body carries
        ``tools`` (REST JSON shape) and the SSE loop parses
        ``functionCall`` parts alongside text, emitting the same
        BlockStart / BlockDelta / BlockStop / MessageEnd sequence
        the agentic loop expects.
        """
        import httpx

        settings = get_settings()
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model.model_id}:streamGenerateContent"

        # Native tool-protocol parity with the SDK path — reuse the same
        # converter, then re-key to the REST camelCase shape.
        gemini_contents = _gemini_contents_to_rest(
            _anthropic_to_gemini_contents(messages)
        )

        body: dict[str, Any] = {
            "contents": gemini_contents,
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
        }
        if tools:
            # REST shape differs from SDK: dict, not types.Tool.
            gemini_tools_rest = _anthropic_to_gemini_tools_rest(tools)
            if gemini_tools_rest:
                body["tools"] = gemini_tools_rest

        input_tokens = 0
        output_tokens = 0
        usage_reported = False
        text_started = False
        had_tool_calls = False

        async with httpx.AsyncClient(timeout=120) as client:
            async with client.stream(
                "POST", url, json=body, params={"key": settings.google_api_key, "alt": "sse"},
            ) as response:
                async for line in response.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    try:
                        data = json.loads(line[6:])
                    except json.JSONDecodeError:
                        continue

                    candidates = data.get("candidates", [])
                    if candidates:
                        parts = candidates[0].get("content", {}).get("parts", [])
                        for part in parts:
                            if "text" in part and part["text"]:
                                if not text_started:
                                    yield BlockStart("text")
                                    text_started = True
                                yield BlockDelta("text_delta", text=part["text"])
                            elif "functionCall" in part and part["functionCall"]:
                                fc = part["functionCall"]
                                name = fc.get("name") or ""
                                args = fc.get("args") or {}
                                # Close any open text block before the tool_use
                                # block opens — content-block protocol is
                                # strict about nesting.
                                if text_started:
                                    yield BlockStop()
                                    text_started = False
                                # Gemini REST does not stream tool-call JSON
                                # incrementally; the whole object arrives in
                                # one SSE frame. Emit once as a single
                                # ``input_json_delta`` so the pipeline's
                                # accumulator sees the full payload in one
                                # chunk — same observable behaviour as the
                                # SDK path.
                                yield BlockStart(
                                    "tool_use", block_id=name, tool_name=name,
                                )
                                try:
                                    args_json = json.dumps(args)
                                except (TypeError, ValueError):
                                    args_json = "{}"
                                yield BlockDelta(
                                    "input_json_delta", partial_json=args_json,
                                )
                                yield BlockStop()
                                had_tool_calls = True

                    usage = data.get("usageMetadata", {})
                    if usage:
                        usage_reported = True
                        input_tokens = usage.get("promptTokenCount", input_tokens)
                        output_tokens = usage.get("candidatesTokenCount", output_tokens)

                if text_started:
                    yield BlockStop()

        sr = "tool_use" if had_tool_calls else "end_turn"
        yield MessageEnd(stop_reason=sr, input_tokens=input_tokens, output_tokens=output_tokens,
                         usage_reported=usage_reported)


# =============================================================================
# Provider factory
# =============================================================================

_providers: dict[str, LLMProvider] = {}


def get_provider(name: str) -> LLMProvider:
    """Get or create a provider by name."""
    if name not in _providers:
        if name == "anthropic":
            _providers[name] = AnthropicProvider()
        elif name == "openai":
            _providers[name] = OpenAIProvider()
        elif name == "google":
            _providers[name] = GoogleProvider()
        else:
            raise ValueError(f"Unknown LLM provider: {name}")
    return _providers[name]


async def close_llm_providers() -> None:
    """Close and release every process-wide Assistant provider client."""
    providers = list(_providers.values())
    _providers.clear()
    for provider in providers:
        try:
            await provider.close()
        # One third-party cleanup failure must not prevent the remaining
        # provider transports from being released during shutdown.
        # rationale: shutdown cleanup is best-effort across independent providers
        except Exception as exc:
            logger.warning(
                "llm_provider_close_failed",
                provider=provider.name,
                error=str(exc)[:200],
            )


def _egress_destination(provider: LLMProvider, model: ModelInfo) -> tuple[str, str, str]:
    """Use the initialized transport, including SDK environment overrides."""
    from cyrenza.security.ai_egress import AIEgressDeniedError, endpoint_region

    if isinstance(provider, (OpenAIProvider, AnthropicProvider)):
        client = provider._get_client()
        endpoint = str(client.base_url)
        name = provider.name
        region = endpoint_region(endpoint)
        if isinstance(provider, OpenAIProvider) and region == "global" and "generativelanguage.googleapis.com/" in endpoint:
            name = "google"
        if isinstance(provider, AnthropicProvider) and isinstance(getattr(client, "aws_region", None), str):
            name = "bedrock"
            region = client.aws_region
            wire_model = provider.wire_model_id(model)
            prefix = wire_model.split(".", 1)[0]
            if prefix in {"us", "eu", "apac", "global"}:
                region = f"cross-region:{prefix}"
        return name, endpoint, region
    if isinstance(provider, GoogleProvider):
        client = provider._get_client()
        endpoint = str(client._api_client._http_options.base_url) if client is not None else "https://generativelanguage.googleapis.com"
        return "google", endpoint, endpoint_region(endpoint)
    raise AIEgressDeniedError("The model transport has no verifiable egress destination")


async def stream_model(
    provider: LLMProvider,
    model: ModelInfo,
    system_prompt: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None,
    temperature: float,
    max_tokens: int,
    thinking_budget: int | None = None,
    thinking_effort: str | None = None,
    tool_choice: Any = None,
    egress_purpose: str = "model_inference",
    egress_data_class: str = "authorized_professional_context",
) -> AsyncIterator[StreamEvent]:
    """
    Start a provider stream and consume the first event to validate connectivity.
    Returns an async iterator that yields the first event followed by the rest.
    Raises on connection failure (so callers can fall back).

    ``tool_choice`` (Phase A3): Anthropic-shape directive passed through
    to providers. When None, providers default to auto-choice. Typed as
    Any because each provider normalises it to its native shape.
    """
    from cyrenza.security.ai_egress import LOCAL_ENVIRONMENTS, authorize_ai_egress

    settings = get_settings()
    actual_provider, endpoint, region = (
        (provider.name, "", "local") if settings.environment in LOCAL_ENVIRONMENTS
        else _egress_destination(provider, model)
    )
    decision = authorize_ai_egress(
        provider=actual_provider,
        purpose=egress_purpose,
        data_class=egress_data_class,
        endpoint=endpoint,
        region=region,
    )

    from cyrenza.llm.usage import begin_attempt, finish_attempt
    from cyrenza.security.model_release import authorize_model_release

    wire_model_id = provider.wire_model_id(model) if isinstance(provider, AnthropicProvider) else model.model_id
    decision = await authorize_model_release(decision, wire_model_id)
    attempt = await begin_attempt(decision, wire_model_id, reservation_units={
        "input_tokens":model.context_window, "cache_read_tokens":model.context_window,
        "cache_write_tokens":model.context_window, "output_tokens":model.max_output_tokens, "requests":1,
    })
    usage = None
    provider_request_id = None

    async def settle(state: str) -> None:
        try:
            await finish_attempt(attempt, state=state, usage=usage, provider_request_id=provider_request_id)
        # rationale: after dispatch, any settlement failure must preserve the
        # pending receipt and must never cause another billable provider call.
        except Exception as exc:
            # The durable started receipt survives for reconciliation. Never
            # retry the provider just because settlement failed after dispatch.
            logger.error("provider_receipt_unsettled", attempt_id=getattr(attempt, "id", None), error_type=type(exc).__name__)

    def observe(event: StreamEvent) -> None:
        nonlocal usage, provider_request_id
        if isinstance(event, MessageEnd):
            provider_request_id = event.provider_request_id
        if isinstance(event, MessageEnd) and event.usage_reported:
            usage = {key: getattr(event, key) for key in (
                "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens",
            )}

    async def close_events() -> None:
        close = getattr(event_iter, "aclose", None)
        if close is not None:
            await close()

    # LLMProvider.stream has one contract: an async iterator. Keeping this
    # explicit prevents coroutine/iterator ambiguity at every call site.
    event_iter = provider.stream(
        model=model, system_prompt=system_prompt, messages=messages,
        tools=tools, temperature=temperature, max_tokens=max_tokens,
        thinking_budget=thinking_budget, thinking_effort=thinking_effort,
        tool_choice=tool_choice,
    )

    # Timeout on first event — prevents a hanging provider from blocking indefinitely
    try:
        async with asyncio.timeout(30):
            first_event = await event_iter.__anext__()
        observe(first_event)
        if isinstance(first_event, MessageEnd):
            await settle("completed")
    except BaseException as exc:
        await settle("interrupted" if isinstance(exc, asyncio.CancelledError) else "failed")
        await close_events()
        raise

    async def _chained() -> AsyncIterator[StreamEvent]:
        state = "interrupted"
        ended = isinstance(first_event, MessageEnd)
        try:
            yield first_event
            async for ev in event_iter:
                observe(ev)
                ended = ended or isinstance(ev, MessageEnd)
                if isinstance(ev, MessageEnd):
                    await settle("completed")
                yield ev
            state = "completed" if ended else "interrupted"
        # rationale: normalize any adapter failure into a failed attempt while
        # preserving its original exception for the Assistant recovery path.
        except Exception:
            state = "failed"
            raise
        finally:
            try:
                await close_events()
            finally:
                await settle(state)

    return _chained()


async def stream_with_fallback(
    model: ModelInfo,
    system_prompt: str,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None,
    temperature: float,
    max_tokens: int,
    thinking_budget: int | None = None,
    thinking_effort: str | None = None,
    tool_choice: Any = None,
    egress_purpose: str = "model_inference",
    egress_data_class: str = "authorized_professional_context",
) -> tuple[AsyncIterator[StreamEvent], ModelInfo, str]:
    """
    Stream from the primary provider with automatic fallback.
    Validates the connection by consuming the first event before returning.
    Returns (event_iterator, active_model, active_provider).

    ``tool_choice`` (Phase A3) may be ``None`` (provider default = auto),
    ``"auto"``, ``"any"``, or ``{"type": "tool", "name": "..."}``.
    Non-Anthropic providers map these to their native shape.
    """
    # Explicit deployment mapping is followed by per-attempt release and
    # egress authorization, including every fallback model.
    from cyrenza.llm.registry import live_equivalent_model
    from cyrenza.llm.usage import ProviderAccountingUnavailableError
    from cyrenza.observability.circuit_breaker import CircuitOpenError, get_breaker
    from cyrenza.observability.metrics import record_provider_error, record_provider_fallback
    from cyrenza.observability.tracing import start_span as _start_span
    from cyrenza.security.ai_egress import AIEgressDeniedError

    model = live_equivalent_model(model)

    provider = get_provider(model.provider)
    # 2026-06-11 — breaker keyed per (provider, MODEL): in deployment-spread
    # mode every Azure deployment shares provider="openai"; a provider-only
    # key let one deployment's 429 open the breaker for the whole endpoint,
    # short-circuiting the very fallbacks the spread exists for.
    breaker = get_breaker(f"llm:{model.provider}:{model.model_id}")

    # PR-I4: one span per stream_with_fallback call. Covers primary attempt,
    # retries, and fallback chain. Attributes capture the active provider
    # so operators can distinguish "primary succeeded" from "fallback
    # rescued the turn" when looking at span traces.
    _llm_span = _start_span("llm.stream", {
        "cyrenza.model_id": model.model_id,
        "cyrenza.primary_provider": model.provider,
        "cyrenza.max_tokens": max_tokens,
    })

    def _set_active(provider_name: str, model_id: str, outcome: str) -> None:
        if _llm_span is None:
            return
        _llm_span.set_attribute("cyrenza.active_provider", provider_name)
        _llm_span.set_attribute("cyrenza.active_model_id", model_id)
        _llm_span.set_attribute("cyrenza.outcome", outcome)

    egress_denials: list[str] = []
    provider_failure_seen = False
    try:
        try:
            events = await breaker.call(
                stream_model, provider, model, system_prompt, messages, tools,
                temperature, max_tokens, thinking_budget=thinking_budget,
                thinking_effort=thinking_effort, tool_choice=tool_choice,
                egress_purpose=egress_purpose,
                egress_data_class=egress_data_class,
            )
            _set_active(model.provider, model.model_id, "primary")
            return events, model, model.provider
        except ProviderAccountingUnavailableError:
            raise
        except AIEgressDeniedError:
            egress_denials.append(model.provider)
            logger.warning(
                "provider_egress_denied",
                provider=model.provider,
                model=model.model_id,
            )
        except CircuitOpenError:
            provider_failure_seen = True
            logger.warning("circuit_open_skipping_retries", provider=model.provider)
            # Skip retries — go straight to fallback chain
        # rationale: provider error surfaced to the fallback chain; catch-all is the last stop before AllProvidersFailedError
        except Exception as primary_error:
            provider_failure_seen = True
            record_provider_error(model.provider)
            logger.warning("primary_provider_failed", provider=model.provider,
                            error=str(primary_error))

            # Exponential backoff retry
            settings = get_settings()
            for attempt in range(settings.llm_retry_max_attempts):
                delay = settings.llm_retry_base_delay * (2 ** attempt)
                await asyncio.sleep(delay)
                try:
                    events = await breaker.call(
                        stream_model, provider, model, system_prompt, messages,
                        tools, temperature, max_tokens, thinking_budget=thinking_budget,
                        thinking_effort=thinking_effort, tool_choice=tool_choice,
                        egress_purpose=egress_purpose,
                        egress_data_class=egress_data_class,
                    )
                    logger.info("retry_succeeded", attempt=attempt + 1, delay_s=delay)
                    _set_active(model.provider, model.model_id, "retry")
                    return events, model, model.provider
                except ProviderAccountingUnavailableError:
                    raise
                except AIEgressDeniedError:
                    egress_denials.append(model.provider)
                    break
                except CircuitOpenError:
                    break  # Circuit opened during retries — fall through to fallback
                # rationale: provider error surfaced to the fallback chain; catch-all is the last stop before AllProvidersFailedError
                except Exception:
                    if attempt == settings.llm_retry_max_attempts - 1:
                        break

        # Walk fallback chain (circuit breaker per provider). Map each fallback
        # through live_equivalent_model so a redirect mode (chat_provider=gemini
        # or local_model) doesn't try OpenAI model ids against the redirected
        # endpoint — they 404 there ("models/gpt-5.4-mini is not found"). Dedup
        # so we never retry the model that just failed as its own "fallback":
        # in redirect mode every entry collapses to the one live model, so the
        # chain empties and we fail cleanly instead of looping on 404s.
        _tried_models = {model.model_id}
        for _raw_fallback in get_fallback_models(model.provider):
            fallback_model = live_equivalent_model(_raw_fallback)
            if fallback_model.model_id in _tried_models:
                continue
            _tried_models.add(fallback_model.model_id)
            fb_breaker = get_breaker(
                f"llm:{fallback_model.provider}:{fallback_model.model_id}"
            )
            try:
                fb_provider = get_provider(fallback_model.provider)
                logger.warning(
                    "falling_back",
                    from_provider=model.provider,
                    to_provider=fallback_model.provider,
                    to_model=fallback_model.model_id,
                )
                record_provider_fallback(model.provider, fallback_model.provider)
                events = await fb_breaker.call(
                    stream_model, fb_provider, fallback_model, system_prompt,
                    messages, tools, temperature, max_tokens,
                    thinking_budget=thinking_budget if fallback_model.supports_thinking else None,
                    thinking_effort=thinking_effort if fallback_model.supports_thinking else None,
                    tool_choice=tool_choice,
                    egress_purpose=egress_purpose,
                    egress_data_class=egress_data_class,
                )
                _set_active(fallback_model.provider, fallback_model.model_id, "fallback")
                return events, fallback_model, fallback_model.provider
            except ProviderAccountingUnavailableError:
                raise
            except CircuitOpenError:
                provider_failure_seen = True
                logger.warning("fallback_circuit_open", provider=fallback_model.provider)
                continue
            except AIEgressDeniedError:
                egress_denials.append(fallback_model.provider)
                logger.warning(
                    "provider_egress_denied",
                    provider=fallback_model.provider,
                    model=fallback_model.model_id,
                )
                continue
            # rationale: provider error surfaced to the fallback chain; catch-all is the last stop before AllProvidersFailedError
            except Exception as fb_error:
                provider_failure_seen = True
                record_provider_error(fallback_model.provider)
                logger.warning("fallback_failed", provider=fallback_model.provider,
                               error=str(fb_error))
                continue

        if egress_denials and not provider_failure_seen:
            _set_active("", "", "egress_denied")
            raise AIEgressDeniedError(
                "No configured model provider is approved for this firm's "
                "current data class and region"
            )
        # All providers failed — loop exhausted without returning
        _set_active("", "", "all_providers_failed")
        from cyrenza.exceptions import AllProvidersFailedError
        raise AllProvidersFailedError(
            f"All LLM providers failed for model {model.model_id}",
            provider=model.provider,
        )
    finally:
        if _llm_span is not None:
            _llm_span.end()


# =============================================================================
# Message format adapters
# =============================================================================

def _anthropic_to_openai_messages(
    system_prompt: str, messages: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Convert Anthropic message format → OpenAI format.

    Tool history is translated to OpenAI's NATIVE function-calling
    protocol — an assistant message carrying ``tool_calls`` and one
    ``role: "tool"`` message per result, keyed by ``tool_call_id``.
    The pre-2026-05-19 implementation flattened tool_use / tool_result
    blocks to ``[Tool call: name]`` / ``[Tool result: …]`` prose, which
    discarded the call id, the arguments, and the ``is_error`` flag —
    so multi-round tool reasoning behaved differently on OpenAI than on
    Anthropic. ``is_error`` has no structural equivalent on OpenAI, so
    it is surfaced in-band as a ``[tool error]`` prefix rather than
    dropped. ``thinking`` blocks remain unsupported and are skipped.
    """
    oai_messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]

    for msg in messages:
        role = msg.get("role", "user")
        content = msg.get("content", "")

        if isinstance(content, str):
            oai_messages.append({"role": role, "content": content})
            continue
        if not isinstance(content, list):
            continue

        text_parts: list[str] = []
        tool_calls: list[dict[str, Any]] = []
        tool_result_msgs: list[dict[str, Any]] = []
        for block in content:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "text":
                text_parts.append(block.get("text", ""))
            elif btype == "tool_use":
                try:
                    arguments = json.dumps(block.get("input") or {})
                except (TypeError, ValueError):
                    arguments = "{}"
                tool_calls.append({
                    "id": block.get("id", ""),
                    "type": "function",
                    "function": {
                        "name": block.get("name", ""),
                        "arguments": arguments,
                    },
                })
            elif btype == "tool_result":
                result_text = str(block.get("content", ""))
                if block.get("is_error"):
                    result_text = f"[tool error] {result_text}"
                tool_result_msgs.append({
                    "role": "tool",
                    "tool_call_id": block.get("tool_use_id", ""),
                    "content": result_text,
                })
            # "thinking" blocks are intentionally skipped — not supported by OpenAI

        if tool_calls:
            # OpenAI requires an assistant message bearing tool_calls
            # before the matching role:"tool" messages.
            asst: dict[str, Any] = {
                "role": "assistant",
                "content": "\n".join(text_parts) if text_parts else None,
                "tool_calls": tool_calls,
            }
            oai_messages.append(asst)
            oai_messages.extend(tool_result_msgs)
        elif tool_result_msgs:
            oai_messages.extend(tool_result_msgs)
        elif text_parts:
            oai_messages.append({"role": role, "content": "\n".join(text_parts)})

    return oai_messages


def _anthropic_to_openai_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert Anthropic tool defs → OpenAI function calling format."""
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t.get("description", ""),
                "parameters": t.get("input_schema", {}),
            },
        }
        for t in tools
    ]


def _anthropic_to_gemini_contents(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert Anthropic messages → Gemini contents format.

    Tool history is translated to Gemini's NATIVE function-calling
    protocol — ``function_call`` parts under role ``model`` and
    ``function_response`` parts under role ``user``. The pre-2026-05-19
    implementation rendered tool_result blocks as ``[Tool result: …]``
    text and dropped tool_use blocks entirely, so Gemini never saw its
    own prior tool calls — strictly worse than the OpenAI path and a
    different agentic loop than Anthropic. Gemini matches a response to
    a call by function NAME (it has no call-id), so we resolve each
    ``tool_use_id`` back to the tool name via the preceding assistant
    tool_use blocks. The snake_case dict shape is what the google-genai
    SDK coerces to ``types.Content``. ``thinking`` blocks are skipped.
    """
    contents: list[dict[str, Any]] = []
    id_to_name: dict[str, str] = {}
    for msg in messages:
        role = "user" if msg.get("role") != "assistant" else "model"
        content = msg.get("content", "")
        if isinstance(content, str):
            contents.append({"role": role, "parts": [{"text": content}]})
            continue
        if not isinstance(content, list):
            continue
        parts: list[dict[str, Any]] = []
        for block in content:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "text":
                parts.append({"text": block.get("text", "")})
            elif btype == "tool_use":
                name = block.get("name", "")
                if block.get("id"):
                    id_to_name[block["id"]] = name
                parts.append({
                    "function_call": {
                        "name": name,
                        "args": block.get("input") or {},
                    }
                })
            elif btype == "tool_result":
                tu_id = block.get("tool_use_id", "")
                fn_name = id_to_name.get(tu_id, "")
                if not fn_name:
                    # Gemini matches function_response by NAME (no
                    # call-id concept). When upstream produces a
                    # tool_result without a preceding tool_use with
                    # matching id (shouldn't happen, but is unguarded),
                    # name resolution falls back to "unknown" and we
                    # log so the divergence is observable.
                    logger.warning(
                        "gemini_function_response_name_unresolved",
                        tool_use_id=tu_id,
                        known_ids=list(id_to_name.keys()),
                    )
                    fn_name = "unknown"
                key = "error" if block.get("is_error") else "output"
                parts.append({
                    "function_response": {
                        "name": fn_name,
                        "response": {key: str(block.get("content", ""))},
                    }
                })
            # "thinking" blocks are intentionally skipped — not supported by Gemini
        if parts:
            contents.append({"role": role, "parts": parts})
    return contents


def _gemini_contents_to_rest(contents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Re-key SDK-shaped Gemini contents to the REST camelCase shape
    (``function_call`` → ``functionCall``, ``function_response`` →
    ``functionResponse``). Keeps the SDK and REST fallback paths at
    tool-protocol parity from a single source of truth."""
    rest: list[dict[str, Any]] = []
    for c in contents:
        new_parts: list[dict[str, Any]] = []
        for p in c.get("parts", []):
            if "function_call" in p:
                new_parts.append({"functionCall": p["function_call"]})
            elif "function_response" in p:
                new_parts.append({"functionResponse": p["function_response"]})
            else:
                new_parts.append(p)
        rest.append({"role": c.get("role", "user"), "parts": new_parts})
    return rest


def _strip_unsupported_schema_fields(schema: Any) -> Any:
    """Recursively clean JSON Schema for Gemini compatibility.

    Strips fields Gemini rejects (additionalProperties, title, $schema)
    and fixes array schemas that are missing required 'items' definitions.
    """
    if not isinstance(schema, dict):
        return schema
    # Fields Gemini rejects
    unsupported = {"additionalProperties", "additional_properties", "$schema", "title"}
    cleaned = {k: v for k, v in schema.items() if k not in unsupported}
    # Recurse into properties
    if "properties" in cleaned and isinstance(cleaned["properties"], dict):
        cleaned["properties"] = {
            k: _strip_unsupported_schema_fields(v)
            for k, v in cleaned["properties"].items()
        }
    # Recurse into items (arrays)
    if "items" in cleaned and isinstance(cleaned["items"], dict):
        cleaned["items"] = _strip_unsupported_schema_fields(cleaned["items"])
    # Fix: array type MUST have items — Gemini rejects if missing
    if cleaned.get("type") == "array" and "items" not in cleaned:
        cleaned["items"] = {"type": "string"}
    return cleaned


def _anthropic_to_gemini_tools(tools: list[dict[str, Any]]) -> list[Any]:
    """Convert Anthropic tool defs → Gemini tool format.

    If schema cleaning fails for any tool, that tool is included without
    parameters rather than crashing the entire fallback chain.
    """
    try:
        from google.genai import types
        declarations = []
        for t in tools:
            schema = t.get("input_schema")
            try:
                if schema:
                    schema = _strip_unsupported_schema_fields(schema)
            # rationale: provider error surfaced to the fallback chain; catch-all is the last stop before AllProvidersFailedError
            except Exception:
                schema = None  # Drop schema rather than crash fallback
            declarations.append(types.FunctionDeclaration(
                name=t["name"],
                description=t.get("description", ""),
                parameters=schema,
            ))
        return [types.Tool(function_declarations=declarations)]
    except ImportError:
        return []


def _anthropic_to_gemini_tools_rest(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Phase 3 — plain-JSON variant for the REST fallback path.

    The SDK helper above returns ``google.genai.types.Tool`` objects
    which can only be serialised inside the SDK. The REST fallback
    speaks raw HTTP, so it needs the dict shape Gemini's
    ``streamGenerateContent`` accepts:
    ``[{"functionDeclarations": [{name, description, parameters}]}]``.
    Schema stripping matches the SDK path so the same tool list
    cannot pass the SDK but fail the REST fallback.
    """
    declarations: list[dict[str, Any]] = []
    for t in tools:
        schema = t.get("input_schema") or {}
        try:
            if schema:
                schema = _strip_unsupported_schema_fields(schema)
        # rationale: provider error surfaced to the fallback chain; catch-all is the last stop before AllProvidersFailedError
        except Exception:
            schema = {}  # Drop schema rather than crash fallback.
        decl: dict[str, Any] = {
            "name": t["name"],
            "description": t.get("description", ""),
        }
        if schema:
            decl["parameters"] = schema
        declarations.append(decl)
    if not declarations:
        return []
    return [{"functionDeclarations": declarations}]
