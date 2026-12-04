"""Exact deployment approval, evidence integrity, pilot scope and rollback."""

from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from cyrenza.security.ai_egress import AIEgressDeniedError
from cyrenza.security.model_release import authorize_model_release, verify_model_release
from tests.release_signing import PUBLIC_KEYS, sign_release
from tests.test_provider_attempt_receipts import DECISION

NOW = datetime(2026, 9, 5, tzinfo=UTC)
COMMIT = "a" * 40


@pytest.fixture(autouse=True)
def test_release_trust(monkeypatch):
    monkeypatch.setattr("cyrenza.security.release_signatures.get_settings",
        lambda:SimpleNamespace(release_signing_public_keys_json=json.dumps(PUBLIC_KEYS)))


@pytest.fixture
def model_bundle(tmp_path):
    evidence = []
    for kind in ("cre_evaluation", "operational_acceptance", "provider_assurance"):
        body = f"Fictional test-only approval artifact: {kind}".encode()
        (tmp_path / f"{kind}.txt").write_bytes(body)
        evidence.append({"kind": kind, "path": f"{kind}.txt", "sha256": hashlib.sha256(body).hexdigest()})
    payload = {
        "schema_version": "model-release-v1", "release_id": "test-release", "commit_sha": COMMIT,
        "environment": "production", "prepared_by": "engineer", "approved_by": "independent-reviewer",
        "issued_at": (NOW - timedelta(days=1)).isoformat(), "expires_at": (NOW + timedelta(days=1)).isoformat(),
        "models": [{"provider": "openai", "endpoint": DECISION.endpoint, "model_id": "candidate-model",
                    "state": "approved", "purposes": ["assistant_turn", "model_inference", "embedding"], "evidence": evidence}],
    }
    path = tmp_path / "release.json"
    path.write_text(json.dumps(sign_release(payload)))
    return path, payload


def check(path, **kwargs):
    return verify_model_release(path, decision=kwargs.pop("decision", DECISION), model_id=kwargs.pop("model_id", "candidate-model"),
                                environment="production", commit_sha=COMMIT, now=NOW, **kwargs)


def test_model_approval_binds_actual_endpoint_model_commit_and_evidence(model_bundle):
    path, _ = model_bundle
    result = check(path)
    assert result["release_id"] == "test-release"
    assert result["manifest_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert len(result["evidence_sha256"]) == 3
    with pytest.raises(ValueError):
        check(path, model_id="unreviewed-model")
    with pytest.raises(ValueError):
        check(path, decision=replace(DECISION, endpoint="https://api.openai.com/v1"))
    with pytest.raises(ValueError):
        check(path, decision=replace(DECISION, purpose="document_synthesis"))


@pytest.mark.parametrize("change", ["expired", "future", "self_approved", "different_commit", "different_environment", "blocked", "duplicate", "tampered", "missing_evidence", "path_escape"])
def test_invalid_or_revoked_release_cannot_dispatch(model_bundle, change):
    path, payload = model_bundle
    if change == "expired":
        payload["expires_at"] = NOW.isoformat()
    elif change == "future":
        payload["issued_at"] = (NOW + timedelta(hours=1)).isoformat()
    elif change == "self_approved":
        payload["approved_by"] = " ENGINEER "
    elif change == "different_commit":
        payload["commit_sha"] = "b" * 40
    elif change == "different_environment":
        payload["environment"] = "staging"
    elif change == "blocked":
        payload["models"][0]["state"] = "blocked"
    elif change == "duplicate":
        payload["models"].append(copy.deepcopy(payload["models"][0]))
    elif change == "tampered":
        (path.parent / "cre_evaluation.txt").write_text("replaced evidence")
    elif change == "missing_evidence":
        payload["models"][0]["evidence"].pop()
    elif change == "path_escape":
        payload["models"][0]["evidence"][0]["path"] = "../unrelated.txt"
    path.write_text(json.dumps(sign_release(payload)))
    with pytest.raises((ValueError, OSError)):
        check(path)


def test_pilot_firms_are_explicit_and_revocation_is_effective_next_call(model_bundle):
    path, payload = model_bundle
    payload["models"][0].update(state="canary", pilot_tenant_ids=["firm-1"])
    path.write_text(json.dumps(sign_release(payload)))
    assert check(path)["state"] == "canary"
    with pytest.raises(ValueError):
        check(path, decision=replace(DECISION, tenant_id="another-firm"))
    payload["models"][0]["state"] = "blocked"
    path.write_text(json.dumps(sign_release(payload)))
    with pytest.raises(ValueError):
        check(path)


@pytest.mark.asyncio
async def test_missing_release_blocks_before_accounting_and_network(monkeypatch):
    from cyrenza.llm import providers, registry, usage
    from cyrenza.security import model_release

    monkeypatch.setattr(model_release, "get_settings", lambda: SimpleNamespace(environment="production", model_release_manifest=""))
    provider = SimpleNamespace(name="openai", stream=AsyncMock())
    monkeypatch.setattr(providers, "get_provider", lambda name: provider)
    monkeypatch.setattr(registry, "live_equivalent_model", lambda model: model)
    monkeypatch.setattr(providers, "get_fallback_models", lambda name: [])
    monkeypatch.setattr(usage, "begin_attempt", AsyncMock())
    with pytest.raises(AIEgressDeniedError):
        await providers.stream_with_fallback(registry.get_model("gpt-5.4"), "private", [], None, 0, 10)
    provider.stream.assert_not_called()
    usage.begin_attempt.assert_not_awaited()


@pytest.mark.asyncio
async def test_approved_model_can_fall_back_after_candidate_revocation(model_bundle, receipt_store, monkeypatch):
    from sqlalchemy import select

    from cyrenza.llm import providers, registry
    from cyrenza.models import UsageEventRow
    from cyrenza.security import ai_egress, model_release

    path, payload = model_bundle
    primary, fallback = registry.get_model("gpt-5.4"), registry.get_model("gpt-5.4-mini")
    payload["issued_at"] = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    payload["expires_at"] = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    payload["models"][0].update(model_id=primary.model_id, state="blocked")
    payload["models"].append({**payload["models"][0], "model_id": fallback.model_id, "state": "approved"})
    path.write_text(json.dumps(sign_release(payload)))
    settings = SimpleNamespace(environment="production", model_release_manifest=str(path), release_commit_sha=COMMIT)
    monkeypatch.setattr(model_release, "get_settings", lambda: settings)
    monkeypatch.setattr(ai_egress, "authorize_ai_egress", lambda **kwargs: replace(DECISION, purpose="model_inference"))
    monkeypatch.setattr(registry, "live_equivalent_model", lambda model: model)
    monkeypatch.setattr(providers, "get_fallback_models", lambda name: [fallback])
    calls = []

    class Provider:
        name = "openai"

        async def stream(self, **kwargs):
            calls.append(kwargs["model"].model_id)
            yield providers.MessageEnd(input_tokens=5, output_tokens=2)

    monkeypatch.setattr(providers, "get_provider", lambda name: Provider())
    events, active, _ = await providers.stream_with_fallback(primary, "private", [], None, 0, 10)
    async for _ in events:
        pass
    assert active == fallback
    assert calls == [fallback.model_id]
    async with receipt_store() as db:
        row = (await db.execute(select(UsageEventRow))).scalar_one()
        assert row.metadata_["model_release"]["release_id"] == "test-release"
        assert row.metadata_["model_release"]["model_id"] == fallback.model_id


@pytest.mark.asyncio
async def test_development_exemption_is_not_a_production_approval(monkeypatch):
    from cyrenza.security import model_release

    monkeypatch.setattr(model_release, "get_settings", lambda: SimpleNamespace(environment="test"))
    result = await authorize_model_release(DECISION, "unpromoted-local-model")
    assert result.model_release == {}


def test_historical_provider_outage_does_not_redirect_models(monkeypatch):
    from cyrenza.config import get_settings
    from cyrenza.llm.registry import get_model, live_equivalent_model

    settings = get_settings()
    monkeypatch.setattr(settings, "chat_provider", "")
    monkeypatch.setattr(settings, "local_model", "")
    monkeypatch.setattr(settings, "anthropic_transport", "api")
    requested = get_model("claude-opus-4-6")
    assert live_equivalent_model(requested) == requested


@pytest.mark.asyncio
async def test_unapproved_embedding_stops_before_provider_dispatch(monkeypatch):
    from cyrenza.rag import embeddings
    from cyrenza.security import model_release

    monkeypatch.setattr(model_release, "get_settings", lambda: SimpleNamespace(environment="production", model_release_manifest=""))
    monkeypatch.setattr(embeddings, "_resolve_provider", lambda: embeddings._EmbedProvider("openai", "https://api.openai.com/v1", "test", "embedding-candidate", 2))
    monkeypatch.setattr(embeddings, "_authorize_embedding", lambda *args: DECISION)
    client = SimpleNamespace(embeddings=SimpleNamespace(create=AsyncMock()), close=AsyncMock())
    monkeypatch.setattr(embeddings, "_client", lambda p: client)
    with pytest.raises(AIEgressDeniedError):
        await embeddings.async_embed_batch(["private document"])
    client.embeddings.create.assert_not_awaited()
    client.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_actual_dispatch_requires_both_firm_contract_and_release(model_bundle, receipt_store, monkeypatch):
    from sqlalchemy import select

    from cyrenza.llm import providers, registry
    from cyrenza.models import UsageEventRow
    from cyrenza.security import ai_egress, model_release
    from tests.test_ai_egress_policy import _policy

    path, payload = model_bundle
    model = registry.get_model("gpt-5.4")
    payload["issued_at"] = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    payload["expires_at"] = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    payload["models"][0]["model_id"] = model.model_id
    path.write_text(json.dumps(sign_release(payload)))
    settings = SimpleNamespace(
        environment="production", model_release_manifest=str(path), release_commit_sha=COMMIT,
        ai_egress_policy_json=_policy(),
    )
    for module in (providers, ai_egress, model_release):
        monkeypatch.setattr(module, "get_settings", lambda: settings)
    provider = providers.OpenAIProvider()
    provider._client = SimpleNamespace(base_url=DECISION.endpoint)
    dispatched = []

    async def stream(**kwargs):
        async with receipt_store() as observer:
            receipt = (await observer.execute(select(UsageEventRow))).scalar_one()
            assert receipt.metadata_["state"] == "started"
            assert receipt.metadata_["model_release"]["release_id"] == "test-release"
            assert receipt.metadata_["policy_fingerprint"]
        dispatched.append(True)
        yield providers.MessageEnd(input_tokens=4, output_tokens=2)

    monkeypatch.setattr(provider, "stream", stream)
    events = await providers.stream_model(provider, model, "confidential", [], None, 0, 10)
    async for _ in events:
        pass
    # Same initialized transport; operator revocation must still apply.
    payload["models"][0]["state"] = "blocked"
    path.write_text(json.dumps(sign_release(payload)))
    with pytest.raises(AIEgressDeniedError):
        await providers.stream_model(provider, model, "confidential", [], None, 0, 10)
    assert dispatched == [True]
    async with receipt_store() as observer:
        assert len((await observer.execute(select(UsageEventRow))).scalars().all()) == 1
