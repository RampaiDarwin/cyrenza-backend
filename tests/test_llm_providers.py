"""
LLM provider tests — model registry, tier resolution, provider events, fallback.
"""

from __future__ import annotations

import json

import pytest

from cyrenza.llm.providers import (
    _anthropic_to_gemini_contents,
    _anthropic_to_openai_messages,
    _gemini_contents_to_rest,
)
from cyrenza.llm.registry import (
    BACKGROUND_MODEL,
    MODELS,
    ROUTING_MODEL,
    TIER_DEFAULTS,
    get_fallback_models,
    get_model,
    get_pricing,
    resolve_model,
)

# =============================================================================
# Model Registry
# =============================================================================

class TestModelRegistry:
    def test_all_models_have_required_fields(self):
        for model_id, info in MODELS.items():
            assert info.model_id, f"{model_id} missing model_id"
            assert info.provider in ("anthropic", "openai", "google"), f"{model_id} invalid provider"
            assert info.display_name, f"{model_id} missing display_name"
            assert info.context_window > 0, f"{model_id} invalid context_window"
            assert info.max_output_tokens > 0, f"{model_id} invalid max_output_tokens"
            assert info.input_price_per_m >= 0, f"{model_id} invalid input price"
            assert info.output_price_per_m >= 0, f"{model_id} invalid output price"

    def test_all_three_providers_represented(self):
        providers = {info.provider for info in MODELS.values()}
        assert "anthropic" in providers
        assert "openai" in providers
        assert "google" in providers

    def test_model_count(self):
        assert len(MODELS) >= 10  # At least 10 models configured


# =============================================================================
# Tier Resolution
# =============================================================================

class TestTierResolution:
    def test_basic_tier(self):
        model = resolve_model("basic")
        assert model.provider == "openai"
        assert "nano" in model.model_id.lower() or "mini" in model.model_id.lower()

    # 2026-06-26 — Bedrock restore: the heavy tiers (advanced/expert/frontier)
    # point back at their real Claude ids now that Claude is live via Bedrock;
    # basic + standard stay gpt-5.4 nano/mini stand-ins that live_equivalent_model
    # maps to Haiku on Bedrock. resolve_model is a pure lookup, so it returns the
    # raw TIER_DEFAULTS identity (the provider before any call-time redirect).
    def test_standard_tier(self):
        model = resolve_model("standard")
        assert model.provider == "openai"  # gpt-5.4-mini stand-in -> Haiku on Bedrock

    def test_advanced_tier(self):
        model = resolve_model("advanced")
        assert model.provider == "anthropic"
        assert "sonnet" in model.model_id

    def test_expert_tier(self):
        model = resolve_model("expert")
        assert model.provider == "anthropic"
        assert "opus" in model.model_id

    def test_frontier_tier(self):
        model = resolve_model("frontier")
        assert model.provider == "anthropic"
        assert "opus" in model.model_id

    def test_unknown_tier_defaults_to_advanced(self):
        model = resolve_model("nonexistent_tier")
        assert model.model_id == resolve_model("advanced").model_id

    def test_all_tiers_resolve(self):
        for tier in TIER_DEFAULTS:
            model = resolve_model(tier)
            assert model is not None
            assert model.model_id in MODELS or any(m.model_id == model.model_id for m in MODELS.values())


# =============================================================================
# Model Lookup
# =============================================================================

class TestModelLookup:
    def test_get_known_model(self):
        model = get_model("claude-sonnet-4-20250514")
        assert model.provider == "anthropic"
        assert model.display_name == "Claude Sonnet 4"

    def test_get_unknown_model_returns_default(self):
        model = get_model("totally-unknown-model-xyz")
        # Should return Sonnet as safe default
        assert model.provider == "anthropic"
        assert "sonnet" in model.model_id.lower()

    def test_get_model_by_full_api_id(self):
        """Some models have a short key and a longer model_id."""
        model = get_model("gemini-2.5-pro")
        assert model.provider == "google"


# =============================================================================
# Pricing
# =============================================================================

class TestPricing:
    def test_pricing_per_model(self):
        pricing = get_pricing("claude-opus-4-20250514")
        assert pricing["input"] > 0
        assert pricing["output"] > 0
        # Opus is expensive
        assert pricing["input"] > get_pricing("claude-sonnet-4-20250514")["input"]

    def test_pricing_unknown_model(self):
        pricing = get_pricing("unknown-model")
        assert pricing["input"] > 0  # Falls back to default (Sonnet)
        assert pricing["output"] > 0

    def test_haiku_cheaper_than_sonnet(self):
        haiku = get_pricing("claude-haiku-4-5-20251001")
        sonnet = get_pricing("claude-sonnet-4-20250514")
        assert haiku["input"] < sonnet["input"]
        assert haiku["output"] < sonnet["output"]

    def test_gemini_flash_cheapest(self):
        flash = get_pricing("gemini-2.5-flash")
        sonnet = get_pricing("claude-sonnet-4-20250514")
        assert flash["input"] < sonnet["input"]


# =============================================================================
# Fallback Chains
# =============================================================================

class TestFallbackChains:
    def test_anthropic_fallback_chain(self):
        fallbacks = get_fallback_models("anthropic")
        assert len(fallbacks) >= 2
        # Should include non-Anthropic models
        providers = {m.provider for m in fallbacks}
        assert "openai" in providers or "google" in providers

    def test_openai_fallback_chain(self):
        # 2026-06-06 — Anthropic + Google are down, so the OpenAI chain
        # falls back WITHIN OpenAI rather than cross-provider.
        fallbacks = get_fallback_models("openai")
        assert len(fallbacks) >= 1
        providers = {m.provider for m in fallbacks}
        assert providers == {"openai"}

    def test_google_fallback_chain(self):
        fallbacks = get_fallback_models("google")
        assert len(fallbacks) >= 2

    def test_unknown_provider_empty_chain(self):
        # 2026-06-11: in deployment-spread mode (LOCAL_MODEL +
        # LOCAL_MODEL_FALLBACKS) the chain is endpoint-global and
        # provider-agnostic by design — this test asserts the
        # NON-spread contract, so clear the spread for its duration.
        from cyrenza.config import get_settings
        s = get_settings()
        saved = (s.local_model, s.local_model_fallbacks)
        s.local_model = ""
        s.local_model_fallbacks = ""
        try:
            fallbacks = get_fallback_models("nonexistent")
            assert fallbacks == []
        finally:
            s.local_model, s.local_model_fallbacks = saved


# =============================================================================
# Special Models
# =============================================================================

class TestSpecialModels:
    def test_routing_model_is_fast_and_cheap(self):
        # 2026-06-06 — Gemini is quota-dead; routing LLM-tier fallback
        # repointed to OpenAI nano (routing is primarily embedding-based).
        model = get_model(ROUTING_MODEL)
        assert model.provider == "openai"
        assert model.input_price_per_m <= 0.5  # Very cheap

    def test_background_model_is_cheap(self):
        model = get_model(BACKGROUND_MODEL)
        assert model.input_price_per_m <= 1.0  # Cheap


# =============================================================================
# Provider Event Types
# =============================================================================

class TestProviderEvents:
    def test_block_start_creation(self):
        from cyrenza.llm.providers import BlockStart
        event = BlockStart("text")
        assert event.type == "content_block_start"
        assert event.block_type == "text"

    def test_block_delta_text(self):
        from cyrenza.llm.providers import BlockDelta
        event = BlockDelta("text_delta", text="Hello")
        assert event.type == "content_block_delta"
        assert event.delta_type == "text_delta"
        assert event.text == "Hello"

    def test_block_delta_tool(self):
        from cyrenza.llm.providers import BlockDelta
        event = BlockDelta("input_json_delta", partial_json='{"query":')
        assert event.partial_json == '{"query":'

    def test_block_stop(self):
        from cyrenza.llm.providers import BlockStop
        event = BlockStop()
        assert event.type == "content_block_stop"

    def test_message_end(self):
        from cyrenza.llm.providers import MessageEnd
        event = MessageEnd(stop_reason="end_turn", input_tokens=100, output_tokens=50)
        assert event.stop_reason == "end_turn"
        assert event.input_tokens == 100
        assert event.output_tokens == 50

    def test_message_end_tool_use(self):
        from cyrenza.llm.providers import MessageEnd
        event = MessageEnd(stop_reason="tool_use")
        assert event.stop_reason == "tool_use"


# =============================================================================
# Phase 3 — Gemini REST fallback tool-call parity
# =============================================================================
#
# The pre-fix REST fallback silently dropped ``tools`` from the body
# and ignored any ``functionCall`` part the model emitted. Any agent
# whose round needed a tool while the Gemini SDK happened to be
# unavailable produced text-only output — a correctness regression
# invisible to callers. These tests pin the body shape AND the SSE
# parsing path.


class TestGeminiRestToolCalls:
    @pytest.mark.asyncio
    async def test_rest_functioncall_emits_blockstart_delta_stop(self, monkeypatch):
        """A single ``functionCall`` SSE frame → BlockStart/Delta/Stop/MessageEnd."""
        import json

        from cyrenza.llm.providers import (
            BlockDelta,
            BlockStart,
            MessageEnd,
        )

        sse_lines = [
            'data: {"candidates":[{"content":{"parts":[{"functionCall":{"name":"web_search","args":{"query":"fed rate"}}}]}}]}',
            'data: {"usageMetadata":{"promptTokenCount":11,"candidatesTokenCount":7}}',
        ]

        events = await _drive_rest_stream(
            monkeypatch,
            sse_lines,
            tools=[{
                "name": "web_search",
                "description": "Search the web.",
                "input_schema": {
                    "type": "object",
                    "properties": {"query": {"type": "string"}},
                    "required": ["query"],
                },
            }],
            model_id="gemini-2.5-pro",
        )

        types_in_order = [type(e).__name__ for e in events]
        assert types_in_order == [
            "BlockStart",
            "BlockDelta",
            "BlockStop",
            "MessageEnd",
        ], types_in_order

        bs, bd, _stop, me = events
        assert isinstance(bs, BlockStart)
        assert bs.block_type == "tool_use"
        assert bs.tool_name == "web_search"

        assert isinstance(bd, BlockDelta)
        assert bd.delta_type == "input_json_delta"
        assert json.loads(bd.partial_json) == {"query": "fed rate"}

        assert isinstance(me, MessageEnd)
        assert me.stop_reason == "tool_use"
        assert me.input_tokens == 11
        assert me.output_tokens == 7

    @pytest.mark.asyncio
    async def test_rest_body_carries_tools_in_rest_shape(self, monkeypatch):
        """The request body must include ``functionDeclarations`` under ``tools``."""
        from cyrenza.llm.providers import GoogleProvider
        from cyrenza.llm.registry import get_model

        captured_body: dict = {}

        class _FakeResponse:
            async def aiter_lines(self):
                if False:
                    yield ""  # empty stream

        class _FakeStreamCtx:
            async def __aenter__(self):
                return _FakeResponse()

            async def __aexit__(self, *a):
                return False

        class _FakeClient:
            def __init__(self, *a, **kw):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            def stream(self, method, url, json=None, params=None):
                captured_body.update(json or {})
                return _FakeStreamCtx()

        import httpx
        monkeypatch.setattr(httpx, "AsyncClient", _FakeClient)

        provider = GoogleProvider()
        model = get_model("gemini-2.5-pro")
        tools = [{
            "name": "deal_analysis",
            "description": "Run deterministic CRE Deal analysis.",
            "input_schema": {
                "type": "object",
                "properties": {"expr": {"type": "string"}},
            },
        }]
        async for _ in provider._stream_via_rest(
            model=model,
            system_prompt="You are a helper.",
            messages=[{"role": "user", "content": "2+2"}],
            tools=tools,
            temperature=0.2,
            max_tokens=64,
        ):
            pass

        assert "tools" in captured_body
        assert captured_body["tools"] == [
            {
                "functionDeclarations": [
                    {
                        "name": "deal_analysis",
                        "description": "Run deterministic CRE Deal analysis.",
                        "parameters": {
                            "type": "object",
                            "properties": {"expr": {"type": "string"}},
                        },
                    }
                ]
            }
        ]

    @pytest.mark.asyncio
    async def test_rest_text_then_functioncall_closes_text_block(self, monkeypatch):
        """Text → functionCall must close the text block before opening tool_use."""

        sse_lines = [
            'data: {"candidates":[{"content":{"parts":[{"text":"Sure, let me look that up."}]}}]}',
            'data: {"candidates":[{"content":{"parts":[{"functionCall":{"name":"web_search","args":{"q":"x"}}}]}}]}',
        ]
        events = await _drive_rest_stream(
            monkeypatch,
            sse_lines,
            tools=[{"name": "web_search", "input_schema": {"type": "object"}}],
        )

        types_in_order = [type(e).__name__ for e in events]
        assert types_in_order == [
            "BlockStart",   # text
            "BlockDelta",   # text_delta
            "BlockStop",    # close text (before tool_use opens)
            "BlockStart",   # tool_use
            "BlockDelta",   # input_json_delta
            "BlockStop",    # close tool_use
            "MessageEnd",
        ], types_in_order

        text_start = events[0]
        assert text_start.block_type == "text"
        tool_start = events[3]
        assert tool_start.block_type == "tool_use"

    @pytest.mark.asyncio
    async def test_rest_no_functioncall_stop_reason_is_end_turn(self, monkeypatch):
        """A text-only response must still end with ``end_turn``, not ``tool_use``."""
        from cyrenza.llm.providers import MessageEnd

        sse_lines = [
            'data: {"candidates":[{"content":{"parts":[{"text":"hello"}]}}]}',
            'data: {"usageMetadata":{"promptTokenCount":3,"candidatesTokenCount":1}}',
        ]
        events = await _drive_rest_stream(monkeypatch, sse_lines, tools=None)
        ends = [e for e in events if isinstance(e, MessageEnd)]
        assert len(ends) == 1
        assert ends[0].stop_reason == "end_turn"


async def _drive_rest_stream(
    monkeypatch,
    sse_lines: list[str],
    tools: list[dict] | None = None,
    model_id: str = "gemini-2.5-pro",
):
    """Helper: feed a canned SSE line list through ``_stream_via_rest`` and
    collect the emitted events. Avoids real HTTP by stubbing
    ``httpx.AsyncClient.stream`` with a per-line generator.
    """
    from cyrenza.llm.providers import GoogleProvider
    from cyrenza.llm.registry import get_model

    class _FakeResponse:
        def __init__(self, lines: list[str]):
            self._lines = lines

        async def aiter_lines(self):
            for line in self._lines:
                yield line

    class _FakeStreamCtx:
        def __init__(self, lines: list[str]):
            self._lines = lines

        async def __aenter__(self):
            return _FakeResponse(self._lines)

        async def __aexit__(self, *a):
            return False

    class _FakeClient:
        def __init__(self, *a, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        def stream(self, method, url, json=None, params=None):
            return _FakeStreamCtx(sse_lines)

    import httpx
    monkeypatch.setattr(httpx, "AsyncClient", _FakeClient)

    provider = GoogleProvider()
    model = get_model(model_id)
    events = []
    async for event in provider._stream_via_rest(
        model=model,
        system_prompt="sys",
        messages=[{"role": "user", "content": "hi"}],
        tools=tools,
        temperature=0.2,
        max_tokens=64,
    ):
        events.append(event)
    return events


# =============================================================================
# Phase 3 — OpenAI incremental tool-call deltas
# =============================================================================
#
# OpenAI's streaming API chunks ``delta.tool_calls[].function.arguments``
# across several frames. The pre-fix loop hoarded them and flushed one
# lump ``input_json_delta`` only when ``finish_reason`` fired. That
# broke observable parity with the Anthropic provider (whose
# accumulator sees progressive JSON) and added end-of-turn latency.


class TestOpenAIIncrementalDeltas:
    @pytest.mark.asyncio
    async def test_three_argument_chunks_emit_three_deltas(self, monkeypatch):
        """Arguments split across 3 chunks → 3 distinct BlockDelta frames."""
        from cyrenza.llm.providers import (
            BlockDelta,
            BlockStart,
            BlockStop,
            MessageEnd,
        )

        # Each "chunk" mimics what the OpenAI async stream yields:
        # object with ``.choices[0].delta.tool_calls`` list and
        # ``.choices[0].finish_reason`` on the last one.
        chunks = [
            _oai_chunk_tool(idx=0, call_id="call_1", name="web_search", args_fragment=None),
            _oai_chunk_tool(idx=0, args_fragment='{"que'),
            _oai_chunk_tool(idx=0, args_fragment='ry":"fed '),
            _oai_chunk_tool(idx=0, args_fragment='rate"}'),
            _oai_chunk_finish(finish_reason="tool_calls", prompt_tokens=12, completion_tokens=5),
        ]

        events = await _drive_openai_stream(monkeypatch, chunks)

        # First event must be BlockStart(tool_use) with the function name.
        assert isinstance(events[0], BlockStart)
        assert events[0].block_type == "tool_use"
        assert events[0].tool_name == "web_search"

        # Three separate input_json_delta events, not one lump.
        deltas = [e for e in events if isinstance(e, BlockDelta)]
        assert len(deltas) == 3, [d.partial_json for d in deltas]
        assert [d.partial_json for d in deltas] == ['{"que', 'ry":"fed ', 'rate"}']

        # One BlockStop for the tool_use, one MessageEnd with tool_use stop.
        stops = [e for e in events if isinstance(e, BlockStop)]
        assert len(stops) == 1
        end = events[-1]
        assert isinstance(end, MessageEnd)
        assert end.stop_reason == "tool_use"

    @pytest.mark.asyncio
    async def test_arguments_arriving_before_name_are_flushed_after_open(self, monkeypatch):
        """If arguments precede name (legal per OpenAI docs), they flush after BlockStart."""
        from cyrenza.llm.providers import BlockDelta, BlockStart

        chunks = [
            # Args arrive first, before name — buffered.
            _oai_chunk_tool(idx=0, call_id="call_X", args_fragment='{"x":1}'),
            # Name arrives second — BlockStart + pending-args flush.
            _oai_chunk_tool(idx=0, name="my_tool"),
            _oai_chunk_finish(finish_reason="tool_calls"),
        ]
        events = await _drive_openai_stream(monkeypatch, chunks)

        # BlockStart must precede any BlockDelta.
        first_start = next(i for i, e in enumerate(events) if isinstance(e, BlockStart))
        first_delta = next(i for i, e in enumerate(events) if isinstance(e, BlockDelta))
        assert first_start < first_delta
        # The flushed delta carries the pre-buffered arguments verbatim.
        deltas = [e for e in events if isinstance(e, BlockDelta)]
        assert deltas[0].partial_json == '{"x":1}'

    @pytest.mark.asyncio
    async def test_text_only_stream_stop_reason_end_turn(self, monkeypatch):
        """No tool_calls in any chunk → stop_reason is end_turn."""
        from cyrenza.llm.providers import MessageEnd

        chunks = [
            _oai_chunk_text("Hello "),
            _oai_chunk_text("world."),
            _oai_chunk_finish(finish_reason="stop"),
        ]
        events = await _drive_openai_stream(monkeypatch, chunks)
        end = events[-1]
        assert isinstance(end, MessageEnd)
        assert end.stop_reason == "end_turn"


async def _drive_openai_stream(monkeypatch, chunks: list):
    """Helper: stub OpenAI's ``chat.completions.create`` with a canned chunk
    async-iter and collect the emitted provider events.
    """
    from cyrenza.llm.providers import OpenAIProvider
    from cyrenza.llm.registry import get_model

    async def _fake_create(**kwargs):
        async def _gen():
            for c in chunks:
                yield c

        return _gen()

    class _FakeCompletions:
        create = staticmethod(_fake_create)

    class _FakeChat:
        completions = _FakeCompletions()

    class _FakeClient:
        chat = _FakeChat()

    provider = OpenAIProvider()
    provider._client = _FakeClient()

    model = get_model("gpt-4.1")
    events = []
    async for event in provider.stream(
        model=model,
        system_prompt="sys",
        messages=[{"role": "user", "content": "hi"}],
        tools=[{
            "name": "web_search",
            "description": "x",
            "input_schema": {"type": "object", "properties": {}},
        }],
        temperature=0.2,
        max_tokens=64,
    ):
        events.append(event)
    return events


# --- OpenAI stream chunk fixtures -----------------------------------------

class _Func:
    def __init__(self, name: str | None = None, arguments: str | None = None):
        self.name = name
        self.arguments = arguments


class _ToolCall:
    def __init__(self, index: int, call_id: str | None, name: str | None, args: str | None):
        self.index = index
        self.id = call_id
        self.function = _Func(name=name, arguments=args)


class _Delta:
    def __init__(self, content=None, tool_calls=None):
        self.content = content
        self.tool_calls = tool_calls


class _Choice:
    def __init__(self, delta: _Delta, finish_reason: str | None = None):
        self.delta = delta
        self.finish_reason = finish_reason


class _Usage:
    def __init__(self, prompt_tokens: int, completion_tokens: int):
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = completion_tokens


class _Chunk:
    def __init__(self, choices: list[_Choice], usage=None):
        self.choices = choices
        self.usage = usage


def _oai_chunk_text(text: str) -> _Chunk:
    return _Chunk([_Choice(_Delta(content=text))])


def _oai_chunk_tool(
    idx: int,
    call_id: str | None = None,
    name: str | None = None,
    args_fragment: str | None = None,
) -> _Chunk:
    tc = _ToolCall(index=idx, call_id=call_id, name=name, args=args_fragment)
    return _Chunk([_Choice(_Delta(tool_calls=[tc]))])


def _oai_chunk_finish(
    finish_reason: str,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
) -> _Chunk:
    choices = [_Choice(_Delta(), finish_reason=finish_reason)]
    usage = _Usage(prompt_tokens, completion_tokens) if prompt_tokens or completion_tokens else None
    return _Chunk(choices, usage=usage)


# =============================================================================
# Tier F1 — Anthropic prompt-prefix caching
# =============================================================================
#
# The provider signature widened to accept ``system_prompt: str | list[dict]``
# so call sites can wrap long static prefixes in a
# ``cache_control: {type: "ephemeral"}`` block. Anthropic passes the list
# verbatim to ``client.messages.stream(system=...)``; OpenAI + Google
# flatten back to a plain string via ``coerce_system_prompt_to_text`` so
# the cache metadata is silently dropped rather than crashing the call.


class TestAnthropicCacheControlKwargs:
    """Anthropic receives block-list system prompts unchanged."""

    @pytest.mark.asyncio
    async def test_list_system_prompt_passed_verbatim_to_sdk(self, monkeypatch):
        """A list-of-dicts system_prompt arrives intact on the SDK call."""
        from cyrenza.llm.providers import AnthropicProvider
        from cyrenza.llm.registry import get_model

        captured_kwargs: dict = {}

        class _FakeMsg:
            stop_reason = "end_turn"
            usage = type("U", (), {
                "input_tokens": 10, "output_tokens": 5,
                "cache_read_input_tokens": 0,
                "cache_creation_input_tokens": 0,
            })()

        class _FakeStream:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            def __aiter__(self):
                async def _gen():
                    if False:
                        yield None
                return _gen()

            async def get_final_message(self):
                return _FakeMsg()

        class _FakeMessages:
            def stream(self, **kwargs):
                captured_kwargs.update(kwargs)
                return _FakeStream()

        class _FakeClient:
            messages = _FakeMessages()

        provider = AnthropicProvider()
        provider._client = _FakeClient()

        model = get_model("claude-sonnet-4-20250514")
        cached_blocks = [
            {"type": "text", "text": "AGENT PROMPT", "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": "DYNAMIC TAIL"},
        ]
        events = []
        async for e in provider.stream(
            model=model,
            system_prompt=cached_blocks,
            messages=[{"role": "user", "content": "hi"}],
            tools=None,
            temperature=0.2,
            max_tokens=64,
        ):
            events.append(e)

        # SDK received the list verbatim — cache_control preserved.
        assert captured_kwargs["system"] == cached_blocks
        assert captured_kwargs["system"][0]["cache_control"] == {"type": "ephemeral"}

    @pytest.mark.asyncio
    async def test_cache_usage_captured_from_final_message(self, monkeypatch):
        """When usage reports cache_read_input_tokens, the metric helper fires."""
        from cyrenza.llm.providers import AnthropicProvider
        from cyrenza.llm.registry import get_model

        class _FakeMsg:
            stop_reason = "end_turn"
            usage = type("U", (), {
                "input_tokens": 100, "output_tokens": 20,
                "cache_read_input_tokens": 800,
                "cache_creation_input_tokens": 1200,
            })()

        class _FakeStream:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            def __aiter__(self):
                async def _gen():
                    if False:
                        yield None
                return _gen()

            async def get_final_message(self):
                return _FakeMsg()

        class _FakeMessages:
            def stream(self, **kwargs):
                return _FakeStream()

        class _FakeClient:
            messages = _FakeMessages()

        recorded: dict = {}

        def _fake_record(*, provider, cache_read, cache_creation):
            recorded["provider"] = provider
            recorded["cache_read"] = cache_read
            recorded["cache_creation"] = cache_creation

        import cyrenza.observability.metrics as metrics_mod
        monkeypatch.setattr(
            metrics_mod, "record_llm_prompt_cache", _fake_record, raising=False,
        )

        provider = AnthropicProvider()
        provider._client = _FakeClient()
        model = get_model("claude-sonnet-4-20250514")

        events = []
        async for e in provider.stream(
            model=model,
            system_prompt=[{"type": "text", "text": "X", "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": "hi"}],
            tools=None,
            temperature=0.2,
            max_tokens=64,
        ):
            events.append(e)

        assert recorded.get("provider") == "anthropic"
        assert recorded.get("cache_read") == 800
        assert recorded.get("cache_creation") == 1200


class TestNonAnthropicNormalisation:
    """OpenAI + Google flatten list-of-dicts back to a scalar string."""

    def test_coerce_extracts_and_joins_text_blocks_in_order(self):
        from cyrenza.llm.cache_control import coerce_system_prompt_to_text

        out = coerce_system_prompt_to_text([
            {"type": "text", "text": "FIRST", "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": "SECOND"},
        ])
        # Cache metadata silently dropped; text concatenated in order.
        assert out == "FIRST\n\nSECOND"
        assert "cache_control" not in out
        assert "ephemeral" not in out

    def test_coerce_str_passthrough(self):
        from cyrenza.llm.cache_control import coerce_system_prompt_to_text
        assert coerce_system_prompt_to_text("plain string") == "plain string"

    def test_coerce_none_returns_empty(self):
        from cyrenza.llm.cache_control import coerce_system_prompt_to_text
        assert coerce_system_prompt_to_text(None) == ""

    def test_coerce_unknown_block_type_raises(self):
        from cyrenza.llm.cache_control import coerce_system_prompt_to_text
        with pytest.raises(ValueError) as exc:
            coerce_system_prompt_to_text([
                {"type": "image", "source": "data:..."},
            ])
        assert "image" in str(exc.value)

    def test_coerce_non_dict_block_raises(self):
        from cyrenza.llm.cache_control import coerce_system_prompt_to_text
        with pytest.raises(ValueError):
            coerce_system_prompt_to_text(["bare string in a list"])

    @pytest.mark.asyncio
    async def test_openai_provider_flattens_list_before_send(self, monkeypatch):
        """OpenAIProvider.stream must coerce system_prompt to string."""
        from cyrenza.llm.providers import OpenAIProvider
        from cyrenza.llm.registry import get_model

        captured: dict = {}

        async def _fake_create(**kwargs):
            captured.update(kwargs)

            async def _gen():
                yield _oai_chunk_text("ok")
                yield _oai_chunk_finish("stop")

            return _gen()

        class _FakeCompletions:
            create = staticmethod(_fake_create)

        class _FakeChat:
            completions = _FakeCompletions()

        class _FakeClient:
            chat = _FakeChat()

        provider = OpenAIProvider()
        provider._client = _FakeClient()
        model = get_model("gpt-4.1")

        events = []
        async for e in provider.stream(
            model=model,
            system_prompt=[
                {"type": "text", "text": "PREFIX", "cache_control": {"type": "ephemeral"}},
                {"type": "text", "text": "TAIL"},
            ],
            messages=[{"role": "user", "content": "hi"}],
            tools=None,
            temperature=0.2,
            max_tokens=64,
        ):
            events.append(e)

        # The system prompt lands on the OpenAI request as a string —
        # either via a system-role message or a flattened kwarg.
        sent_messages = captured.get("messages") or []
        sys_messages = [m for m in sent_messages if m.get("role") == "system"]
        assert sys_messages, "Expected a system message on OpenAI payload"
        sys_content = sys_messages[0]["content"]
        assert isinstance(sys_content, str)
        assert "PREFIX" in sys_content and "TAIL" in sys_content
        # Cache-control metadata dropped — OpenAI wouldn't accept it.
        assert "cache_control" not in sys_content


class TestSupportsPromptCacheFlag:
    """supports_prompt_cache is True on every Claude entry, False elsewhere."""

    def test_claude_entries_all_support_prompt_cache(self):
        claude_entries = [
            info for info in MODELS.values() if info.provider == "anthropic"
        ]
        assert claude_entries, "No Anthropic models found in registry"
        for info in claude_entries:
            assert info.supports_prompt_cache is True, (
                f"{info.model_id} missing supports_prompt_cache=True"
            )

    def test_non_anthropic_entries_do_not_claim_cache_support(self):
        for info in MODELS.values():
            if info.provider == "anthropic":
                continue
            assert info.supports_prompt_cache is False, (
                f"{info.provider}/{info.model_id} wrongly claims prompt cache"
            )


# =============================================================================
# Cross-provider tool-protocol parity (2026-05-19)
# =============================================================================

# A representative agentic-loop transcript: user asks → assistant emits
# text + a tool_use → user returns a tool_result (one ok, one error).
_TOOL_TRANSCRIPT = [
    {"role": "user", "content": "Search the vault for the lease."},
    {
        "role": "assistant",
        "content": [
            {"type": "thinking", "thinking": "internal", "signature": "sig"},
            {"type": "text", "text": "Searching now."},
            {
                "type": "tool_use",
                "id": "call_abc",
                "name": "vault_search",
                "input": {"query": "lease"},
            },
        ],
    },
    {
        "role": "user",
        "content": [
            {
                "type": "tool_result",
                "tool_use_id": "call_abc",
                "content": "Found lease.pdf",
                "is_error": False,
            },
            {
                "type": "tool_result",
                "tool_use_id": "call_xyz",
                "content": "boom",
                "is_error": True,
            },
        ],
    },
]


class TestOpenAIToolTranslation:
    def test_native_tool_calls_and_tool_role(self):
        out = _anthropic_to_openai_messages("SYS", _TOOL_TRANSCRIPT)
        assert out[0] == {"role": "system", "content": "SYS"}
        asst = next(m for m in out if m.get("role") == "assistant")
        # Native tool_calls, not "[Tool call: ...]" prose.
        assert "tool_calls" in asst
        tc = asst["tool_calls"][0]
        assert tc["id"] == "call_abc"
        assert tc["type"] == "function"
        assert tc["function"]["name"] == "vault_search"
        # Arguments survive as a JSON string (not discarded).
        assert json.loads(tc["function"]["arguments"]) == {"query": "lease"}
        assert asst["content"] == "Searching now."
        # thinking blocks skipped
        assert "internal" not in (asst["content"] or "")

    def test_tool_results_become_tool_role_messages(self):
        out = _anthropic_to_openai_messages("SYS", _TOOL_TRANSCRIPT)
        tool_msgs = [m for m in out if m.get("role") == "tool"]
        assert len(tool_msgs) == 2
        assert tool_msgs[0]["tool_call_id"] == "call_abc"
        assert tool_msgs[0]["content"] == "Found lease.pdf"
        # is_error has no OpenAI structural equivalent — surfaced in-band.
        assert tool_msgs[1]["tool_call_id"] == "call_xyz"
        assert tool_msgs[1]["content"].startswith("[tool error]")

    def test_plain_strings_pass_through(self):
        out = _anthropic_to_openai_messages("SYS", _TOOL_TRANSCRIPT)
        assert {"role": "user", "content": "Search the vault for the lease."} in out


class TestGeminiToolTranslation:
    def test_native_function_call_and_response(self):
        contents = _anthropic_to_gemini_contents(_TOOL_TRANSCRIPT)
        model_turn = next(c for c in contents if c["role"] == "model")
        fc_part = next(p for p in model_turn["parts"] if "function_call" in p)
        assert fc_part["function_call"]["name"] == "vault_search"
        assert fc_part["function_call"]["args"] == {"query": "lease"}
        # tool_result resolved back to the tool NAME (Gemini has no call-id).
        resp_turn = contents[-1]
        fr_parts = [p for p in resp_turn["parts"] if "function_response" in p]
        assert fr_parts[0]["function_response"]["name"] == "vault_search"
        assert fr_parts[0]["function_response"]["response"] == {
            "output": "Found lease.pdf"
        }
        # error path keyed distinctly
        assert "error" in fr_parts[1]["function_response"]["response"]

    def test_rest_rekey_camelcase(self):
        rest = _gemini_contents_to_rest(
            _anthropic_to_gemini_contents(_TOOL_TRANSCRIPT)
        )
        model_turn = next(c for c in rest if c["role"] == "model")
        assert any("functionCall" in p for p in model_turn["parts"])
        resp_turn = rest[-1]
        assert any("functionResponse" in p for p in resp_turn["parts"])
        # snake_case keys must be gone in the REST shape
        assert not any("function_call" in p for p in model_turn["parts"])
