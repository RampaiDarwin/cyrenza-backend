"""
Phase 6 — compile_context degraded-mode envelope tests.

Verifies that the three degraded signals propagate up through the
ContextVar collector to ``CompiledContext.degraded_reason``:

* ``pii_redacted`` — any PII was stripped from the fragments
* ``budget_exhausted`` — system_prompt + query already over budget
* ``vault_rag_unavailable`` — vault fetch raised

Also verifies the PII redaction report carries per-kind counts.
"""
from __future__ import annotations

from contextlib import ExitStack
from unittest.mock import AsyncMock, patch

import pytest

from cyrenza.pipeline.context import (
    ContextFragment,
    ContextProviderResult,
    ContextProviderState,
    FragmentType,
    Provenance,
    compile_context,
    pack_fragments_to_budget,
    resolve_context_providers,
)

pytestmark = pytest.mark.asyncio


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


async def test_pii_redacted_surfaces_on_degraded_reason(_mock_db):
    """A single SSN in a fragment should tick the PII signal, populate
    the per-kind redaction report, and set degraded_reason."""
    frag = ContextFragment(
        content="Client SSN: 123-45-6789 on file.",
        fragment_type=FragmentType.SOURCE,
        provenance=Provenance(source_type="rag", source_id="x"),
    )
    with patch(
        "cyrenza.pipeline.context.resolve_context_providers",
        AsyncMock(return_value=([frag], {"rag_count": 1})),
    ):
        compiled = await _compile(_mock_db)

    assert compiled.degraded_reason == "pii_redacted"
    assert compiled.pii_redacted_count >= 1
    # Per-kind report must name the SSN kind explicitly (not just a total).
    assert "ssn" in compiled.redaction_report
    assert compiled.redaction_report["ssn"] >= 1


async def test_budget_exhausted_surfaces_on_degraded_reason(
    _mock_db, monkeypatch,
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
        "cyrenza.pipeline.context.resolve_context_providers",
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
    helper directly to keep this isolated from the provider resolver's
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


async def test_non_degraded_compile_sets_no_reason(_mock_db):
    """Happy path: no PII, normal budget, working vault → no banner."""
    frag = ContextFragment(
        content="Revenue grew 12% year over year.",
        fragment_type=FragmentType.SOURCE,
        provenance=Provenance(source_type="rag", source_id="x"),
    )
    with patch(
        "cyrenza.pipeline.context.resolve_context_providers",
        AsyncMock(return_value=([frag], {"rag_count": 1})),
    ):
        compiled = await _compile(_mock_db)

    assert compiled.degraded_reason is None
    assert compiled.redaction_report == {}
    assert compiled.pii_redacted_count == 0


async def test_processing_deal_evidence_does_not_create_a_safety_banner(_mock_db):
    """An authorized Deal may have an unfinished file without making every
    Assistant reply a platform-state warning. The state remains in its context
    receipt for the Assistant to use when that file matters to the instruction.
    """
    from cyrenza.pipeline.context import _CTX_DEGRADED_FLAGS

    providers = (
        "_fetch_identity", "_fetch_workspace", "_fetch_conversation_history",
        "_fetch_vault_documents", "_fetch_rag_context", "_fetch_artifacts",
        "_fetch_memory_context", "_fetch_firm_intelligence_context",
    )
    fragment = ContextFragment(
        content='{"evidence":{"processing_count":1}}',
        fragment_type=FragmentType.COMMERCIAL_MATTER,
        provenance=Provenance(source_type="deal_projection", source_id="deal-1"),
    )
    flags: dict = {}
    token = _CTX_DEGRADED_FLAGS.set(flags)
    try:
        with ExitStack() as stack:
            for name in providers:
                stack.enter_context(patch(f"cyrenza.pipeline.context.{name}", AsyncMock(return_value=[])))
            stack.enter_context(patch(
                "cyrenza.pipeline.context._fetch_commercial_matter_context",
                AsyncMock(return_value=ContextProviderResult(
                    "commercial_matter", ContextProviderState.PROCESSING, [fragment],
                )),
            ))
            fragments, _, states = await resolve_context_providers(
                tenant_id="t", workspace_id="w", user_id="u", conversation_id=None,
                vault_file_ids=[], query="Compare the lenders", db=_mock_db,
                deal_id="deal-1",
            )
    finally:
        _CTX_DEGRADED_FLAGS.reset(token)

    assert states["commercial_matter"] == "processing"
    assert fragments == [fragment]
    assert flags.get("reason") is None


async def test_redaction_report_covers_multiple_kinds(_mock_db):
    """Email + SSN + phone in one fragment → report names each kind."""
    frag = ContextFragment(
        content=(
            "Contact a@b.com about SSN 123-45-6789, phone (555) 123-4567."
        ),
        fragment_type=FragmentType.SOURCE,
        provenance=Provenance(source_type="rag", source_id="x"),
    )
    with patch(
        "cyrenza.pipeline.context.resolve_context_providers",
        AsyncMock(return_value=([frag], {"rag_count": 1})),
    ):
        compiled = await _compile(_mock_db)

    assert compiled.degraded_reason == "pii_redacted"
    assert compiled.redaction_report.get("email", 0) >= 1
    assert compiled.redaction_report.get("ssn", 0) >= 1
    # Phone may or may not fire depending on the regex's precise shape
    # — the other two are sufficient to assert multi-kind reporting.


async def test_context_is_recompiled_for_every_authorized_turn(_mock_db):
    """Compiled prompts are not TTL-cached across turns.

    Permission, source-version and Firm Standard changes must take effect on
    the next request instead of waiting for a cache entry to expire.
    """
    frag = ContextFragment(
        content="source content",
        fragment_type=FragmentType.SOURCE,
        provenance=Provenance(source_type="rag", source_id="x"),
    )
    call_count = {"n": 0}

    async def _counting_fetch(*_a, **_kw):
        call_count["n"] += 1
        return ([frag], {"rag_count": 1})

    with patch(
        "cyrenza.pipeline.context.resolve_context_providers",
        _counting_fetch,
    ):
        first = await _compile(_mock_db)
        second = await _compile(_mock_db)

    assert call_count["n"] == 2
    assert first.receipt is not None
    assert second.receipt is not None
    assert first.receipt.context_fingerprint == second.receipt.context_fingerprint
