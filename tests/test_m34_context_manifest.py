"""M3.4 — memory-spine transparency manifest (backend).

Two surfaces under test:

  * :func:`cyrenza.pipeline.context.build_context_manifest` — derives a
    compact, persistable record of what each memory layer (firm /
    individual / agent-learned / conversation) recalled for a turn,
    grouped by layer, carrying NO file_ids.
  * ``GET /v1/conversations/{id}`` — surfaces the persisted manifest on
    each :class:`MessageOut` as a typed ``context_manifest`` field.
"""

from __future__ import annotations

import pytest

from cyrenza.pipeline.context import (
    MEMORY_LAYER_AGENT_LEARNED,
    MEMORY_LAYER_CONVERSATION,
    MEMORY_LAYER_FIRM,
    MEMORY_LAYER_INDIVIDUAL,
    MEMORY_LAYER_ORDER,
    CompiledContext,
    ContextFragment,
    FragmentType,
    Provenance,
    build_context_manifest,
)
from tests.conftest import auth_headers


def _frag(ftype: FragmentType, name: str, *, rel=0.8, imp=0.6, rec=0.5) -> ContextFragment:
    return ContextFragment(
        content=f"content for {name}",
        fragment_type=ftype,
        provenance=Provenance(
            source_type=ftype.value, source_id=f"id-{name}",
            source_name=name, document_id=f"doc-{name}",
        ),
        relevance_score=rel, importance_score=imp, recency_score=rec,
    )


def _compiled(frags: list[ContextFragment], *, total=100, budget=8000, degraded=None) -> CompiledContext:
    return CompiledContext(
        fragments=frags, system_context="", total_tokens=total,
        token_budget=budget, degraded_reason=degraded,
    )


# ---------------------------------------------------------------------------
# build_context_manifest
# ---------------------------------------------------------------------------

class TestBuildContextManifest:
    def test_groups_fragments_by_layer(self):
        frags = [
            _frag(FragmentType.SOURCE, "Q3.pdf"),        # firm
            _frag(FragmentType.VAULT, "deck.pptx"),      # firm
            _frag(FragmentType.USER_PROFILE, "profile"),  # individual
            _frag(FragmentType.MEMORY, "a memory"),      # individual
            _frag(FragmentType.LESSON, "firm lesson"),   # agent_learned
            _frag(FragmentType.CONVERSATION, "history"),  # conversation
        ]
        m = build_context_manifest(_compiled(frags))

        assert m["by_layer"][MEMORY_LAYER_FIRM] == 2
        assert m["by_layer"][MEMORY_LAYER_INDIVIDUAL] == 2
        assert m["by_layer"][MEMORY_LAYER_AGENT_LEARNED] == 1
        assert m["by_layer"][MEMORY_LAYER_CONVERSATION] == 1
        assert len(m["items"]) == 6
        # The lesson fragment is tagged agent_learned.
        lesson = next(i for i in m["items"] if i["fragment_type"] == "lesson")
        assert lesson["layer"] == MEMORY_LAYER_AGENT_LEARNED
        assert lesson["source_name"] == "firm lesson"

    def test_by_layer_always_has_all_four_keys(self):
        # Even when only one layer is present, all four keys exist (0-filled)
        # so the FE can render every layer heading deterministically.
        m = build_context_manifest(_compiled([_frag(FragmentType.SOURCE, "only.pdf")]))
        assert set(m["by_layer"].keys()) == set(MEMORY_LAYER_ORDER)
        assert m["by_layer"][MEMORY_LAYER_INDIVIDUAL] == 0
        assert m["by_layer"][MEMORY_LAYER_AGENT_LEARNED] == 0
        assert m["by_layer"][MEMORY_LAYER_CONVERSATION] == 0

    def test_carries_no_file_ids(self):
        # The manifest rides MessageRow.metadata to the client; it must not
        # carry raw file/chunk ids (source_id / document_id).
        m = build_context_manifest(_compiled([_frag(FragmentType.SOURCE, "secret.pdf")]))
        for item in m["items"]:
            assert "source_id" not in item
            assert "document_id" not in item
            assert set(item.keys()) == {
                "layer", "fragment_type", "source_type", "source_name",
                "score", "tokens",
            }

    def test_empty_fragments_yields_empty_manifest(self):
        m = build_context_manifest(_compiled([]))
        assert m["items"] == []
        assert all(m["by_layer"][layer] == 0 for layer in MEMORY_LAYER_ORDER)

    def test_surfaces_totals_and_degraded_reason(self):
        m = build_context_manifest(
            _compiled([_frag(FragmentType.SOURCE, "x.pdf")],
                      total=4321, budget=16000, degraded="pii_redacted"),
        )
        assert m["total_tokens"] == 4321
        assert m["token_budget"] == 16000
        assert m["degraded_reason"] == "pii_redacted"

    def test_score_reflects_layer_weight(self):
        # composite_score scales the base by the layer weight (M3.1). A
        # max-score agent_learned fragment (weight 1.15) should read ~1.15.
        frag = _frag(FragmentType.LESSON, "lesson", rel=1.0, imp=1.0, rec=1.0)
        m = build_context_manifest(_compiled([frag]))
        assert m["items"][0]["score"] == pytest.approx(1.15)


# ---------------------------------------------------------------------------
# GET /v1/conversations/{id} surfaces the manifest
# ---------------------------------------------------------------------------

class TestConversationDetailSurfacesManifest:
    @pytest.mark.asyncio
    async def test_assistant_message_surfaces_context_manifest(self, test_client):
        from cyrenza.models import ConversationRow, MessageRow

        manifest = {
            "items": [
                {"layer": "firm", "fragment_type": "source",
                 "source_type": "rag", "source_name": "Q3.pdf",
                 "score": 0.82, "tokens": 120},
                {"layer": "agent_learned", "fragment_type": "lesson",
                 "source_type": "lesson", "source_name": "firm lesson",
                 "score": 0.9, "tokens": 30},
            ],
            "by_layer": {"firm": 1, "individual": 0,
                         "agent_learned": 1, "conversation": 0},
            "total_tokens": 150, "token_budget": 8000,
            "degraded_reason": None,
        }

        factory = test_client._transport.app.state.session_factory_test
        async with factory() as session:
            session.add(ConversationRow(
                id="conv-m34", tenant_id="test-tenant-456",
                workspace_id="test-ws-001", user_id="test-user-123",
                agent_id="test-analyst", title="Spine view",
            ))
            session.add(MessageRow(
                id="msg-m34-asst", conversation_id="conv-m34",
                tenant_id="test-tenant-456", role="assistant",
                content="Here is the analysis.", sequence=1,
                metadata_={"context_manifest": manifest},
            ))
            await session.commit()

        resp = await test_client.get(
            "/v1/conversations/conv-m34", headers=auth_headers(),
        )
        assert resp.status_code == 200
        msg = next(
            m for m in resp.json()["messages"] if m["message_id"] == "msg-m34-asst"
        )
        assert msg["context_manifest"] is not None
        assert msg["context_manifest"]["by_layer"]["firm"] == 1
        assert msg["context_manifest"]["by_layer"]["agent_learned"] == 1
        assert len(msg["context_manifest"]["items"]) == 2

    @pytest.mark.asyncio
    async def test_message_without_manifest_returns_none(self, test_client):
        from cyrenza.models import ConversationRow, MessageRow

        factory = test_client._transport.app.state.session_factory_test
        async with factory() as session:
            session.add(ConversationRow(
                id="conv-m34-none", tenant_id="test-tenant-456",
                workspace_id="test-ws-001", user_id="test-user-123",
                agent_id="test-analyst", title="No manifest",
            ))
            session.add(MessageRow(
                id="msg-m34-none", conversation_id="conv-m34-none",
                tenant_id="test-tenant-456", role="user",
                content="hello", sequence=1, metadata_={},
            ))
            await session.commit()

        resp = await test_client.get(
            "/v1/conversations/conv-m34-none", headers=auth_headers(),
        )
        assert resp.status_code == 200
        msg = next(
            m for m in resp.json()["messages"] if m["message_id"] == "msg-m34-none"
        )
        assert msg["context_manifest"] is None
