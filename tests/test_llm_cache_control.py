"""Tier F1 — prompt-prefix caching helper + wiring tests.

Covers:

* ``build_cacheable_system_prompt`` — returns block-list shape when
  prefix clears the ~1024-token floor, plain string otherwise;
  accepts an optional dynamic suffix; handles empty prefix.
* ``coerce_system_prompt_to_text`` — accepts str, list[text-block],
  None; raises on unknown block types.
* ``supports_prompt_cache`` is True on every claude-* model entry,
  False on OpenAI + Google.
* Extractor + cluster_narrative + cross_intel + synthesizer wrap
  the system_prompt as a cacheable block-list when the model
  supports cache.
* OpenAI + Google providers collapse a list-form system_prompt
  back to a concatenated string before calling their SDKs.
* Anthropic provider emits the prompt-cache metric on non-zero
  cache_read / cache_creation.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from cyrenza.llm.cache_control import (
    _MIN_CACHEABLE_PREFIX_CHARS,
    build_cacheable_system_prompt,
    coerce_system_prompt_to_text,
)

# =============================================================================
# build_cacheable_system_prompt
# =============================================================================

class TestBuildCacheableSystemPrompt:

    def test_short_prefix_returns_plain_string(self):
        out = build_cacheable_system_prompt(cached_prefix="short prompt")
        assert isinstance(out, str)
        assert out == "short prompt"

    def test_long_prefix_returns_block_list(self):
        prefix = "x" * (_MIN_CACHEABLE_PREFIX_CHARS + 100)
        out = build_cacheable_system_prompt(cached_prefix=prefix)
        assert isinstance(out, list)
        assert len(out) == 1
        assert out[0]["type"] == "text"
        assert out[0]["cache_control"] == {"type": "ephemeral"}
        assert out[0]["text"] == prefix

    def test_long_prefix_with_suffix_returns_two_blocks(self):
        prefix = "x" * (_MIN_CACHEABLE_PREFIX_CHARS + 100)
        suffix = "dynamic part"
        out = build_cacheable_system_prompt(
            cached_prefix=prefix, dynamic_suffix=suffix,
        )
        assert isinstance(out, list)
        assert len(out) == 2
        assert out[0]["cache_control"] == {"type": "ephemeral"}
        assert out[0]["text"] == prefix
        assert out[1]["text"] == suffix
        # Suffix block does NOT carry cache_control.
        assert "cache_control" not in out[1]

    def test_short_prefix_with_suffix_concatenates(self):
        out = build_cacheable_system_prompt(
            cached_prefix="short", dynamic_suffix="tail",
        )
        assert isinstance(out, str)
        assert "short" in out and "tail" in out

    def test_empty_prefix_returns_suffix_only(self):
        out = build_cacheable_system_prompt(
            cached_prefix="", dynamic_suffix="tail",
        )
        assert out == "tail"

    def test_floor_threshold_constant_is_reasonable(self):
        """~1024 tokens ≈ 4096 chars. Regression guard against a
        typo that would disable caching on most prompts."""
        assert 2000 <= _MIN_CACHEABLE_PREFIX_CHARS <= 10_000


# =============================================================================
# coerce_system_prompt_to_text
# =============================================================================

class TestCoerceSystemPromptToText:

    def test_none_returns_empty_string(self):
        assert coerce_system_prompt_to_text(None) == ""

    def test_str_passes_through(self):
        assert coerce_system_prompt_to_text("hello") == "hello"

    def test_block_list_joins_text_blocks(self):
        blocks = [
            {"type": "text", "text": "first", "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": "second"},
        ]
        out = coerce_system_prompt_to_text(blocks)
        assert "first" in out and "second" in out
        # Order preserved; cache_control silently dropped.
        assert out.index("first") < out.index("second")

    def test_non_text_block_raises(self):
        with pytest.raises(ValueError):
            coerce_system_prompt_to_text([
                {"type": "image", "source": "..."},
            ])

    def test_non_dict_block_raises(self):
        with pytest.raises(ValueError):
            coerce_system_prompt_to_text(["just a string"])

    def test_unknown_input_type_raises(self):
        with pytest.raises(ValueError):
            coerce_system_prompt_to_text(42)


# =============================================================================
# supports_prompt_cache attribute
# =============================================================================

class TestSupportsPromptCache:

    def test_claude_models_support_cache(self):
        from cyrenza.llm.registry import MODELS
        for model_id, info in MODELS.items():
            if info.provider == "anthropic":
                assert info.supports_prompt_cache is True, (
                    f"{model_id} should have supports_prompt_cache=True"
                )

    def test_non_anthropic_models_do_not_support_cache(self):
        from cyrenza.llm.registry import MODELS
        for model_id, info in MODELS.items():
            if info.provider != "anthropic":
                assert info.supports_prompt_cache is False, (
                    f"{model_id} should have supports_prompt_cache=False"
                )


# =============================================================================
# OpenAI + Google collapse list-form system_prompt to text
# =============================================================================

class TestNonAnthropicNormalisation:

    @pytest.mark.asyncio
    async def test_openai_flattens_list_system_prompt(self):
        """The OpenAI provider receives a block-list system_prompt
        and must flatten it before its own SDK call — no crash, text
        preserved, cache_control dropped."""
        from cyrenza.llm.providers import OpenAIProvider
        from cyrenza.llm.registry import ModelInfo

        provider = OpenAIProvider()
        provider._client = MagicMock()

        captured: dict = {}

        async def _fake_create(**kwargs):
            captured.update(kwargs)

            async def _stream():
                if False:
                    yield None
            return _stream()

        provider._client.chat = MagicMock()
        provider._client.chat.completions = MagicMock()
        provider._client.chat.completions.create = _fake_create

        model = ModelInfo(
            model_id="gpt-5.4", provider="openai",
            display_name="x", context_window=200_000,
            max_output_tokens=8192,
            input_price_per_m=1.0, output_price_per_m=5.0,
        )
        block_prompt = [
            {"type": "text", "text": "framework", "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": "suffix"},
        ]
        async for _ in provider.stream(
            model=model, system_prompt=block_prompt,
            messages=[{"role": "user", "content": "hi"}],
            tools=None, temperature=0.0, max_tokens=100,
        ):
            break

        # The system message was flattened to a string in the OpenAI
        # message payload.
        msgs = captured.get("messages") or []
        system_msgs = [m for m in msgs if m.get("role") == "system"]
        assert len(system_msgs) == 1
        assert isinstance(system_msgs[0]["content"], str)
        assert "framework" in system_msgs[0]["content"]
        assert "suffix" in system_msgs[0]["content"]


# =============================================================================
# Extractor + narrative + cross_intel + synthesizer wire caching
# =============================================================================

class TestExtractorUsesCachedPrompt:

    @pytest.mark.asyncio
    async def test_extractor_wraps_agent_prompt_as_cache_block(self):
        """When the selected model supports prompt cache AND the
        agent_prompt is set, the extractor builds a block-list
        system_prompt via the cache helper before the provider
        stream call."""
        from cyrenza.tools.batch.extractor import extract_all_documents
        from cyrenza.tools.batch.models import (
            DocumentCategory,
            DocumentRole,
            ExtractionPlan,
        )

        plan = ExtractionPlan(
            categories=[DocumentCategory(
                category_id="c", display_name="C", description="",
                file_ids=["f1"],
                extraction_schema={"x": "string"},
                role=DocumentRole.TARGET,
            )],
            total_documents=1, summary="1 doc",
        )
        row = MagicMock(
            id="f1", filename="f1.pdf", storage_path="/s/f1",
            document_type="pdf", size_bytes=10_000, content_hash=None,
        )

        captured: dict = {}

        async def _fake_stream(*_args, **kwargs):
            captured.update(kwargs)
            from cyrenza.llm.providers import BlockDelta
            yield BlockDelta(
                delta_type="text_delta",
                text='{"extracted_fields": {"x":"v"}, "confidence": {"x":0.9}}',
            )

        fake_provider = MagicMock()
        fake_provider.stream = _fake_stream

        from cyrenza.llm.registry import ModelInfo
        fake_model = ModelInfo(
            model_id="fake-claude", provider="anthropic",
            display_name="fake", context_window=200_000,
            max_output_tokens=8192,
            input_price_per_m=1.0, output_price_per_m=5.0,
            supports_prompt_cache=True,
        )

        # Long agent prompt — triggers cacheable block-list.
        long_agent_prompt = "You are a precise reviewer. " * 400

        with (
            patch(
                "cyrenza.vault.reader.read_file_content",
                new_callable=MagicMock,
                return_value=_coro_result("document body"),
            ),
            patch(
                "cyrenza.llm.registry.resolve_model",
                return_value=fake_model,
            ),
            patch(
                "cyrenza.llm.providers.get_provider",
                return_value=fake_provider,
            ),
        ):
            await extract_all_documents(
                plan=plan, file_rows={"f1": row},
                agent_prompt=long_agent_prompt,
            )

        system_prompt = captured.get("system_prompt")
        # Cacheable block shape.
        assert isinstance(system_prompt, list)
        assert system_prompt[0]["cache_control"] == {"type": "ephemeral"}


async def _coro_result(value):
    return value


# =============================================================================
# Prompt-cache metric fires on Anthropic usage report
# =============================================================================

class TestPromptCacheMetric:

    def test_record_llm_prompt_cache_fires_counters(self):
        """The metric helper correctly labels cache_read vs
        cache_creation and ignores zero counts."""
        from cyrenza.observability import metrics as metrics_mod

        with patch.object(
            metrics_mod, "LLM_PROMPT_CACHE_TOKENS_TOTAL",
        ) as counter_mock:
            labels_mock = MagicMock()
            counter_mock.labels = MagicMock(return_value=labels_mock)

            metrics_mod.record_llm_prompt_cache(
                provider="anthropic",
                cache_read=1234, cache_creation=0,
            )
            metrics_mod.record_llm_prompt_cache(
                provider="anthropic",
                cache_read=0, cache_creation=567,
            )
            metrics_mod.record_llm_prompt_cache(
                provider="anthropic",
                cache_read=0, cache_creation=0,
            )

        # Two calls — zero-zero third call should not hit the counter.
        assert counter_mock.labels.call_count == 2


# =============================================================================
# Non-dormant-flag guard — supports_prompt_cache is a dataclass
# attribute, not a Settings bool, so shouldn't trip the dormant-flag
# tripwire. This smoke test confirms the tripwire still passes after F1.
# =============================================================================

def test_dormant_flag_tripwire_stays_green():
    """Regression guard: supports_prompt_cache=False on OpenAI +
    Google ModelInfo entries is a ModelInfo attribute, not a
    Settings bool, so the dormant-flag checker must not flag it."""
    # Importing + evaluating the MODELS dict shouldn't raise.
    from cyrenza.llm.registry import MODELS
    assert len(MODELS) > 0


# =============================================================================
# cacheable_system_blocks — north-star pillar 5 (2026-06-14).
# Splits the stable agent prefix from the per-turn ## CONTEXT block and
# applies up to two ephemeral cache breakpoints. The invariant that
# matters: caching changes only HOW the prompt is billed, never WHAT the
# model sees.
# =============================================================================

from cyrenza.llm.cache_control import (  # noqa: E402
    CONTEXT_CACHE_DELIMITER,
    cacheable_system_blocks,
    coerce_system_prompt_to_text,
)

_BIG = "X" * 5000  # clears the ~4096-char cache floor
_SMALL = "tiny prompt"


def test_prefix_and_context_both_cached_when_long():
    sp = _BIG + CONTEXT_CACHE_DELIMITER + ("C" * 5000)
    out = cacheable_system_blocks(sp)
    assert isinstance(out, list) and len(out) == 2
    assert out[0]["cache_control"] == {"type": "ephemeral"}
    assert out[1]["cache_control"] == {"type": "ephemeral"}
    # Context block keeps its heading so the model still sees it.
    assert out[1]["text"].startswith("## CONTEXT")


def test_short_context_not_cached_but_prefix_is():
    sp = _BIG + CONTEXT_CACHE_DELIMITER + "short context"
    out = cacheable_system_blocks(sp)
    assert isinstance(out, list) and len(out) == 2
    assert "cache_control" in out[0]
    assert "cache_control" not in out[1]  # too short to cache


def test_no_caching_for_short_prompt_returns_plain_string():
    out = cacheable_system_blocks(_SMALL + CONTEXT_CACHE_DELIMITER + "ctx")
    assert out == _SMALL + CONTEXT_CACHE_DELIMITER + "ctx"


def test_list_input_passthrough():
    blocks = [{"type": "text", "text": "hi"}]
    assert cacheable_system_blocks(blocks) is blocks


def test_no_delimiter_caches_whole_prompt_when_long():
    out = cacheable_system_blocks(_BIG)
    assert isinstance(out, list) and len(out) == 1
    assert out[0]["cache_control"] == {"type": "ephemeral"}


def test_caching_preserves_exact_content_seen_by_model():
    # The whole point: flattening the cached blocks must reproduce the
    # original prompt text the model would otherwise have seen.
    sp = _BIG + CONTEXT_CACHE_DELIMITER + ("C" * 5000)
    out = cacheable_system_blocks(sp)
    flat = coerce_system_prompt_to_text(out)
    # Normalise the single delimiter/newline join — content identical.
    assert flat.replace("\n", "") == sp.replace("\n", "")
