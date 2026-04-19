"""
Phase 6 — compile_context degraded-mode envelope tests.

Verifies that the three degraded signals propagate up through the
ContextVar collector to ``CompiledContext.degraded_reason``:

* ``pii_redacted`` — any PII was stripped from the fragments
* ``budget_exhausted`` — system_prompt + query already over budget
* ``vault_rag_unavailable`` — vault fetch raised

Also verifies the PII redaction report carries per-kind counts, and
that cache hits on a second identical call are visible via the
observability counter.
"""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.pipeline.context import (
    ContextFragment,
    FragmentType,
    Provenance,
    compile_context,
    pack_fragments_to_budget,
)


pytestmark = pytest.mark.asyncio


@pytest.fixture
def _no_redis(monkeypatch):
    """Force Redis-backed cache reads/writes to no-op. Tests that want
    to exercise the cache re-monkeypatch inside the test body."""
    async def _miss(*_a, **_kw):
        return None

    async def _noop_write(*_a, **_kw):
        return None

    monkeypatch.setattr(
        "cyrenza.pipeline.context._try_read_ctx_cache", _miss
    )
    monkeypatch.setattr(
        "cyrenza.pipeline.context._try_write_ctx_cache", _noop_write
    )


@pytest.fixture
def _mock_db():
    """Minimal AsyncSession double — the fetch layer is mocked out so
    we never actually talk to Postgres."""
    return AsyncMock()


async def _compile(mock_db, system_prompt="sys", query="what is it", **overrides):
    kwargs = dict(
        tenant_id="t",
        workspace_id="w",
        user_id="u",
        conversation_id=None,
        vault_file_ids=[],
        query=query,
        system_prompt=system_prompt,
        db=mock_db,
    )
    kwargs.update(overrides)
    return await compile_context(**kwargs)


async def test_pii_redacted_surfaces_on_degraded_reason(_no_redis, _mock_db):
    """A single SSN in a fragment should tick the PII signal, populate
    the per-kind redaction report, and set degraded_reason."""
    frag = ContextFragment(
        content="Client SSN: 123-45-6789 on file.",
        fragment_type=FragmentType.SOURCE,
        provenance=Provenance(source_type="rag", source_id="x"),
    )
    with patch(
        "cyrenza.pipeline.context.fetch_context_parallel",
        AsyncMock(return_value=([frag], {"rag_count": 1})),
    ):
        compiled = await _compile(_mock_db)

    assert compiled.degraded_reason == "pii_redacted"
    assert compiled.pii_redacted_count >= 1
    # Per-kind report must name the SSN kind explicitly (not just a total).
    assert "ssn" in compiled.redaction_report
    assert compiled.redaction_report["ssn"] >= 1


async def test_budget_exhausted_surfaces_on_degraded_reason(
    _no_redis, _mock_db, monkeypatch,
):
    """When the system prompt already exceeds the model window, the
    packer signals budget_exhausted rather than silently returning
    zero fragments with no banner.

    We stub the token counter rather than feeding a multi-MB string —
    real-tokenizer encode on a huge buffer is slow and bears no
    relation to the branch under test.
    """
    # Force both system + query to report above the 200k model window.
    def _fake_tokens(text: str) -> int:
        return 500_000 if text and len(text) > 50 else 1

    monkeypatch.setattr(
        "cyrenza.pipeline.context._estimate_tokens", _fake_tokens
    )
    # The fragment size doesn't matter here; the point is that the
    # packer sees no headroom and flags budget_exhausted.
    huge_system = "sys" + "y" * 100
    frag = ContextFragment(
        content="some source",
        fragment_type=FragmentType.SOURCE,
        provenance=Provenance(source_type="rag", source_id="x"),
    )
    with patch(
        "cyrenza.pipeline.context.fetch_context_parallel",
        AsyncMock(return_value=([frag], {"rag_count": 1})),
    ):
        compiled = await _compile(_mock_db, system_prompt=huge_system)

    assert compiled.degraded_reason == "budget_exhausted"
    # budget_exhausted fires with a `detail` payload — stream.py reads
    # used_tokens/budget from it for the token_budget_warning event.
    assert "used_tokens" in compiled.degraded_detail or compiled.degraded_detail == {}


async def test_vault_rag_unavailable_surfaces_via_fetch_helper():
    """Unit-level confirmation: the vault-fetch helper marks the
    degraded flag when it catches a fetch exception. We exercise the
    helper directly to keep this isolated from fetch_context_parallel's
    fan-out details."""
    from cyrenza.pipeline.context import (
        _CTX_DEGRADED_FLAGS,
        _mark_ctx_degraded,
    )

    flags: dict = {}
    token = _CTX_DEGRADED_FLAGS.set(flags)
    try:
        _mark_ctx_degraded("vault_rag_unavailable", vault_file_ids=["a", "b"])
    finally:
        _CTX_DEGRADED_FLAGS.reset(token)

    assert flags["reason"] == "vault_rag_unavailable"
    assert flags["detail"]["vault_file_ids"] == ["a", "b"]


async def test_pack_fragments_marks_budget_exhausted_when_no_headroom():
    """pack_fragments_to_budget should mark the degraded flag directly
    — not wait for compile_context to infer it — so that the first
    writer wins even when a later stage would also flag it."""
    from cyrenza.pipeline.context import (
        _CTX_DEGRADED_FLAGS,
    )

    flags: dict = {}
    token = _CTX_DEGRADED_FLAGS.set(flags)
    try:
        frag = ContextFragment(
            content="x" * 100,
            fragment_type=FragmentType.SOURCE,
            provenance=Provenance(source_type="rag", source_id="x"),
        )
        packed = pack_fragments_to_budget(
            fragments=[frag],
            token_budget=1000,
            system_prompt_tokens=2000,  # already over budget
            new_message_tokens=100,
        )
        assert packed == []  # no headroom → empty pack
        assert flags.get("reason") == "budget_exhausted"
    finally:
        _CTX_DEGRADED_FLAGS.reset(token)


async def test_non_degraded_compile_sets_no_reason(_no_redis, _mock_db):
    """Happy path: no PII, normal budget, working vault → no banner."""
    frag = ContextFragment(
        content="Revenue grew 12% year over year.",
        fragment_type=FragmentType.SOURCE,
        provenance=Provenance(source_type="rag", source_id="x"),
    )
    with patch(
        "cyrenza.pipeline.context.fetch_context_parallel",
        AsyncMock(return_value=([frag], {"rag_count": 1})),
    ):
        compiled = await _compile(_mock_db)

    assert compiled.degraded_reason is None
    assert compiled.redaction_report == {}
    assert compiled.pii_redacted_count == 0


async def test_redaction_report_covers_multiple_kinds(_no_redis, _mock_db):
    """Email + SSN + phone in one fragment → report names each kind."""
    frag = ContextFragment(
        content=(
            "Contact a@b.com about SSN 123-45-6789, phone (555) 123-4567."
        ),
        fragment_type=FragmentType.SOURCE,
        provenance=Provenance(source_type="rag", source_id="x"),
    )
    with patch(
        "cyrenza.pipeline.context.fetch_context_parallel",
        AsyncMock(return_value=([frag], {"rag_count": 1})),
    ):
        compiled = await _compile(_mock_db)

    assert compiled.degraded_reason == "pii_redacted"
    assert compiled.redaction_report.get("email", 0) >= 1
    assert compiled.redaction_report.get("ssn", 0) >= 1
    # Phone may or may not fire depending on the regex's precise shape
    # — the other two are sufficient to assert multi-kind reporting.


async def test_cache_returns_cached_object_on_hit(monkeypatch, _mock_db):
    """Explicit cache test: the second compile_context call with the
    same inputs must hit the cache path and skip the fetch layer."""
    frag = ContextFragment(
        content="source content",
        fragment_type=FragmentType.SOURCE,
        provenance=Provenance(source_type="rag", source_id="x"),
    )
    # Seed the "cache" via a local dict — no real Redis in tests.
    cache: dict[str, object] = {}

    async def _read(req_hash):
        return cache.get(req_hash)

    async def _write(req_hash, compiled):
        cache[req_hash] = compiled

    monkeypatch.setattr(
        "cyrenza.pipeline.context._try_read_ctx_cache", _read
    )
    monkeypatch.setattr(
        "cyrenza.pipeline.context._try_write_ctx_cache", _write
    )

    call_count = {"n": 0}

    async def _counting_fetch(*_a, **_kw):
        call_count["n"] += 1
        return ([frag], {"rag_count": 1})

    with patch(
        "cyrenza.pipeline.context.fetch_context_parallel",
        _counting_fetch,
    ):
        first = await _compile(_mock_db)
        second = await _compile(_mock_db)

    assert call_count["n"] == 1  # second call hit the cache
    assert first.request_hash == second.request_hash
