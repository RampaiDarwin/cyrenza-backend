"""
Embeddings — OpenAI text-embedding-3-small.
"""

from __future__ import annotations

import hashlib
import logging
from typing import Any

import structlog

from cyrenza.config import get_settings

logger = structlog.get_logger(__name__)

# Bounded LRU cache — prevents unbounded memory growth
_cache: Any = None


def _get_cache() -> Any:
    """Lazy-init LRU cache (settings not available at import time)."""
    global _cache
    if _cache is None:
        from cachetools import LRUCache
        _cache = LRUCache(maxsize=get_settings().embedding_cache_maxsize)
    return _cache


def embed_text(text: str) -> list[float]:
    """Embed a single text string. Returns vector."""
    cache = _get_cache()
    cache_key = _cache_key(text)
    if cache_key in cache:
        return cache[cache_key]

    result = embed_batch([text])[0]
    cache[cache_key] = result
    return result


def embed_batch(texts: list[str]) -> list[list[float]]:
    """Embed multiple texts. Returns list of vectors."""
    settings = get_settings()

    if not settings.openai_api_key:
        raise RuntimeError("OpenAI API key not configured (needed for embeddings)")

    import openai
    client = openai.OpenAI(api_key=settings.openai_api_key)

    # OpenAI batch limit is 2048 texts
    all_embeddings: list[list[float]] = []
    batch_size = 512

    for i in range(0, len(texts), batch_size):
        batch = texts[i:i + batch_size]
        response = client.embeddings.create(
            model=settings.embedding_model,
            input=batch,
            dimensions=settings.embedding_dimensions,
        )
        batch_embeddings = [item.embedding for item in response.data]
        all_embeddings.extend(batch_embeddings)

    return all_embeddings


async def async_embed_text(text: str) -> list[float]:
    """Async version of embed_text."""
    cache = _get_cache()
    cache_key = _cache_key(text)
    if cache_key in cache:
        return cache[cache_key]

    result = (await async_embed_batch([text]))[0]
    cache[cache_key] = result
    return result


async def async_embed_batch(texts: list[str]) -> list[list[float]]:
    """Async embed multiple texts."""
    settings = get_settings()

    if not settings.openai_api_key:
        raise RuntimeError("OpenAI API key not configured (needed for embeddings)")

    import openai
    client = openai.AsyncOpenAI(api_key=settings.openai_api_key)

    all_embeddings: list[list[float]] = []
    batch_size = 512

    for i in range(0, len(texts), batch_size):
        batch = texts[i:i + batch_size]
        response = await client.embeddings.create(
            model=settings.embedding_model,
            input=batch,
            dimensions=settings.embedding_dimensions,
        )
        batch_embeddings = [item.embedding for item in response.data]
        all_embeddings.extend(batch_embeddings)

    return all_embeddings


def _cache_key(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]
