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
        return_none: bool = False,
    ):
        self._chunks = chunks or {}
        self._raise = raise_on_lookup
        self._return_none = return_none
        self.calls: list[tuple[list[str], str]] = []

    async def get_chunks_by_ids(
        self, *, chunk_ids: list[str], tenant_id: str,
    ) -> dict[str, dict] | None:
        self.calls.append((list(chunk_ids), tenant_id))
        if self._raise:
            raise RuntimeError("fake weaviate outage")
        if self._return_none:
            # Tri-state contract: None = store unavailable.
            return None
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
async def test_empty_response_means_fabricated_none_means_skip():
    """Tri-state contract (2026-06-11): ``{}`` from the store means it
    ANSWERED and none of the ids exist — every queried marker is
    fabricated. ``None`` means the store was unavailable — skip. The
    pre-fix heuristic treated ``{}`` as unavailable, so fully
    fabricated citation sets sailed through unvalidated (live-caught:
    a model invented ``[PROV:borrower-stated:...]``)."""
    pmap = parse_provenance("Claim [PROV:chunk-a:file-x:1].")

    # Store answers with {} → fabricated, not skipped.
    vs = FakeVectorStore(chunks={})
    report = await validate_prov_markers(
        pmap, tenant_id="t1", vector_store=vs,
    )
    assert report.skipped is False
    assert len(report.failures) == 1
    assert report.failures[0].reason == PROV_REASON_CHUNK_NOT_FOUND

    # Store unavailable (None) → skip, no fabrication asserted.
    vs_down = FakeVectorStore(chunks={}, return_none=True)
    report = await validate_prov_markers(
        pmap, tenant_id="t1", vector_store=vs_down,
    )
    assert report.skipped is True
    assert report.skip_reason == PROV_REASON_WEAVIATE_UNAVAILABLE
    assert report.failures == []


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
    # Call with tenant_id="t1" — the fake filters out chunk-a (other
    # tenant), so the store ANSWERS with {}. Under the tri-state
    # contract that marks the citation chunk_not_found: a chunk the
    # tenant cannot see is a citation the tenant cannot make.
    report = await validate_prov_markers(
        pmap, tenant_id="t1", vector_store=vs,
    )
    # The call went out with the right tenant_id.
    assert vs.calls == [(["chunk-a"], "t1")]
    assert report.skipped is False
    assert len(report.failures) == 1
    assert report.failures[0].reason == PROV_REASON_CHUNK_NOT_FOUND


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


# ---------------------------------------------------------------------------
# FIRM marker resolution (2026-06-12) — the FIRM counterpart of the gates
# above. Live-caught gap: a credit-memo bake on a zero-artifact tenant
# rendered "Firm prior work: artifact art-nedbank-history" as a confident
# footnote because no resolution gate covered [FIRM:...] markers.
# ---------------------------------------------------------------------------

from cyrenza.tools.artifact_synthesis.provenance import (  # noqa: E402
    PROV_REASON_DB_UNAVAILABLE,
    PROV_REASON_FIRM_ARTIFACT_NOT_FOUND,
    validate_firm_markers,
)


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows


class FakeDb:
    """Implements the subset of AsyncSession that validate_firm_markers
    depends on. ``existing_ids`` is the set of artifact ids the fake
    pretends exist for the tenant."""

    def __init__(self, *, existing_ids=None, raise_on_execute=False):
        self._existing = set(existing_ids or [])
        self._raise = raise_on_execute
        self.calls = 0

    async def execute(self, stmt):
        self.calls += 1
        if self._raise:
            raise RuntimeError("fake db outage")
        # The real query filters server-side; the fake returns every
        # fixture id (the validator only checks membership).
        return _FakeResult([(i,) for i in sorted(self._existing)])


@pytest.mark.asyncio
async def test_firm_marker_with_real_artifact_resolves():
    pmap = parse_provenance(
        "We previously advised on this asset "
        "[FIRM:11111111-2222-3333-4444-555555555555:atlantic-quarter]."
    )
    assert len(pmap.firm_records) == 1
    db = FakeDb(existing_ids={"11111111-2222-3333-4444-555555555555"})
    report = await validate_firm_markers(pmap, tenant_id="t1", db=db)
    assert report.skipped is False
    assert report.resolved_count == 1
    assert report.failures == []


@pytest.mark.asyncio
async def test_fabricated_firm_marker_fails_resolution():
    """A model-invented artifact id must surface as a resolution failure
    — this is the exact live-caught fabrication shape."""
    pmap = parse_provenance(
        "Three prior facilities, all performing within covenant "
        "[FIRM:art-nedbank-history:atlantic-quarter]."
    )
    assert len(pmap.firm_records) == 1
    db = FakeDb(existing_ids=set())
    report = await validate_firm_markers(pmap, tenant_id="t1", db=db)
    assert report.skipped is False
    assert report.resolved_count == 0
    assert len(report.failures) == 1
    f = report.failures[0]
    assert f.reason == PROV_REASON_FIRM_ARTIFACT_NOT_FOUND
    assert "art-nedbank-history" in f.detail


@pytest.mark.asyncio
async def test_firm_validation_fails_open_on_db_error():
    pmap = parse_provenance("[FIRM:art-x:topic-y] cited.")
    report = await validate_firm_markers(
        pmap, tenant_id="t1", db=FakeDb(raise_on_execute=True),
    )
    assert report.skipped is True
    assert report.skip_reason.startswith("db_error:")
    assert report.failures == []


@pytest.mark.asyncio
async def test_firm_validation_fails_open_without_session():
    pmap = parse_provenance("[FIRM:art-x:topic-y] cited.")
    report = await validate_firm_markers(pmap, tenant_id="t1", db=None)
    assert report.skipped is True
    assert report.skip_reason == PROV_REASON_DB_UNAVAILABLE


@pytest.mark.asyncio
async def test_no_firm_markers_short_circuits():
    pmap = parse_provenance("No firm citations here [PROV:c1:f1:2].")
    db = FakeDb()
    report = await validate_firm_markers(pmap, tenant_id="t1", db=db)
    assert report.resolved_count == 0
    assert report.failures == []
    assert db.calls == 0
