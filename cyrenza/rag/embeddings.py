"""Embeddings — pluggable provider (OpenAI / Gemini / Ollama).

Remediation Phase 1.1: the embedding layer used to be OpenAI-only with no
fallback — a single point of failure that silently killed agent routing, vault
indexing + search, firm-knowledge, and memory the moment the OpenAI key was
absent. All three supported providers expose an OpenAI-compatible /embeddings
endpoint, so ONE code path serves them, parameterised by (base_url, api_key,
model):

  openai  -> api.openai.com               text-embedding-3-small     (1536d)
  gemini  -> Google AI Studio OAI-compat  text-embedding-004         (768d)
  ollama  -> settings.embedding_base_url  nomic-embed-text           (768d)
  bedrock -> AWS bedrock-runtime          amazon.titan-embed-text-v2 (1024d)

The bedrock provider (2026-07-02, infrastructure-charter alignment: ALL inference
on Bedrock) does not speak the OpenAI protocol — it calls
``bedrock-runtime.invoke_model`` via the standard AWS credential chain (same as
the chat transport), one text per request, batched with a small thread pool on
the async path. Titan v2 embeds at 1024/512/256 dims (768 unsupported) — flipping
from a 768-dim provider REQUIRES the corpus re-index the note below describes.

Pick with ``settings.embedding_provider``. Failure is LOUD: a missing
key/endpoint raises ``EmbeddingsUnavailableError`` (a RuntimeError subclass, so
existing callers that catch RuntimeError/Exception still degrade) and the
boot + /health checks surface it, rather than a silent empty result.

NOTE: the Weaviate store uses ``Vectorizer.none()`` and infers the dimension
from the first stored vector. All vectors in a collection must share one
dimension; switching providers on a NON-EMPTY corpus requires a re-index. On
an empty corpus it is clean.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

import structlog

from cyrenza.config import get_settings

logger = structlog.get_logger(__name__)

_GEMINI_OPENAI_BASE = "https://generativelanguage.googleapis.com/v1beta/openai/"
_BATCH_SIZE = 512

# Bounded LRU cache — prevents unbounded memory growth.
_cache: Any = None


class EmbeddingsUnavailableError(RuntimeError):
    """The configured embedding provider has no usable key/endpoint."""


@dataclass(frozen=True)
class _EmbedProvider:
    name: str
    base_url: str | None
    api_key: str
    model: str
    dimensions: int | None  # only OpenAI accepts the `dimensions` request param


def _resolve_provider() -> _EmbedProvider:
    """Resolve the active embedding provider from settings. Pure — no I/O."""
    s = get_settings()
    provider = (s.embedding_provider or "openai").strip().lower()
    if provider == "gemini":
        return _EmbedProvider(
            "gemini",
            _GEMINI_OPENAI_BASE,
            s.google_api_key or "",
            s.embedding_model_gemini or "gemini-embedding-001",
            # gemini-embedding-001 is natively 3072-dim; request 768 (Matryoshka,
            # honored by the compat endpoint) to keep the 768-dim store contract.
            768,
        )
    if provider == "ollama":
        # 2026-06-13: deliberately NOT openai_base_url — that var now
        # carries the Azure Foundry chat endpoint; reusing it here sent
        # embedding calls to the chat provider. nomic-embed-text is
        # 768-dim, matching the store contract (no re-index on the
        # gemini -> ollama flip for fresh tenants).
        return _EmbedProvider(
            "ollama",
            (s.embedding_base_url or "http://localhost:11434/v1"),
            "local",  # ollama ignores the key
            s.embedding_model_local or "nomic-embed-text",
            768,
        )
    if provider == "bedrock":
        # AWS credential chain (env / profile), same as the chat transport;
        # no api_key concept — the sentinel keeps the missing-key guard happy.
        return _EmbedProvider(
            "bedrock",
            None,
            "aws-credential-chain",
            s.embedding_model_bedrock or "amazon.titan-embed-text-v2:0",
            int(s.embedding_dimensions_bedrock or 1024),
        )
    # default: openai
    return _EmbedProvider(
        "openai",
        "https://api.openai.com/v1",
        s.openai_api_key or "",
        s.embedding_model,
        s.embedding_dimensions,
    )


def active_embedding_dimension() -> int | None:
    """Best-effort known dimension of the active provider (diagnostics / store
    config). None when the provider doesn't pin a known dimension."""
    p = _resolve_provider()
    if p.dimensions:
        return p.dimensions
    return {"text-embedding-004": 768, "nomic-embed-text": 768}.get(p.model)


def embeddings_configured() -> bool:
    """True if the active provider has a usable key/endpoint (config-level
    check for /health; does NOT make a network call)."""
    p = _resolve_provider()
    return p.name == "ollama" or bool(p.api_key)


def _missing_key_error(p: _EmbedProvider) -> EmbeddingsUnavailableError:
    env = {
        "gemini": "GOOGLE_API_KEY",
        "openai": "OPENAI_API_KEY",
        "bedrock": "AWS credentials (standard chain)",
    }.get(p.name, "")
    return EmbeddingsUnavailableError(
        f"Embeddings provider '{p.name}' is not configured"
        + (f" — set {env} or change EMBEDDING_PROVIDER." if env else ".")
    )


# --- Bedrock (Titan) path — invoke_model, one text per call -----------------
_bedrock_client: Any = None


def _get_bedrock_client():
    global _bedrock_client
    if _bedrock_client is None:
        import boto3
        from botocore.config import Config

        _bedrock_client = boto3.client(
            "bedrock-runtime",
            region_name=get_settings().aws_region or "us-east-1",
            config=Config(retries={"total_max_attempts": 1}, connect_timeout=10, read_timeout=30),
        )
    return _bedrock_client


def _bedrock_embed_one(client: Any, p: _EmbedProvider, text: str) -> tuple[dict, str | None]:
    import json as _json

    body = {"inputText": text, "dimensions": p.dimensions, "normalize": True}
    resp = client.invoke_model(
        modelId=p.model,
        contentType="application/json",
        accept="application/json",
        body=_json.dumps(body),
    )
    try:
        payload = _json.loads(resp["body"].read())
    finally:
        resp["body"].close()
    return payload, resp.get("ResponseMetadata", {}).get("RequestId")



async def _bedrock_embed_batch_async(
    p: _EmbedProvider, texts: list[str], purpose: str, data_class: str, concurrency: int = 8
) -> list[list[float]]:
    """boto3 is sync — fan the per-text calls across a small thread pool so bulk
    indexing isn't serialised on network latency."""
    import asyncio

    from cyrenza.llm.usage import metered_call
    from cyrenza.security.model_release import authorize_model_release

    sem = asyncio.Semaphore(concurrency)

    async def one(t: str) -> list[float]:
        async with sem:
            client = _get_bedrock_client()
            decision = _authorize_embedding(p, client, purpose, data_class)
            decision = await authorize_model_release(decision, p.model)
            payload, _ = await metered_call(
                decision, p.model,
                lambda: asyncio.to_thread(_bedrock_embed_one, client, p, t),
                usage_of=lambda result: _embedding_usage(result[0].get("inputTextTokenCount")),
                request_id_of=lambda result: result[1],
                reservation_units={"input_tokens":len(t.encode("utf-8"))+512,"output_tokens":0,
                    "cache_read_tokens":0,"cache_write_tokens":0,"requests":1},
            )
            return payload["embedding"]

    # Cancel unstarted siblings on failure. Started calls retain independent
    # receipts, including unknown usage when a thread outlives cancellation.
    # supervised: gather awaits every child; finally cancels and drains unfinished children.
    tasks = [asyncio.create_task(one(t)) for t in texts]
    try:
        return list(await asyncio.gather(*tasks))
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def _client(p: _EmbedProvider):
    import openai

    return openai.AsyncOpenAI(api_key=p.api_key, base_url=p.base_url, max_retries=0)


def _embedding_usage(tokens: Any) -> dict[str, int] | None:
    if type(tokens) is not int or tokens < 0:
        return None
    return {"input_tokens": tokens, "output_tokens": 0, "cache_read_tokens": 0, "cache_write_tokens": 0}


def _authorize_embedding(p: _EmbedProvider, client: Any, purpose: str, data_class: str):
    from cyrenza.security.ai_egress import LOCAL_ENVIRONMENTS, authorize_ai_egress, endpoint_region

    if get_settings().environment in LOCAL_ENVIRONMENTS:
        endpoint, region = "", "local"
    elif p.name == "bedrock":
        endpoint, region = str(client.meta.endpoint_url), str(client.meta.region_name)
    else:
        endpoint = str(client.base_url)
        region = endpoint_region(endpoint)
    return authorize_ai_egress(
        provider="google" if p.name == "gemini" else p.name,
        endpoint=endpoint, region=region, purpose=purpose, data_class=data_class,
    )


def _request_kwargs(p: _EmbedProvider, batch: list[str]) -> dict[str, Any]:
    kwargs: dict[str, Any] = {"model": p.model, "input": batch}
    if p.dimensions:  # OpenAI + Gemini (gemini-embedding-001) accept `dimensions`
        kwargs["dimensions"] = p.dimensions
    return kwargs


def _get_cache() -> Any:
    global _cache
    if _cache is None:
        from cachetools import LRUCache

        _cache = LRUCache(maxsize=get_settings().embedding_cache_maxsize)
    return _cache


def _cache_key(text: str) -> str:
    from cyrenza.db import get_current_tenant

    p = _resolve_provider()
    settings = get_settings()
    scope = (
        get_current_tenant(), p.name, p.base_url, p.model, p.dimensions,
        settings.aws_region, settings.ai_egress_policy_json,
    )
    return hashlib.sha256(f"{scope!r}:{text}".encode()).hexdigest()



async def async_embed_batch(
    texts: list[str],
    *,
    egress_purpose: str = "embedding",
    egress_data_class: str = "vault_evidence",
) -> list[list[float]]:
    """Async embed multiple texts via the configured provider."""
    if not texts:
        return []
    p = _resolve_provider()
    if not p.api_key:
        raise _missing_key_error(p)
    if p.name == "bedrock":
        return await _bedrock_embed_batch_async(p, texts, egress_purpose, egress_data_class)
    from cyrenza.llm.usage import metered_call
    from cyrenza.security.model_release import authorize_model_release

    client = _client(p)
    try:
        out: list[list[float]] = []
        for i in range(0, len(texts), _BATCH_SIZE):
            decision = _authorize_embedding(p, client, egress_purpose, egress_data_class)
            decision = await authorize_model_release(decision, p.model)
            batch = texts[i:i + _BATCH_SIZE]

            async def send(batch: list[str] = batch):
                return await client.embeddings.create(**_request_kwargs(p, batch))

            resp = await metered_call(
                decision, p.model,
                send,
                usage_of=lambda result: _embedding_usage(getattr(getattr(result, "usage", None), "prompt_tokens", None)),
                request_id_of=lambda result: getattr(result, "_request_id", None),
                reservation_units={"input_tokens":sum(len(text.encode("utf-8"))+512 for text in batch),
                    "output_tokens":0,"cache_read_tokens":0,"cache_write_tokens":0,"requests":1},
            )
            out.extend(item.embedding for item in resp.data)
        return out
    finally:
        await client.close()



async def async_embed_text(
    text: str,
    *,
    egress_purpose: str = "retrieval",
    egress_data_class: str = "vault_evidence",
) -> list[float]:
    """Async embed a single text string (cached)."""
    cache = _get_cache()
    key = _cache_key(text)
    if key in cache:
        return cache[key]
    result = (await async_embed_batch(
        [text],
        egress_purpose=egress_purpose,
        egress_data_class=egress_data_class,
    ))[0]
    cache[key] = result
    return result
