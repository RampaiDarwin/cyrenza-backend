"""Anthropic transport switch — api.anthropic.com vs Amazon Bedrock.

Pre-wired for the AWS Activate credits path (2026-06-10): with
ANTHROPIC_TRANSPORT=bedrock the provider must construct AsyncAnthropicBedrock
from the AWS credential chain and collapse every Anthropic model id to
settings.bedrock_model_id (Bedrock uses inference-profile ids). The default
"api" transport must be byte-for-byte unaffected. SDK clients are faked —
no network, no credentials.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import anthropic

from cyrenza.llm import providers as prov
from cyrenza.llm.registry import get_model


class _FakeStream:
    """Async-iterable with get_final_message(), as the SDK's stream object."""

    def __aiter__(self):
        return self

    async def __anext__(self):
        raise StopAsyncIteration

    async def get_final_message(self):
        return SimpleNamespace(
            stop_reason="end_turn",
            usage=SimpleNamespace(
                input_tokens=7,
                output_tokens=11,
                cache_read_input_tokens=0,
                cache_creation_input_tokens=0,
            ),
        )


class _FakeStreamCtx:
    async def __aenter__(self):
        return _FakeStream()

    async def __aexit__(self, *args):
        return False


class _FakeClient:
    instances: list[_FakeClient] = []

    def __init__(self, **kwargs):
        self.init_kwargs = kwargs
        self.stream_kwargs: list[dict] = []
        _FakeClient.instances.append(self)
        self.messages = SimpleNamespace(stream=self._stream)

    def _stream(self, **kwargs):
        self.stream_kwargs.append(kwargs)
        return _FakeStreamCtx()


def _settings(transport: str, bedrock_model_id: str = "") -> SimpleNamespace:
    return SimpleNamespace(
        anthropic_transport=transport,
        anthropic_api_key="test-key",
        aws_region="af-south-1",
        bedrock_model_id=bedrock_model_id,
        bedrock_model_id_background="",
        bedrock_model_id_expert="",
    )


def _drive(provider, model_id="claude-sonnet-4-6"):
    async def run():
        events = []
        async for ev in provider.stream(
            model=get_model(model_id),
            system_prompt="system",
            messages=[{"role": "user", "content": "hi"}],
            tools=None,
            temperature=0.3,
            max_tokens=64,
        ):
            events.append(ev)
        return events

    return asyncio.run(run())


def test_default_api_transport_unchanged(monkeypatch):
    _FakeClient.instances = []
    monkeypatch.setattr(anthropic, "AsyncAnthropic", _FakeClient)
    monkeypatch.setattr(
        anthropic, "AsyncAnthropicBedrock", _FakeClient, raising=False
    )
    monkeypatch.setattr(prov, "get_settings", lambda: _settings("api"))

    provider = prov.AnthropicProvider()
    events = _drive(provider)

    client = _FakeClient.instances[0]
    assert client.init_kwargs == {"api_key": "test-key", "max_retries": 0}
    assert client.stream_kwargs[0]["model"] == "claude-sonnet-4-6"
    assert events and events[-1].input_tokens == 7


def test_bedrock_transport_constructs_bedrock_client(monkeypatch):
    _FakeClient.instances = []
    captured: dict = {}

    class _FakeBedrock(_FakeClient):
        def __init__(self, **kwargs):
            captured.update(kwargs)
            super().__init__(**kwargs)

    monkeypatch.setattr(anthropic, "AsyncAnthropic", _FakeClient)
    monkeypatch.setattr(
        anthropic, "AsyncAnthropicBedrock", _FakeBedrock, raising=False
    )
    monkeypatch.setattr(prov, "get_settings", lambda: _settings("bedrock"))

    provider = prov.AnthropicProvider()
    client = provider._get_client()

    assert isinstance(client, _FakeBedrock)
    assert captured == {"aws_region": "af-south-1", "max_retries": 0}
    # cached — second call returns the same client
    assert provider._get_client() is client


def test_bedrock_model_id_collapses_anthropic_ids(monkeypatch):
    _FakeClient.instances = []
    monkeypatch.setattr(anthropic, "AsyncAnthropic", _FakeClient)
    monkeypatch.setattr(
        anthropic, "AsyncAnthropicBedrock", _FakeClient, raising=False
    )
    monkeypatch.setattr(
        prov,
        "get_settings",
        lambda: _settings("bedrock", "us.anthropic.claude-test-v1:0"),
    )

    provider = prov.AnthropicProvider()
    _drive(provider, "claude-opus-4-6")

    client = _FakeClient.instances[0]
    assert client.stream_kwargs[0]["model"] == "us.anthropic.claude-test-v1:0"


def test_api_transport_ignores_bedrock_model_id(monkeypatch):
    _FakeClient.instances = []
    monkeypatch.setattr(anthropic, "AsyncAnthropic", _FakeClient)
    monkeypatch.setattr(
        anthropic, "AsyncAnthropicBedrock", _FakeClient, raising=False
    )
    monkeypatch.setattr(
        prov,
        "get_settings",
        lambda: _settings("api", "us.anthropic.claude-test-v1:0"),
    )

    provider = prov.AnthropicProvider()
    _drive(provider)

    client = _FakeClient.instances[0]
    assert client.stream_kwargs[0]["model"] == "claude-sonnet-4-6"
