"""M4 Phase 1 — firm-knowledge corpus transparency endpoint.

Covers GET /v1/admin/firm-knowledge/corpus:
  * returns the aggregate audit payload (counts by class + provenance,
    document-level items) and threads filters through to the store.
  * admin/owner gated.
  * unknown filter values are rejected with 400 (not a silent empty).
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from cyrenza.routers.firm_knowledge import (
    FirmKnowledgeCorpusResponse,
    get_firm_knowledge_corpus,
)

pytestmark = pytest.mark.asyncio


class _Auth:
    def __init__(self, tenant_id="t-m4", user_id="u-m4", role="admin"):
        self.tenant_id = tenant_id
        self.user_id = user_id
        self.role = role


_AUDIT_PAYLOAD = {
    "counts_by_class": {
        "firm_generated": 12, "firm_authored_legacy": 5,
        "firm_received": 3, "unclassified": 2,
    },
    "counts_by_provenance": {
        "cyrenza_artifact": 12, "user_upload": 5, "connector_sync": 5,
    },
    "total": 22,
    "items": [
        {
            "source_id": "art-1", "source_name": "Q3 Credit Memo",
            "firm_knowledge_class": "firm_generated",
            "provenance_source": "cyrenza_artifact", "domain": "finance",
            "artifact_id": "art-1", "preview": "Recommend APPROVE…",
            "chunk_count": 8,
        },
    ],
    "truncated": False,
}


def _patched_store():
    store = MagicMock()
    store.firm_knowledge_corpus_audit = AsyncMock(return_value=dict(_AUDIT_PAYLOAD))
    return patch(
        "cyrenza.rag.vector_store.get_vector_store",
        new=AsyncMock(return_value=store),
    ), store


class TestCorpusEndpoint:
    async def test_returns_audit_payload(self, db_session):
        ctx, store = _patched_store()
        with ctx:
            res = await get_firm_knowledge_corpus(
                firm_knowledge_class=None, provenance_source=None,
                limit=50, auth=_Auth(), session=db_session,
            )
        assert isinstance(res, FirmKnowledgeCorpusResponse)
        assert res.tenant_id == "t-m4"
        assert res.total == 22
        assert res.counts_by_class["firm_generated"] == 12
        assert res.counts_by_provenance["connector_sync"] == 5
        assert len(res.items) == 1
        assert res.items[0].source_name == "Q3 Credit Memo"
        assert res.items[0].chunk_count == 8

    async def test_threads_filters_to_store(self, db_session):
        ctx, store = _patched_store()
        with ctx:
            await get_firm_knowledge_corpus(
                firm_knowledge_class="firm_generated",
                provenance_source="cyrenza_artifact",
                limit=25, auth=_Auth(), session=db_session,
            )
        store.firm_knowledge_corpus_audit.assert_awaited_once()
        kwargs = store.firm_knowledge_corpus_audit.await_args.kwargs
        assert kwargs["tenant_id"] == "t-m4"
        assert kwargs["firm_knowledge_class"] == "firm_generated"
        assert kwargs["provenance_source"] == "cyrenza_artifact"
        assert kwargs["limit"] == 25

    async def test_rejects_unknown_class(self, db_session):
        ctx, _ = _patched_store()
        with ctx, pytest.raises(HTTPException) as ei:
            await get_firm_knowledge_corpus(
                firm_knowledge_class="bogus", provenance_source=None,
                limit=50, auth=_Auth(), session=db_session,
            )
        assert ei.value.status_code == 400

    async def test_rejects_unknown_provenance(self, db_session):
        ctx, _ = _patched_store()
        with ctx, pytest.raises(HTTPException) as ei:
            await get_firm_knowledge_corpus(
                firm_knowledge_class=None, provenance_source="nope",
                limit=50, auth=_Auth(), session=db_session,
            )
        assert ei.value.status_code == 400

    async def test_requires_admin(self, db_session):
        ctx, _ = _patched_store()
        with ctx, pytest.raises(HTTPException) as ei:
            await get_firm_knowledge_corpus(
                firm_knowledge_class=None, provenance_source=None,
                limit=50, auth=_Auth(role="member"), session=db_session,
            )
        assert ei.value.status_code in (401, 403)

    async def test_valid_class_filter_passes_validation(self, db_session):
        # Every canonical class value must pass the validator.
        from cyrenza.knowledge.policies import FirmKnowledgeClass
        for cls in (e.value for e in FirmKnowledgeClass):
            ctx, _ = _patched_store()
            with ctx:
                res = await get_firm_knowledge_corpus(
                    firm_knowledge_class=cls, provenance_source=None,
                    limit=10, auth=_Auth(), session=db_session,
                )
            assert res.tenant_id == "t-m4"
