"""PROV resolution validation — Phase A4.

Covers :func:`cyrenza.tools.artifact_synthesis.provenance.validate_prov_markers`.
The function is the fabricated-citation defence: every inline
``[PROV:chunk_id:source_file_id:page]`` marker must resolve to a real
chunk in Weaviate whose recorded ``source_id`` matches the marker.

Tests use a ``FakeVectorStore`` double that implements the same
``get_chunks_by_ids`` contract as the production ``VectorStore``.
No real Weaviate instance required — the validation logic is the
system under test, not the vector-store plumbing.
"""
from __future__ import annotations

import pytest

from cyrenza.tools.artifact_synthesis.provenance import (
    PROV_REASON_CHUNK_NOT_FOUND,
    PROV_REASON_SOURCE_MISMATCH,
    PROV_REASON_WEAVIATE_UNAVAILABLE,
    parse_provenance,
    validate_prov_markers,
)


class FakeVectorStore:
    """Implements the subset of the VectorStore contract that
    validate_prov_markers depends on. ``chunks`` is a dict
    ``{chunk_id: {source_id: ..., tenant_id: ...}}`` — the test sets
    up the fixture and the validator reads it."""

    def __init__(
        self,
        *,
        chunks: dict[str, dict] | None = None,
        raise_on_lookup: bool = False,
    ):
        self._chunks = chunks or {}
        self._raise = raise_on_lookup
        self.calls: list[tuple[list[str], str]] = []

    async def get_chunks_by_ids(
        self, *, chunk_ids: list[str], tenant_id: str,
    ) -> dict[str, dict]:
        self.calls.append((list(chunk_ids), tenant_id))
        if self._raise:
            raise RuntimeError("fake weaviate outage")
        # Real store returns a dict keyed on the incoming chunk_id. Only
        # include chunks that exist in the fixture AND whose tenant_id
        # matches (defensive — real store filters by tenant server-side).
        return {
            cid: dict(hit)
            for cid, hit in self._chunks.items()
            if cid in chunk_ids and hit.get("tenant_id", tenant_id) == tenant_id
        }


@pytest.fixture
def text_with_markers():
    # Three distinct markers, two pointing at same source file.
    return (
        "Revenue grew 22% YoY [PROV:chunk-a:file-x:3]. "
        "Gross margin expanded 350 bps [PROV:chunk-b:file-x:7]. "
        "Customer concentration is 40% top-10 [PROV:chunk-c:file-y:1]."
    )


@pytest.mark.asyncio
async def test_all_markers_resolve_clean(text_with_markers):
    """Every chunk exists and source_id matches → zero failures, zero skips."""
    pmap = parse_provenance(text_with_markers)
    assert len(pmap.records) == 3
    vs = FakeVectorStore(chunks={
        "chunk-a": {"source_id": "file-x", "tenant_id": "t1"},
        "chunk-b": {"source_id": "file-x", "tenant_id": "t1"},
        "chunk-c": {"source_id": "file-y", "tenant_id": "t1"},
    })
    report = await validate_prov_markers(
        pmap, tenant_id="t1", vector_store=vs,
    )
    assert report.skipped is False
    assert report.resolved_count == 3
    assert report.failures == []
    assert report.total_markers == 3


@pytest.mark.asyncio
async def test_missing_chunk_flagged_as_chunk_not_found(text_with_markers):
    """A marker whose chunk isn't in Weaviate is a fabrication."""
    pmap = parse_provenance(text_with_markers)
    vs = FakeVectorStore(chunks={
        "chunk-a": {"source_id": "file-x", "tenant_id": "t1"},
        # chunk-b intentionally absent — fabricated
        "chunk-c": {"source_id": "file-y", "tenant_id": "t1"},
    })
    report = await validate_prov_markers(
        pmap, tenant_id="t1", vector_store=vs,
    )
    assert report.skipped is False
    assert report.resolved_count == 2
    assert len(report.failures) == 1
    f = report.failures[0]
    assert f.chunk_id == "chunk-b"
    assert f.reason == PROV_REASON_CHUNK_NOT_FOUND
    assert "chunk-b" in f.detail


@pytest.mark.asyncio
async def test_mismatched_source_flagged_as_source_mismatch(text_with_markers):
    """Chunk exists but its source_id differs from the marker's claim."""
    pmap = parse_provenance(text_with_markers)
    vs = FakeVectorStore(chunks={
        "chunk-a": {"source_id": "file-x", "tenant_id": "t1"},
        # chunk-b exists but its real source is file-z, not file-x
        "chunk-b": {"source_id": "file-z", "tenant_id": "t1"},
        "chunk-c": {"source_id": "file-y", "tenant_id": "t1"},
    })
    report = await validate_prov_markers(
        pmap, tenant_id="t1", vector_store=vs,
    )
    assert report.resolved_count == 2
    assert len(report.failures) == 1
    f = report.failures[0]
    assert f.reason == PROV_REASON_SOURCE_MISMATCH
    assert "file-x" in f.detail and "file-z" in f.detail


@pytest.mark.asyncio
async def test_weaviate_exception_fails_open_with_skip():
    """If the vector store throws, report.skipped=True (fail-open)."""
    pmap = parse_provenance(
        "A claim [PROV:chunk-a:file-x:1] and another "
        "[PROV:chunk-b:file-y:2]."
    )
    vs = FakeVectorStore(raise_on_lookup=True)
    report = await validate_prov_markers(
        pmap, tenant_id="t1", vector_store=vs,
    )
    assert report.skipped is True
    assert report.resolved_count == 0
    assert report.failures == []
    assert "weaviate_error" in report.skip_reason


@pytest.mark.asyncio
async def test_empty_response_treated_as_skip_not_fabrication():
    """The store returning {} for non-empty ids means the client is
    disabled / offline, not that every marker is fabricated. Err on
    skip to avoid flagging real production artifacts."""
    pmap = parse_provenance("Claim [PROV:chunk-a:file-x:1].")
    vs = FakeVectorStore(chunks={})
    report = await validate_prov_markers(
        pmap, tenant_id="t1", vector_store=vs,
    )
    assert report.skipped is True
    assert report.skip_reason == PROV_REASON_WEAVIATE_UNAVAILABLE


@pytest.mark.asyncio
async def test_no_markers_returns_empty_report():
    """Text with zero markers → zero failures, not-skipped, zero resolved."""
    pmap = parse_provenance("Plain prose with no citations whatsoever.")
    assert pmap.records == []
    vs = FakeVectorStore(chunks={})
    report = await validate_prov_markers(
        pmap, tenant_id="t1", vector_store=vs,
    )
    assert report.skipped is False
    assert report.total_markers == 0
    assert report.failures == []


@pytest.mark.asyncio
async def test_no_vector_store_skips_cleanly():
    """Passing vector_store=None is valid — validation skips."""
    pmap = parse_provenance("Claim [PROV:chunk-a:file-x:1].")
    report = await validate_prov_markers(
        pmap, tenant_id="t1", vector_store=None,
    )
    assert report.skipped is True
    assert report.skip_reason == "no_vector_store"


@pytest.mark.asyncio
async def test_resolution_is_tenant_scoped():
    """A chunk belonging to a different tenant must NOT satisfy the
    lookup — the contract of ``get_chunks_by_ids`` is that the fake
    store returns only tenant-matching chunks. Verifies the validator
    calls the store with the right tenant_id."""
    pmap = parse_provenance("Claim [PROV:chunk-a:file-x:1].")
    vs = FakeVectorStore(chunks={
        # chunk-a belongs to tenant-other, not t1
        "chunk-a": {"source_id": "file-x", "tenant_id": "tenant-other"},
    })
    # Call with tenant_id="t1" — fake filters out chunk-a, validator
    # should flag it as chunk_not_found (since it's not visible to t1).
    # The fake returns {} in that case, which trips the skip branch —
    # that's the right behaviour (can't distinguish tenant-isolation
    # miss from global miss from here).
    report = await validate_prov_markers(
        pmap, tenant_id="t1", vector_store=vs,
    )
    # The call went out with the right tenant_id.
    assert vs.calls == [(["chunk-a"], "t1")]
    # And either way no fabrication is falsely asserted.
    assert report.failures == []


@pytest.mark.asyncio
async def test_multiple_failure_kinds_coexist():
    """A mixed report — one missing, one mismatched, one clean."""
    text = (
        "Value [PROV:good:src-1:1] "
        "Value [PROV:missing:src-2:1] "
        "Value [PROV:mismatch:src-3:1]"
    )
    pmap = parse_provenance(text)
    vs = FakeVectorStore(chunks={
        "good": {"source_id": "src-1", "tenant_id": "t1"},
        # "missing" absent
        "mismatch": {"source_id": "src-other", "tenant_id": "t1"},
    })
    report = await validate_prov_markers(
        pmap, tenant_id="t1", vector_store=vs,
    )
    assert report.skipped is False
    assert report.resolved_count == 1
    reasons = sorted(f.reason for f in report.failures)
    assert reasons == [PROV_REASON_CHUNK_NOT_FOUND, PROV_REASON_SOURCE_MISMATCH]


@pytest.mark.asyncio
async def test_record_artifact_prov_resolution_failure_metric():
    """The metric recorder bumps labels cleanly (smoke test — asserts
    it's callable and doesn't explode on repeat calls)."""
    from cyrenza.observability.metrics import (
        record_artifact_prov_resolution_failure,
    )
    # Must not raise; metric system is a no-op when prometheus_client
    # isn't loaded.
    record_artifact_prov_resolution_failure(
        tenant_id="t1", reason=PROV_REASON_CHUNK_NOT_FOUND,
    )
    record_artifact_prov_resolution_failure(
        tenant_id="t1", reason=PROV_REASON_SOURCE_MISMATCH,
    )
    record_artifact_prov_resolution_failure(
        tenant_id="t1", reason=PROV_REASON_CHUNK_NOT_FOUND,
    )
