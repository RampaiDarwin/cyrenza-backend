"""Model dispatch, independent settlement and billing separation."""

from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from cyrenza.llm import providers, usage
from cyrenza.llm.registry import get_model
from cyrenza.models import TenantRow, UsageEventRow
from cyrenza.security.ai_egress import AIEgressDecision

DECISION = AIEgressDecision(
    tenant_id="firm-1", provider="openai", endpoint="https://eu.api.openai.com/v1",
    region="eu", purpose="assistant_turn", data_class="authorized_professional_context",
    contract_reference="test-contract", zero_training=True, max_retention_days=0,
    authorized=True, reason="tenant_provider_contract", policy_fingerprint="test-policy",
)


@pytest.mark.asyncio
async def test_receipt_survives_caller_rollback_and_settles_once(receipt_store, db_session):
    from cyrenza.billing.usage import get_usage_summary

    attempt = await usage.begin_attempt(DECISION, "gpt-5.4")
    await db_session.rollback()
    async with receipt_store() as observer:
        pending = await observer.get(UsageEventRow, attempt.id)
        assert pending.metadata_["state"] == "started"
        assert pending.metadata_["input_tokens"] is None
    reported = dict(input_tokens=100, output_tokens=20, cache_read_tokens=40, cache_write_tokens=0)
    assert await usage.finish_attempt(attempt, state="completed", usage=reported)
    assert not await usage.finish_attempt(attempt, state="failed")
    async with receipt_store() as observer:
        row = await observer.get(UsageEventRow, attempt.id)
        assert row.metadata_["input_tokens"] == 100
        assert row.metadata_["state"] == "completed"
        assert row.total_tokens == 0 and row.cost_usd == 0
        summary = await get_usage_summary("firm-1", None, observer)
        assert summary.total_events == 0
        assert summary.total_tokens == 0
        assert summary.by_model == {}
    # A forged firm scope cannot settle another firm's receipt.
    assert not await usage.finish_attempt(replace(attempt, tenant_id="firm-2"), state="failed")


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["complete", "missing_usage", "failure", "cancel", "close"])
async def test_stream_attempt_truth_under_completion_and_interruption(receipt_store, monkeypatch, mode):
    import asyncio

    from cyrenza.security import ai_egress

    monkeypatch.setattr(ai_egress, "authorize_ai_egress", lambda **kwargs: DECISION)
    closed = []

    class Provider:
        name = "openai"

        async def stream(self, **kwargs):
            async with receipt_store() as observer:
                rows = (await observer.execute(select(UsageEventRow))).scalars().all()
                assert len(rows) == 1
                assert rows[0].metadata_["state"] == "started"
            try:
                yield providers.BlockDelta("text_delta", text="A source-connected answer")
                if mode == "failure":
                    raise RuntimeError("provider failure with confidential details")
                if mode == "cancel":
                    raise asyncio.CancelledError()
                yield providers.MessageEnd(input_tokens=10, output_tokens=4) if mode == "complete" else providers.MessageEnd()
            finally:
                closed.append(True)

    events = await providers.stream_model(Provider(), get_model("gpt-5.4"), "private prompt", [], None, 0, 10)
    if mode == "close":
        await anext(events)
        await events.aclose()
    elif mode in {"failure", "cancel"}:
        with pytest.raises(RuntimeError if mode == "failure" else asyncio.CancelledError):
            async for _ in events:
                pass
    else:
        async for _ in events:
            pass
    assert closed == [True]
    async with receipt_store() as observer:
        row = (await observer.execute(select(UsageEventRow))).scalar_one()
        expected = {"complete": "completed", "missing_usage": "completed", "failure": "failed", "cancel": "interrupted", "close": "interrupted"}[mode]
        assert row.metadata_["state"] == expected
        assert row.metadata_["usage_status"] == ("reported" if mode == "complete" else "unknown")
        assert "private prompt" not in str(row.metadata_)
        assert "confidential details" not in str(row.metadata_)


@pytest.mark.asyncio
async def test_accounting_failure_never_dispatches_or_falls_back(monkeypatch):
    from cyrenza.llm import registry

    model = get_model("gpt-5.4")
    monkeypatch.setattr(registry, "live_equivalent_model", lambda value: value)
    raw = AsyncMock()
    provider = SimpleNamespace(name="openai", stream=raw)
    monkeypatch.setattr(providers, "get_provider", lambda name: provider)
    monkeypatch.setattr(usage, "begin_attempt", AsyncMock(side_effect=usage.ProviderAccountingUnavailableError("database unavailable")))
    with pytest.raises(usage.ProviderAccountingUnavailableError):
        await providers.stream_with_fallback(model, "", [], None, 0, 10)
    raw.assert_not_called()
    assert usage.begin_attempt.await_count == 1


@pytest.mark.asyncio
async def test_missing_firm_never_creates_a_receipt(receipt_store):
    with pytest.raises(usage.ProviderAccountingUnavailableError):
        await usage.begin_attempt(replace(DECISION, tenant_id="missing-firm"), "gpt-5.4")


@pytest.mark.asyncio
async def test_suspended_firm_cannot_start_another_provider_attempt(receipt_store):
    async with receipt_store() as db:
        tenant = await db.get(TenantRow, "firm-1")
        tenant.is_active = False
        await db.commit()
    with pytest.raises(usage.ProviderAccountingUnavailableError):
        await usage.begin_attempt(DECISION, "gpt-5.4")
    async with receipt_store() as db:
        assert (await db.execute(select(UsageEventRow))).scalars().all() == []


@pytest.mark.asyncio
async def test_failed_attempt_and_authorized_fallback_have_separate_receipts(receipt_store, monkeypatch):
    from cyrenza.llm import registry
    from cyrenza.security import ai_egress

    primary = get_model("gpt-5.4")
    fallback = get_model("gpt-5.4-mini")
    monkeypatch.setattr(registry, "live_equivalent_model", lambda value: value)
    monkeypatch.setattr(providers, "get_fallback_models", lambda name: [fallback])
    settings = SimpleNamespace(environment="test", llm_retry_max_attempts=0)
    monkeypatch.setattr(providers, "get_settings", lambda: settings)
    monkeypatch.setattr(ai_egress, "authorize_ai_egress", lambda **kwargs: DECISION)
    dispatched = []

    class Provider:
        name = "openai"

        async def stream(self, **kwargs):
            dispatched.append(kwargs["model"].model_id)
            if kwargs["model"].model_id == primary.model_id:
                raise RuntimeError("connection failed")
            yield providers.MessageEnd(input_tokens=7, output_tokens=3)

    monkeypatch.setattr(providers, "get_provider", lambda name: Provider())
    events, active, _ = await providers.stream_with_fallback(primary, "", [], None, 0, 10)
    async for _ in events:
        pass
    assert active == fallback
    assert dispatched == [primary.model_id, fallback.model_id]
    async with receipt_store() as observer:
        rows = (await observer.execute(select(UsageEventRow))).scalars().all()
        assert len(rows) == 2
        by_model = {row.model_id: row.metadata_ for row in rows}
        assert by_model[primary.model_id]["state"] == "failed"
        assert by_model[primary.model_id]["input_tokens"] is None
        assert by_model[fallback.model_id]["state"] == "completed"
        assert by_model[fallback.model_id]["input_tokens"] == 7


@pytest.mark.asyncio
async def test_settlement_failure_does_not_retry_completed_model(receipt_store, monkeypatch):
    from cyrenza.security import ai_egress

    monkeypatch.setattr(ai_egress, "authorize_ai_egress", lambda **kwargs: DECISION)
    monkeypatch.setattr(usage, "finish_attempt", AsyncMock(side_effect=RuntimeError("database unavailable")))
    calls = []

    class Provider:
        name = "openai"

        async def stream(self, **kwargs):
            calls.append(True)
            yield providers.MessageEnd(input_tokens=10, output_tokens=3)

    events = await providers.stream_model(Provider(), get_model("gpt-5.4"), "", [], None, 0, 10)
    async for _ in events:
        pass
    assert calls == [True]
    async with receipt_store() as observer:
        row = (await observer.execute(select(UsageEventRow))).scalar_one()
        assert row.metadata_["state"] == "started"
        assert row.metadata_["usage_status"] == "unknown"


@pytest.mark.asyncio
async def test_embedding_batches_and_cache_hits_record_only_real_calls(receipt_store, monkeypatch):
    from cyrenza.rag import embeddings

    monkeypatch.setattr(embeddings, "_BATCH_SIZE", 1)
    monkeypatch.setattr(embeddings, "_cache", {})
    monkeypatch.setattr(embeddings, "_resolve_provider", lambda: embeddings._EmbedProvider("openai", "https://api.openai.com/v1", "test", "embedding-test", 2))
    monkeypatch.setattr(embeddings, "_authorize_embedding", lambda *args: replace(DECISION, purpose="embedding"))
    calls = []

    async def create(**kwargs):
        async with receipt_store() as observer:
            rows = (await observer.execute(select(UsageEventRow))).scalars().all()
            assert sum(row.metadata_["state"] == "started" for row in rows) == 1
        calls.append(kwargs["input"])
        return SimpleNamespace(data=[SimpleNamespace(embedding=[0.1, 0.2])], usage=SimpleNamespace(prompt_tokens=8), _request_id=f"embedding-{len(calls)}")

    client = SimpleNamespace(embeddings=SimpleNamespace(create=create), close=AsyncMock())
    monkeypatch.setattr(embeddings, "_client", lambda p: client)
    assert await embeddings.async_embed_batch(["one", "two"]) == [[0.1, 0.2], [0.1, 0.2]]
    assert await embeddings.async_embed_text("three") == [0.1, 0.2]
    assert await embeddings.async_embed_text("three") == [0.1, 0.2]
    assert calls == [["one"], ["two"], ["three"]]
    async with receipt_store() as observer:
        rows = (await observer.execute(select(UsageEventRow))).scalars().all()
        assert len(rows) == 3
        assert all(row.metadata_["input_tokens"] == 8 for row in rows)
        assert all(row.metadata_["requests"] == 1 for row in rows)
        assert all(row.total_tokens == 0 for row in rows)
        assert {row.metadata_["provider_request_id"] for row in rows} == {"embedding-1", "embedding-2", "embedding-3"}


@pytest.mark.asyncio
async def test_embedding_revocation_stops_later_batches(receipt_store, monkeypatch):
    from cyrenza.rag import embeddings
    from cyrenza.security.ai_egress import AIEgressDeniedError

    monkeypatch.setattr(embeddings, "_BATCH_SIZE", 1)
    monkeypatch.setattr(embeddings, "_resolve_provider", lambda: embeddings._EmbedProvider("openai", "https://api.openai.com/v1", "test", "embedding-test", 2))
    authorizations = []

    def authorize(*args):
        authorizations.append(True)
        if len(authorizations) == 2:
            raise AIEgressDeniedError("Contract revoked")
        return DECISION

    monkeypatch.setattr(embeddings, "_authorize_embedding", authorize)
    create = AsyncMock(return_value=SimpleNamespace(data=[SimpleNamespace(embedding=[0.1, 0.2])], usage=None, _request_id="embed-first"))
    client = SimpleNamespace(embeddings=SimpleNamespace(create=create), close=AsyncMock())
    monkeypatch.setattr(embeddings, "_client", lambda p: client)
    with pytest.raises(AIEgressDeniedError):
        await embeddings.async_embed_batch(["allowed", "revoked"])
    assert create.await_count == 1
    client.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_search_retries_record_unknown_failure_and_observed_success(receipt_store, monkeypatch):
    import httpx

    from cyrenza.security import ai_egress
    from cyrenza.tools import web_search

    monkeypatch.setattr(web_search, "_PARALLEL_RETRY_DELAYS", (0,))
    monkeypatch.setattr(ai_egress, "authorize_ai_egress", lambda **kwargs: replace(DECISION, provider=kwargs["provider"], endpoint=kwargs["endpoint"]))
    responses = [
        httpx.Response(503, request=httpx.Request("POST", web_search.PARALLEL_SEARCH_URL)),
        httpx.Response(200, request=httpx.Request("POST", web_search.PARALLEL_SEARCH_URL), json={"results": []}, headers={"x-request-id": "search-success"}),
    ]
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.post.side_effect = responses
    monkeypatch.setattr(web_search.httpx, "AsyncClient", lambda **kwargs: client)
    result = await web_search._search_parallel("private acquisition research", "secret")
    assert not result.is_error
    assert client.post.await_count == 2
    async with receipt_store() as observer:
        rows = (await observer.execute(select(UsageEventRow))).scalars().all()
        assert len(rows) == 2
        failed = next(row for row in rows if row.metadata_["state"] == "failed")
        succeeded = next(row for row in rows if row.metadata_["state"] == "completed")
        assert failed.metadata_["usage_status"] == "unknown"
        assert failed.metadata_["input_tokens"] is None
        assert succeeded.metadata_["requests"] == 1
        assert succeeded.metadata_["usage_status"] == "request_only"
        assert succeeded.metadata_["provider_request_id"] == "search-success"
        assert "private acquisition" not in str([row.metadata_ for row in rows])


@pytest.mark.asyncio
async def test_search_accounting_outage_does_not_retry_or_fallback(monkeypatch):
    from cyrenza.tools import web_search

    monkeypatch.setattr(web_search, "get_settings", lambda: SimpleNamespace(parallel_api_key="test", serper_api_key="test"))
    monkeypatch.setattr(usage, "begin_attempt", AsyncMock(side_effect=usage.ProviderAccountingUnavailableError("unavailable")))
    client = AsyncMock()
    client.__aenter__.return_value = client
    monkeypatch.setattr(web_search.httpx, "AsyncClient", lambda **kwargs: client)
    result = await web_search._dispatch_general_search("confidential context", 5)
    assert result.is_error
    client.post.assert_not_awaited()
    assert usage.begin_attempt.await_count == 1


@pytest.mark.asyncio
async def test_bedrock_embeddings_record_each_native_call(receipt_store, monkeypatch):
    import io
    import json

    from cyrenza.rag import embeddings

    monkeypatch.setattr(embeddings, "_resolve_provider", lambda: embeddings._EmbedProvider("bedrock", None, "aws", "titan-test", 2))
    monkeypatch.setattr(embeddings, "_authorize_embedding", lambda *args: replace(DECISION, provider="bedrock"))
    bodies = []

    def invoke_model(**kwargs):
        text = json.loads(kwargs["body"])["inputText"]
        body = io.BytesIO(json.dumps({"embedding": [0.1, 0.2], "inputTextTokenCount": len(text)}).encode())
        bodies.append(body)
        return {"body": body, "ResponseMetadata": {"RequestId": f"bedrock-{text}"}}

    monkeypatch.setattr(embeddings, "_get_bedrock_client", lambda: SimpleNamespace(invoke_model=invoke_model))
    result = await embeddings.async_embed_batch(["one", "second"])
    assert result == [[0.1, 0.2], [0.1, 0.2]]
    assert all(body.closed for body in bodies)
    async with receipt_store() as observer:
        rows = (await observer.execute(select(UsageEventRow))).scalars().all()
        assert len(rows) == 2
        assert sorted(row.metadata_["input_tokens"] for row in rows) == [3, 6]
        assert all(row.metadata_["state"] == "completed" for row in rows)
