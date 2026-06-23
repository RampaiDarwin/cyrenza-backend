"""Embeddings — pluggable provider (OpenAI / Gemini / Ollama).

Remediation Phase 1.1: the embedding layer used to be OpenAI-only with no
fallback — a single point of failure that silently killed agent routing, vault
indexing + search, firm-knowledge, and memory the moment the OpenAI key was
absent. All three supported providers expose an OpenAI-compatible /embeddings
endpoint, so ONE code path serves them, parameterised by (base_url, api_key,
model):

  openai -> api.openai.com               text-embedding-3-small (1536d)
  gemini -> Google AI Studio OAI-compat  text-embedding-004     (768d)
  ollama -> settings.openai_base_url      nomic-embed-text       (768d)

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
    # default: openai
    return _EmbedProvider(
        "openai",
        None,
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
    env = {"gemini": "GOOGLE_API_KEY", "openai": "OPENAI_API_KEY"}.get(p.name, "")
    return EmbeddingsUnavailableError(
        f"Embeddings provider '{p.name}' is not configured"
        + (f" — set {env} or change EMBEDDING_PROVIDER." if env else ".")
    )


def _client(p: _EmbedProvider, *, is_async: bool):
    import openai

    cls = openai.AsyncOpenAI if is_async else openai.OpenAI
    return cls(api_key=p.api_key, base_url=p.base_url)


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
    # Provider-scoped so a provider switch doesn't serve stale-dimension vectors.
    p = _resolve_provider()
    return hashlib.sha256(f"{p.name}:{p.model}:{text}".encode()).hexdigest()[:24]


def embed_batch(texts: list[str]) -> list[list[float]]:
    """Embed multiple texts via the configured provider. Returns vectors."""
    if not texts:
        return []
    p = _resolve_provider()
    if not p.api_key:
        raise _missing_key_error(p)
    client = _client(p, is_async=False)
    out: list[list[float]] = []
    for i in range(0, len(texts), _BATCH_SIZE):
        resp = client.embeddings.create(**_request_kwargs(p, texts[i:i + _BATCH_SIZE]))
        out.extend(item.embedding for item in resp.data)
    return out


async def async_embed_batch(texts: list[str]) -> list[list[float]]:
    """Async embed multiple texts via the configured provider."""
    if not texts:
        return []
    p = _resolve_provider()
    if not p.api_key:
        raise _missing_key_error(p)
    client = _client(p, is_async=True)
    out: list[list[float]] = []
    for i in range(0, len(texts), _BATCH_SIZE):
        resp = await client.embeddings.create(
            **_request_kwargs(p, texts[i:i + _BATCH_SIZE])
        )
        out.extend(item.embedding for item in resp.data)
    return out


def embed_text(text: str) -> list[float]:
    """Embed a single text string (cached)."""
    cache = _get_cache()
    key = _cache_key(text)
    if key in cache:
        return cache[key]
    result = embed_batch([text])[0]
    cache[key] = result
    return result


async def async_embed_text(text: str) -> list[float]:
    """Async embed a single text string (cached)."""
    cache = _get_cache()
    key = _cache_key(text)
    if key in cache:
        return cache[key]
    result = (await async_embed_batch([text]))[0]
    cache[key] = result
    return result
