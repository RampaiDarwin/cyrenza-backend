"""Tests for vault_search v2 — hybrid filename + semantic (Tranche 6 Phase B)."""

from __future__ import annotations

import uuid

import pytest

from cyrenza.models import VaultFileRow, VaultFolderRow
from cyrenza.tools.vault.hybrid_search import (
    FILENAME_WEIGHT,
    SEMANTIC_WEIGHT,
)
from cyrenza.tools.vault.hybrid_search import (
    hybrid_search as _hybrid_search,
)

TENANT = "t-v2"
WORKSPACE = "ws-v2"


async def hybrid_search(**kwargs):
    from cyrenza.vault.acl import _AclCaller

    return await _hybrid_search(**kwargs, auth=_AclCaller(
        user_id="u1", tenant_id=kwargs["tenant_id"], workspace_id=kwargs["workspace_id"], role="user"))


async def _seed(db_session):
    from cyrenza.models import TenantRow, UserRow, WorkspaceRow

    db_session.add(TenantRow(id=TENANT, name="Search firm", slug=TENANT))
    await db_session.flush()
    db_session.add(UserRow(id="u1", tenant_id=TENANT, email="search@example.test", status="active"))
    await db_session.flush()
    db_session.add(WorkspaceRow(id=WORKSPACE, tenant_id=TENANT, name="Search", slug=WORKSPACE, owner_id="u1"))
    await db_session.flush()
    folder = VaultFolderRow(
        id=str(uuid.uuid4()), tenant_id=TENANT, workspace_id=WORKSPACE,
        parent_id=None, name="Reports", path="Reports", owner_id="u1",
    )
    sub = VaultFolderRow(
        id=str(uuid.uuid4()), tenant_id=TENANT, workspace_id=WORKSPACE,
        parent_id=folder.id, name="2025", path="Reports/2025", owner_id="u1",
    )
    db_session.add_all([folder, sub])

    files = [
        VaultFileRow(
            id="f-smith", tenant_id=TENANT, workspace_id=WORKSPACE,
            filename="Smith_Contract.pdf", document_type="pdf",
            size_bytes=1000, storage_path="s/f-smith.pdf", owner_id="u1",
            folder_id=folder.id, is_indexed=True,
        ),
        VaultFileRow(
            id="f-acme", tenant_id=TENANT, workspace_id=WORKSPACE,
            filename="Acme_NDA.pdf", document_type="pdf",
            size_bytes=800, storage_path="s/f-acme.pdf", owner_id="u1",
            folder_id=sub.id, is_indexed=False,
        ),
        VaultFileRow(
            id="f-seta", tenant_id=TENANT, workspace_id=WORKSPACE,
            filename="seta_monitoring_strategy.docx", document_type="docx",
            size_bytes=500, storage_path="s/f-seta.docx", owner_id="u1",
            folder_id=None, is_indexed=True,
        ),
    ]
    db_session.add_all(files)
    await db_session.flush()
    return {"folder": folder, "sub": sub}


class _FakeSemantic:
    """Replaces cyrenza.rag.query.semantic_search for deterministic tests."""
    def __init__(self, mapping: dict[str, float]):
        self.mapping = mapping  # file_id -> semantic score

    async def __call__(self, *, query, tenant_id, top_k, source_ids=None, min_score=0.0, **kw):
        results = []
        for fid, score in self.mapping.items():
            if source_ids and fid not in source_ids:
                continue
            if score < min_score:
                continue
            results.append({
                "source_id": fid, "source_name": "",
                "score": score,
                "content": f"content for {fid} about the query",
                "chunk_id": f"ck-{fid}", "chunk_type": "standard",
            })
        return sorted(results, key=lambda r: r["score"], reverse=True)[:top_k]


@pytest.mark.asyncio
async def test_filename_only_when_semantic_flag_off(db_session, monkeypatch):
    await _seed(db_session)
    monkeypatch.setattr(
        "cyrenza.rag.query.semantic_search",
        _FakeSemantic({"f-smith": 0.9}),
    )
    results = await hybrid_search(
        query="Smith", tenant_id=TENANT, workspace_id=WORKSPACE,
        db=db_session, semantic=False, limit=10,
    )
    names = {r["file_id"] for r in results}
    assert "f-smith" in names
    # Hybrid includes semantic too when the flag is off (default).
    # Filename score non-zero for the match.
    smith = next(r for r in results if r["file_id"] == "f-smith")
    assert smith["filename_score"] > 0


@pytest.mark.asyncio
async def test_semantic_only_mode(db_session, monkeypatch):
    await _seed(db_session)
    monkeypatch.setattr(
        "cyrenza.rag.query.semantic_search",
        _FakeSemantic({"f-seta": 0.87, "f-smith": 0.62}),
    )
    results = await hybrid_search(
        query="SETA compliance policy",
        tenant_id=TENANT, workspace_id=WORKSPACE,
        db=db_session, semantic=True, limit=10,
    )
    assert results
    # Semantic-only: filename_score should be zero on hits.
    for r in results:
        assert r["filename_score"] == 0.0
        assert r["match_type"] == "semantic"


@pytest.mark.asyncio
async def test_hybrid_merges_both_sources(db_session, monkeypatch):
    await _seed(db_session)
    monkeypatch.setattr(
        "cyrenza.rag.query.semantic_search",
        _FakeSemantic({"f-smith": 0.85}),
    )
    results = await hybrid_search(
        query="Smith",
        tenant_id=TENANT, workspace_id=WORKSPACE,
        db=db_session, limit=10,
    )
    smith = next(r for r in results if r["file_id"] == "f-smith")
    assert smith["match_type"] == "hybrid"
    assert smith["filename_score"] > 0
    assert smith["semantic_score"] > 0


@pytest.mark.asyncio
async def test_combined_score_is_weighted_sum(db_session, monkeypatch):
    await _seed(db_session)
    monkeypatch.setattr(
        "cyrenza.rag.query.semantic_search",
        _FakeSemantic({"f-smith": 0.80}),
    )
    results = await hybrid_search(
        query="Smith",
        tenant_id=TENANT, workspace_id=WORKSPACE,
        db=db_session, limit=10,
    )
    smith = next(r for r in results if r["file_id"] == "f-smith")
    expected = round(FILENAME_WEIGHT * smith["filename_score"]
                     + SEMANTIC_WEIGHT * smith["semantic_score"], 4)
    assert smith["combined_score"] == expected


@pytest.mark.asyncio
async def test_scope_folder_id_restricts(db_session, monkeypatch):
    seeded = await _seed(db_session)
    monkeypatch.setattr(
        "cyrenza.rag.query.semantic_search",
        _FakeSemantic({}),
    )
    # Reports/2025 subfolder → only f-acme
    results = await hybrid_search(
        query="NDA",
        tenant_id=TENANT, workspace_id=WORKSPACE,
        db=db_session, scope_folder_id=seeded["sub"].id, limit=10,
    )
    fids = {r["file_id"] for r in results}
    assert "f-acme" in fids
    assert "f-seta" not in fids
    assert "f-smith" not in fids


@pytest.mark.asyncio
async def test_cross_tenant_isolation(db_session, monkeypatch):
    await _seed(db_session)
    monkeypatch.setattr(
        "cyrenza.rag.query.semantic_search",
        _FakeSemantic({}),
    )
    results = await hybrid_search(
        query="Smith",
        tenant_id="some-other-tenant", workspace_id=WORKSPACE,
        db=db_session, limit=10,
    )
    assert results == []


@pytest.mark.asyncio
async def test_document_type_filter(db_session, monkeypatch):
    await _seed(db_session)
    monkeypatch.setattr(
        "cyrenza.rag.query.semantic_search",
        _FakeSemantic({}),
    )
    results = await hybrid_search(
        query="Acme",
        tenant_id=TENANT, workspace_id=WORKSPACE,
        db=db_session, document_type="pdf", limit=10,
    )
    # Only PDFs.
    for r in results:
        assert r["document_type"] == "pdf"


@pytest.mark.asyncio
async def test_snippet_populated_from_semantic_hit(db_session, monkeypatch):
    await _seed(db_session)
    monkeypatch.setattr(
        "cyrenza.rag.query.semantic_search",
        _FakeSemantic({"f-seta": 0.91}),
    )
    results = await hybrid_search(
        query="SETA",
        tenant_id=TENANT, workspace_id=WORKSPACE,
        db=db_session, semantic=True, limit=10,
    )
    seta = next(r for r in results if r["file_id"] == "f-seta")
    assert seta["snippet"] is not None
    assert len(seta["snippet"]) <= 300


@pytest.mark.asyncio
async def test_empty_query_produces_no_semantic_side_effect(db_session):
    # hybrid_search signature requires query; caller validates length
    # upstream. Just confirm empty filename query returns empty.
    results = await hybrid_search(
        query="zzznomatchzzz",
        tenant_id=TENANT, workspace_id=WORKSPACE,
        db=db_session, filename_only=True, limit=10,
    )
    assert results == []


@pytest.mark.asyncio
async def test_filename_only_path_when_breaker_open(db_session, monkeypatch):
    """When ``filename_only=True``, the semantic path is skipped —
    simulating the breaker-open behaviour without relying on latency
    history."""
    await _seed(db_session)

    # Fail-hard sentinel — if semantic_search is called, the test fails.
    async def _must_not_be_called(*a, **kw):
        raise AssertionError("semantic path should be skipped")
    monkeypatch.setattr(
        "cyrenza.rag.query.semantic_search", _must_not_be_called,
    )

    results = await hybrid_search(
        query="Smith",
        tenant_id=TENANT, workspace_id=WORKSPACE,
        db=db_session, filename_only=True, limit=10,
    )
    smith = next(r for r in results if r["file_id"] == "f-smith")
    assert smith["match_type"] == "filename"


@pytest.mark.asyncio
async def test_semantic_outage_keeps_authorized_filename_results_but_is_explicit(db_session,monkeypatch):
    from unittest.mock import AsyncMock

    from cyrenza.rag.vector_store import VectorStoreUnavailable
    await _seed(db_session)
    monkeypatch.setattr("cyrenza.tools.vault.hybrid_search._semantic_should_skip",lambda:False)
    monkeypatch.setattr("cyrenza.rag.query.semantic_search",AsyncMock(side_effect=VectorStoreUnavailable("controlled outage")))
    result=await hybrid_search(query="Smith",tenant_id=TENANT,workspace_id=WORKSPACE,db=db_session)
    assert result.retrieval_state=="degraded"
    assert {row["file_id"] for row in result}=={"f-smith"}
    missing=await hybrid_search(query="absent",tenant_id=TENANT,workspace_id=WORKSPACE,db=db_session)
    assert not missing and missing.retrieval_state=="degraded"


@pytest.mark.asyncio
async def test_results_sorted_by_combined_score(db_session, monkeypatch):
    await _seed(db_session)
    monkeypatch.setattr(
        "cyrenza.rag.query.semantic_search",
        _FakeSemantic({"f-acme": 0.95, "f-smith": 0.40, "f-seta": 0.30}),
    )
    results = await hybrid_search(
        query="NDA", tenant_id=TENANT, workspace_id=WORKSPACE,
        db=db_session, limit=10,
    )
    scores = [r["combined_score"] for r in results]
    assert scores == sorted(scores, reverse=True)


@pytest.mark.asyncio
async def test_match_type_labelling():
    """match_type values are stable enum: filename | semantic | hybrid."""
    # The module must name the three match types explicitly for the
    # FE codegen. Grep-level check.
    from pathlib import Path

    src = Path("cyrenza/tools/vault/hybrid_search.py").read_text()
    assert '"filename"' in src
    assert '"semantic"' in src
    assert '"hybrid"' in src
