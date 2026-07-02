"""R1 — reviewer system-prompt caching.

The reviewer system prompt is identical across every artifact review
call within a tenant — stable across retries and across corpus-scale
runs that render N cluster artifacts. Wrapping it in an Anthropic
``cache_control: {type: "ephemeral"}`` block drops the input-token
bill ~20-30% on cache-hit traffic.

Covers:
* A model that advertises ``supports_prompt_cache=True`` receives the
  block-list system prompt carrying a ``cache_control`` tag.
* A model that does NOT advertise cache support receives the plain
  string system prompt (no regression for Sonnet-via-OpenAI routes).
* A sub-threshold prompt (below the 4096-char minimum) still falls
  through to the plain string even on cache-capable models — the
  helper no-ops on short prefixes.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from cyrenza.llm.providers import BlockDelta
from cyrenza.tools.artifact_synthesis.reviewer import _call_reviewer


def _capture_stream_kwargs() -> dict:
    """Async-generator factory that records the arguments it was called with.

    MOCK-ROT FIX (2026-07-02): the provider stream is invoked by
    ``_validated_stream`` (llm/providers.py) with SIX POSITIONAL args —
    ``stream(model, system_prompt, messages, tools, temperature, max_tokens,
    **kwargs)`` — then its first event is consumed to validate connectivity.
    The old mock (``def stream(**kwargs)`` returning an empty async gen)
    matched neither contract: it raised ``TypeError: stream() takes 0
    positional arguments but 6 were given`` on the primary call, and even
    with the signature fixed an empty stream would fail first-event
    validation and cascade to ``AllProvidersFailedError``. This mock accepts
    the real positional signature, records ``system_prompt`` (2nd positional,
    the value the cache decision produces), and yields one text event so the
    reviewer loop returns cleanly.
    """
    captured: dict = {}

    def stream(model, system_prompt, messages, tools, temperature,
               max_tokens, **kwargs):
        captured["system_prompt"] = system_prompt
        captured.update(kwargs)

        async def _one_event():
            yield BlockDelta("text_delta", text='{"passed": true, "issues": []}')

        return _one_event()

    return captured, stream


@pytest.mark.asyncio
async def test_cacheable_system_prompt_used_when_model_supports_cache():
    captured, stream_fn = _capture_stream_kwargs()

    fake_model = MagicMock()
    fake_model.provider = "anthropic"
    fake_model.model_id = "claude-opus-4-6"
    fake_model.supports_prompt_cache = True

    fake_agent = MagicMock()
    fake_agent.spec = {"model": {}}

    fake_registry = MagicMock()
    fake_registry.get = MagicMock(return_value=fake_agent)

    fake_provider = MagicMock()
    fake_provider.stream = stream_fn

    long_prompt = "x" * 8_000  # well above the 4096 cache threshold

    with (
        patch(
            "cyrenza.agents.registry.get_registry",
            return_value=fake_registry,
        ),
        patch(
            "cyrenza.llm.registry.get_model",
            return_value=fake_model,
        ),
        patch(
            "cyrenza.llm.registry.resolve_model",
            return_value=MagicMock(model_id="claude-opus-4-6"),
        ),
        patch(
            "cyrenza.llm.providers.get_provider",
            return_value=fake_provider,
        ),
        patch(
            "cyrenza.pipeline.prompt.build_system_prompt",
            return_value=long_prompt,
        ),
    ):
        await _call_reviewer(
            artifact_text="Some artifact content.",
            artifact_type="memo",
            audience="internal_peer",
            sources_summary="s",
            industry=None,
        )

    system_prompt = captured["system_prompt"]
    assert isinstance(system_prompt, list), (
        "Cache-capable provider should receive list-of-blocks"
    )
    assert any(
        block.get("cache_control", {}).get("type") == "ephemeral"
        for block in system_prompt
    ), "At least one block must carry cache_control=ephemeral"


@pytest.mark.asyncio
async def test_plain_string_when_model_does_not_support_cache():
    captured, stream_fn = _capture_stream_kwargs()

    fake_model = MagicMock()
    fake_model.provider = "openai"
    fake_model.model_id = "gpt-5.4"
    fake_model.supports_prompt_cache = False

    fake_agent = MagicMock()
    fake_agent.spec = {"model": {}}

    fake_registry = MagicMock()
    fake_registry.get = MagicMock(return_value=fake_agent)

    fake_provider = MagicMock()
    fake_provider.stream = stream_fn

    long_prompt = "x" * 8_000

    with (
        patch(
            "cyrenza.agents.registry.get_registry",
            return_value=fake_registry,
        ),
        patch(
            "cyrenza.llm.registry.get_model",
            return_value=fake_model,
        ),
        patch(
            "cyrenza.llm.registry.resolve_model",
            return_value=MagicMock(model_id="gpt-5.4"),
        ),
        patch(
            "cyrenza.llm.providers.get_provider",
            return_value=fake_provider,
        ),
        patch(
            "cyrenza.pipeline.prompt.build_system_prompt",
            return_value=long_prompt,
        ),
    ):
        await _call_reviewer(
            artifact_text="Some artifact content.",
            artifact_type="memo",
            audience="internal_peer",
            sources_summary="s",
            industry=None,
        )

    assert captured["system_prompt"] == long_prompt, (
        "Non-cache-capable providers should receive the plain string"
    )


@pytest.mark.asyncio
async def test_sub_threshold_prompt_falls_through_to_string():
    captured, stream_fn = _capture_stream_kwargs()

    fake_model = MagicMock()
    fake_model.provider = "anthropic"
    fake_model.model_id = "claude-opus-4-6"
    fake_model.supports_prompt_cache = True

    fake_agent = MagicMock()
    fake_agent.spec = {"model": {}}

    fake_registry = MagicMock()
    fake_registry.get = MagicMock(return_value=fake_agent)

    fake_provider = MagicMock()
    fake_provider.stream = stream_fn

    # 500 chars — well under the 4096-char cache floor.
    short_prompt = "y" * 500

    with (
        patch(
            "cyrenza.agents.registry.get_registry",
            return_value=fake_registry,
        ),
        patch(
            "cyrenza.llm.registry.get_model",
            return_value=fake_model,
        ),
        patch(
            "cyrenza.llm.registry.resolve_model",
            return_value=MagicMock(model_id="claude-opus-4-6"),
        ),
        patch(
            "cyrenza.llm.providers.get_provider",
            return_value=fake_provider,
        ),
        patch(
            "cyrenza.pipeline.prompt.build_system_prompt",
            return_value=short_prompt,
        ),
    ):
        await _call_reviewer(
            artifact_text="Some artifact content.",
            artifact_type="memo",
            audience="internal_peer",
            sources_summary="s",
            industry=None,
        )

    assert captured["system_prompt"] == short_prompt, (
        "Sub-threshold prefix must fall through to the plain string"
    )
