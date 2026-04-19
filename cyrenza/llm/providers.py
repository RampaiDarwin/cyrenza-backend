"""
LLM provider abstraction. Each provider implements the same interface.
The pipeline doesn't know or care which provider is active.
"""

from __future__ import annotations

import asyncio
import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, AsyncIterator

import structlog

from cyrenza.config import get_settings
from cyrenza.llm.registry import ModelInfo, get_model, get_fallback_models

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

    def __init__(self, stop_reason: str = "end_turn", input_tokens: int = 0, output_tokens: int = 0):
        super().__init__(type="message_delta")
        self.stop_reason = stop_reason
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens


# =============================================================================
# Provider protocol
# =============================================================================

class LLMProvider(ABC):
    """
    Interface for LLM providers. Each yields normalized StreamEvents.
    """

    @property
    @abstractmethod
    def name(self) -> str: ...

    @abstractmethod
    async def stream(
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
            self._client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)
        return self._client

    @property
    def name(self) -> str:
        return "anthropic"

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

        # Tier F1 — system_prompt may be a block-list with
        # ``cache_control`` tags. Anthropic accepts both shapes on
        # the ``system`` kwarg; the SDK forwards the list verbatim.
        kwargs: dict[str, Any] = {
            "model": model.model_id,
            "max_tokens": max_tokens,
            "system": system_prompt,
            "messages": messages,
        }

        # Thinking configuration — two modes:
        #
        # 1. ADAPTIVE (Opus 4.6, Sonnet 4.6): Claude decides when and how much
        #    to think based on problem complexity. We signal effort level per round.
        #    This preserves prompt cache (consistent thinking type across rounds)
        #    and lets the model skip thinking on trivial rounds (e.g. calculator calls).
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
            kwargs["temperature"] = 1  # Required by Anthropic when thinking is enabled
        else:
            kwargs["temperature"] = temperature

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
            self._client = openai.AsyncOpenAI(api_key=settings.openai_api_key)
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
        is_reasoning_model = model.model_id.startswith(("o3", "o4"))

        kwargs: dict[str, Any] = {
            "model": model.model_id,
            "messages": oai_messages,
            "stream": True,
            "stream_options": {"include_usage": True},
        }

        if is_reasoning_model:
            # o-series uses reasoning_effort, not temperature/max_tokens.
            # Map thinking_budget to effort relative to the max cap (from settings),
            # so the thresholds scale if the cap changes.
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
            kwargs["max_completion_tokens"] = max_tokens
        else:
            kwargs["temperature"] = temperature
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
        text_started = False
        had_tool_calls = False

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
                            yield BlockStart(
                                "tool_use",
                                block_id=entry["id"],
                                tool_name=entry.get("name", ""),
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
                input_tokens = getattr(chunk.usage, "prompt_tokens", 0) or 0
                output_tokens = getattr(chunk.usage, "completion_tokens", 0) or 0

        sr = "tool_use" if had_tool_calls else "end_turn"
        yield MessageEnd(stop_reason=sr, input_tokens=input_tokens, output_tokens=output_tokens)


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
                self._client = genai.Client(api_key=settings.google_api_key)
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
        settings = get_settings()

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
                                mode="ANY",
                            )
                        )
                    elif tool_choice == "auto":
                        gemini_tool_config = types.ToolConfig(
                            function_calling_config=types.FunctionCallingConfig(
                                mode="AUTO",
                            )
                        )
                    elif (
                        isinstance(tool_choice, dict)
                        and tool_choice.get("type") == "tool"
                        and tool_choice.get("name")
                    ):
                        gemini_tool_config = types.ToolConfig(
                            function_calling_config=types.FunctionCallingConfig(
                                mode="ANY",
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
                    input_tokens = chunk.usage_metadata.prompt_token_count or 0
                    output_tokens = chunk.usage_metadata.candidates_token_count or 0

            if text_started:
                yield BlockStop()

            sr = "tool_use" if had_tool_calls else "end_turn"
            yield MessageEnd(stop_reason=sr, input_tokens=input_tokens, output_tokens=output_tokens)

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

        gemini_contents = []
        for msg in messages:
            role = "user" if msg.get("role") != "assistant" else "model"
            content = msg.get("content", "")
            if isinstance(content, str):
                gemini_contents.append({"role": role, "parts": [{"text": content}]})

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
                        input_tokens = usage.get("promptTokenCount", input_tokens)
                        output_tokens = usage.get("candidatesTokenCount", output_tokens)

                if text_started:
                    yield BlockStop()

        sr = "tool_use" if had_tool_calls else "end_turn"
        yield MessageEnd(stop_reason=sr, input_tokens=input_tokens, output_tokens=output_tokens)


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


async def _validated_stream(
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
) -> AsyncIterator[StreamEvent]:
    """
    Start a provider stream and consume the first event to validate connectivity.
    Returns an async iterator that yields the first event followed by the rest.
    Raises on connection failure (so callers can fall back).

    ``tool_choice`` (Phase A3): Anthropic-shape directive passed through
    to providers. When None, providers default to auto-choice. Typed as
    Any because each provider normalises it to its native shape.
    """
    # provider.stream() is an async generator function — calling it returns
    # an async generator object directly (no await). But handle both cases
    # defensively in case a provider returns a coroutine wrapping an iterator.
    result = provider.stream(
        model, system_prompt, messages, tools, temperature, max_tokens,
        thinking_budget=thinking_budget, thinking_effort=thinking_effort,
        tool_choice=tool_choice,
    )
    if hasattr(result, "__anext__"):
        event_iter: AsyncIterator[StreamEvent] = result  # type: ignore[assignment]
    else:
        event_iter = await result  # type: ignore[misc]

    # Timeout on first event — prevents a hanging provider from blocking indefinitely
    async with asyncio.timeout(30):
        first_event = await event_iter.__anext__()  # Actually connects; raises on failure

    async def _chained() -> AsyncIterator[StreamEvent]:
        yield first_event
        async for ev in event_iter:
            yield ev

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
) -> tuple[AsyncIterator[StreamEvent], ModelInfo, str]:
    """
    Stream from the primary provider with automatic fallback.
    Validates the connection by consuming the first event before returning.
    Returns (event_iterator, active_model, active_provider).

    ``tool_choice`` (Phase A3) may be ``None`` (provider default = auto),
    ``"auto"``, ``"any"``, or ``{"type": "tool", "name": "..."}``.
    Non-Anthropic providers map these to their native shape.
    """
    from cyrenza.observability.circuit_breaker import get_breaker, CircuitOpenError
    from cyrenza.observability.metrics import record_provider_fallback, record_provider_error
    from cyrenza.observability.tracing import start_span as _start_span

    provider = get_provider(model.provider)
    breaker = get_breaker(f"llm:{model.provider}")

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

    try:
        try:
            events = await breaker.call(
                _validated_stream, provider, model, system_prompt, messages, tools,
                temperature, max_tokens, thinking_budget=thinking_budget,
                thinking_effort=thinking_effort, tool_choice=tool_choice,
            )
            _set_active(model.provider, model.model_id, "primary")
            return events, model, model.provider
        except CircuitOpenError:
            logger.warning("circuit_open_skipping_retries", provider=model.provider)
            # Skip retries — go straight to fallback chain
        # rationale: provider error surfaced to the fallback chain; catch-all is the last stop before AllProvidersFailedError
        except Exception as primary_error:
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
                        _validated_stream, provider, model, system_prompt, messages,
                        tools, temperature, max_tokens, thinking_budget=thinking_budget,
                        thinking_effort=thinking_effort, tool_choice=tool_choice,
                    )
                    logger.info("retry_succeeded", attempt=attempt + 1, delay_s=delay)
                    _set_active(model.provider, model.model_id, "retry")
                    return events, model, model.provider
                except CircuitOpenError:
                    break  # Circuit opened during retries — fall through to fallback
                # rationale: provider error surfaced to the fallback chain; catch-all is the last stop before AllProvidersFailedError
                except Exception:
                    if attempt == settings.llm_retry_max_attempts - 1:
                        break

        # Walk fallback chain (circuit breaker per provider)
        for fallback_model in get_fallback_models(model.provider):
            fb_breaker = get_breaker(f"llm:{fallback_model.provider}")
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
                    _validated_stream, fb_provider, fallback_model, system_prompt,
                    messages, tools, temperature, max_tokens,
                    thinking_budget=thinking_budget if fallback_model.supports_thinking else None,
                    thinking_effort=thinking_effort if fallback_model.supports_thinking else None,
                    tool_choice=tool_choice,
                )
                _set_active(fallback_model.provider, fallback_model.model_id, "fallback")
                return events, fallback_model, fallback_model.provider
            except CircuitOpenError:
                logger.warning("fallback_circuit_open", provider=fallback_model.provider)
                continue
            # rationale: provider error surfaced to the fallback chain; catch-all is the last stop before AllProvidersFailedError
            except Exception as fb_error:
                record_provider_error(fallback_model.provider)
                logger.warning("fallback_failed", provider=fallback_model.provider,
                               error=str(fb_error))
                continue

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
    """Convert Anthropic message format → OpenAI format."""
    oai_messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]

    for msg in messages:
        role = msg.get("role", "user")
        content = msg.get("content", "")

        if isinstance(content, str):
            oai_messages.append({"role": role, "content": content})
        elif isinstance(content, list):
            # Flatten content blocks — skip thinking blocks (provider-specific)
            text_parts = []
            for block in content:
                if isinstance(block, dict):
                    if block.get("type") == "text":
                        text_parts.append(block.get("text", ""))
                    elif block.get("type") == "tool_result":
                        text_parts.append(f"[Tool result: {block.get('content', '')}]")
                    elif block.get("type") == "tool_use":
                        text_parts.append(f"[Tool call: {block.get('name', '')}]")
                    # "thinking" blocks are intentionally skipped — not supported by OpenAI
            if text_parts:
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
    """Convert Anthropic messages → Gemini contents format."""
    contents = []
    for msg in messages:
        role = "user" if msg.get("role") != "assistant" else "model"
        content = msg.get("content", "")
        if isinstance(content, str):
            contents.append({"role": role, "parts": [{"text": content}]})
        elif isinstance(content, list):
            parts = []
            for block in content:
                if isinstance(block, dict):
                    if block.get("type") == "text":
                        parts.append({"text": block.get("text", "")})
                    elif block.get("type") == "tool_result":
                        parts.append({"text": f"[Tool result: {block.get('content', '')}]"})
                    # "thinking" blocks are intentionally skipped — not supported by Gemini
            if parts:
                contents.append({"role": role, "parts": parts})
    return contents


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
