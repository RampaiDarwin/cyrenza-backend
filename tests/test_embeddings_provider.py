"""Pluggable embeddings provider (remediation Phase 1.1).

Verifies provider dispatch + LOUD failure without any network call. Live
calls (Gemini / Ollama) are validated when a key / local model is available.
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from cyrenza.rag import embeddings as E  # noqa: N812 — conventional short alias in this test


def _s(**over) -> SimpleNamespace:
    base = dict(
        embedding_provider="openai",
        embedding_model="text-embedding-3-small",
        embedding_dimensions=1536,
        embedding_model_gemini="gemini-embedding-001",
        embedding_model_local="nomic-embed-text",
        google_api_key="",
        openai_api_key="",
        openai_base_url="",
        embedding_cache_maxsize=100,
        environment="test",
        ai_egress_policy_json="",
        embedding_base_url="",
        embedding_model_bedrock="amazon.titan-embed-text-v2:0",
        embedding_dimensions_bedrock=1024,
        aws_region="us-east-1",
    )
    base.update(over)
    return SimpleNamespace(**base)


def _patch(monkeypatch, **over):
    monkeypatch.setattr("cyrenza.rag.embeddings.get_settings", lambda: _s(**over))


def test_resolve_openai(monkeypatch):
    _patch(monkeypatch, openai_api_key="sk-x")
    p = E._resolve_provider()
    assert p.name == "openai" and p.base_url == "https://api.openai.com/v1"
    assert p.dimensions == 1536 and p.api_key == "sk-x"


def test_resolve_gemini(monkeypatch):
    _patch(monkeypatch, embedding_provider="gemini", google_api_key="g-key")
    p = E._resolve_provider()
    assert p.name == "gemini" and "generativelanguage" in p.base_url
    assert p.model == "gemini-embedding-001" and p.dimensions == 768
    assert p.api_key == "g-key"


def test_embedding_cache_keys_separate_firms_dimensions_and_policy(monkeypatch):
    from cyrenza.db import _current_tenant_id

    _patch(monkeypatch, openai_api_key="sk-x")
    token = _current_tenant_id.set("firm-one")
    try:
        first = E._cache_key("same evidence")
        _current_tenant_id.set("firm-two")
        assert E._cache_key("same evidence") != first
        _current_tenant_id.set("firm-one")
        _patch(monkeypatch, openai_api_key="sk-x", embedding_dimensions=768)
        assert E._cache_key("same evidence") != first
        _patch(monkeypatch, openai_api_key="sk-x", ai_egress_policy_json="changed approval")
        assert E._cache_key("same evidence") != first
    finally:
        _current_tenant_id.reset(token)


def test_resolve_ollama(monkeypatch):
    _patch(monkeypatch, embedding_provider="ollama", openai_base_url="http://localhost:11434/v1")
    p = E._resolve_provider()
    assert p.name == "ollama" and p.base_url == "http://localhost:11434/v1"
    assert p.model == "nomic-embed-text" and p.api_key == "local"


def test_active_dimension(monkeypatch):
    _patch(monkeypatch, embedding_provider="gemini", google_api_key="g")
    assert E.active_embedding_dimension() == 768
    _patch(monkeypatch, openai_api_key="x")
    assert E.active_embedding_dimension() == 1536


def test_embeddings_configured(monkeypatch):
    _patch(monkeypatch)  # openai, no key
    assert E.embeddings_configured() is False
    _patch(monkeypatch, openai_api_key="x")
    assert E.embeddings_configured() is True
    _patch(monkeypatch, embedding_provider="ollama")  # ollama needs no key
    assert E.embeddings_configured() is True


def test_async_embed_batch_loud_failure_no_key(monkeypatch):
    _patch(monkeypatch, embedding_provider="gemini")  # gemini, empty google key
    with pytest.raises(E.EmbeddingsUnavailableError):
        asyncio.run(E.async_embed_batch(["hello"]))


def test_unavailable_is_runtimeerror_for_backcompat():
    # Existing callers catch RuntimeError/Exception and degrade — preserve that.
    assert issubclass(E.EmbeddingsUnavailableError, RuntimeError)


def test_empty_input_returns_empty(monkeypatch):
    _patch(monkeypatch)  # no key, but empty input must short-circuit before any check
    assert asyncio.run(E.async_embed_batch([])) == []


def test_async_client_closes_when_embedding_fails(monkeypatch):
    _patch(monkeypatch, openai_api_key="sk-test")
    client = MagicMock()
    client.embeddings.create = AsyncMock(side_effect=RuntimeError("provider failed"))
    client.close = AsyncMock()
    monkeypatch.setattr(E, "_client", lambda *_args, **_kwargs: client)

    with pytest.raises(RuntimeError, match="provider failed"):
        asyncio.run(E.async_embed_batch(["hello"]))

    client.close.assert_awaited_once_with()
