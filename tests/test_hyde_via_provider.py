"""R5 — HyDE routes through the shared provider layer.

Previously ``generate_hypothetical_answer`` called
``anthropic.AsyncAnthropic().messages.create`` directly, bypassing:
* the per-provider circuit breaker
* the automatic fallback chain (anthropic → openai → google)
* ``record_usage`` (so HyDE spend was invisible to billing + R10)
* the shared ``llm.stream`` OTel span

This file verifies the post-R5 routing:
* ``stream_with_fallback`` is called
* concatenated ``BlockDelta.text`` frames make up the return value
* ``record_usage`` is called with ``agent_id="_hyde_"`` when a db
  session + tenant_id are supplied
* the billing call is silently skipped when db/tenant aren't threaded
  through (legacy call sites continue to work)
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest


async def _fake_stream_events(text_chunks, input_tokens=75, output_tokens=20):
    from cyrenza.llm.providers import BlockDelta, MessageEnd

    for chunk in text_chunks:
        yield BlockDelta(
            block_index=0,
            delta_type="text_delta",
            text=chunk,
        )
    yield MessageEnd(
        stop_reason="end_turn",
        input_tokens=input_tokens,
        output_tokens=output_tokens,
    )


@pytest.mark.asyncio
async def test_returns_concatenated_text_from_provider_stream():
    from cyrenza.rag.hyde import generate_hypothetical_answer

    fake_model = MagicMock()
    fake_model.model_id = "claude-haiku-4-5-20251001"
    fake_model.provider = "anthropic"

    with patch("cyrenza.rag.hyde.get_settings") as mock_s:
        mock_s.return_value.rag_use_hyde = True

        with patch(
            "cyrenza.llm.providers.stream_with_fallback",
            new=AsyncMock(return_value=(
                _fake_stream_events(["Hello ", "world."]),
                fake_model,
                "anthropic",
            )),
        ):
            result = await generate_hypothetical_answer(
                "A complex question requiring background knowledge?",
            )
    assert result == "Hello world."


@pytest.mark.asyncio
async def test_record_usage_called_with_hyde_agent_id():
    from cyrenza.rag.hyde import generate_hypothetical_answer

    fake_model = MagicMock()
    fake_model.model_id = "claude-haiku-4-5-20251001"
    fake_model.provider = "anthropic"
    fake_db = MagicMock()

    record_usage_spy = AsyncMock()

    with patch("cyrenza.rag.hyde.get_settings") as mock_s:
        mock_s.return_value.rag_use_hyde = True

        with (
            patch(
                "cyrenza.llm.providers.stream_with_fallback",
                new=AsyncMock(return_value=(
                    _fake_stream_events(["Answer text."]),
                    fake_model,
                    "anthropic",
                )),
            ),
            patch(
                "cyrenza.billing.usage.record_usage",
                new=record_usage_spy,
            ),
        ):
            result = await generate_hypothetical_answer(
                "A complex question requiring background knowledge?",
                tenant_id="tenant-abc",
                workspace_id="ws-1",
                user_id="user-1",
                db=fake_db,
            )

    assert result == "Answer text."
    record_usage_spy.assert_awaited_once()
    kwargs = record_usage_spy.call_args.kwargs
    assert kwargs["agent_id"] == "_hyde_"
    assert kwargs["tenant_id"] == "tenant-abc"
    assert kwargs["model_id"] == "claude-haiku-4-5-20251001"
    assert kwargs["input_tokens"] == 75
    assert kwargs["output_tokens"] == 20


@pytest.mark.asyncio
async def test_record_usage_skipped_without_db_session():
    """Legacy call sites (no tenant/db threaded through) still get the
    hypothetical text — billing is skipped silently."""
    from cyrenza.rag.hyde import generate_hypothetical_answer

    fake_model = MagicMock()
    fake_model.model_id = "claude-haiku-4-5-20251001"
    fake_model.provider = "anthropic"

    record_usage_spy = AsyncMock()

    with patch("cyrenza.rag.hyde.get_settings") as mock_s:
        mock_s.return_value.rag_use_hyde = True

        with (
            patch(
                "cyrenza.llm.providers.stream_with_fallback",
                new=AsyncMock(return_value=(
                    _fake_stream_events(["Answer."]),
                    fake_model,
                    "anthropic",
                )),
            ),
            patch(
                "cyrenza.billing.usage.record_usage",
                new=record_usage_spy,
            ),
        ):
            result = await generate_hypothetical_answer(
                "A complex question requiring background knowledge?",
            )

    assert result == "Answer."
    record_usage_spy.assert_not_awaited()


@pytest.mark.asyncio
async def test_provider_failure_returns_none_not_raise():
    """Fail-open contract: any provider-layer exception degrades to
    ``None`` so RAG falls back to embedding the raw query."""
    from cyrenza.rag.hyde import generate_hypothetical_answer

    with patch("cyrenza.rag.hyde.get_settings") as mock_s:
        mock_s.return_value.rag_use_hyde = True

        with patch(
            "cyrenza.llm.providers.stream_with_fallback",
            new=AsyncMock(side_effect=RuntimeError("all providers down")),
        ):
            result = await generate_hypothetical_answer(
                "A complex question requiring background knowledge?",
            )

    assert result is None
