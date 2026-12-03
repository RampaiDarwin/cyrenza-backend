"""Assistant auxiliary-context manifest and public-response boundary.

Two surfaces under test:

  * :func:`cyrenza.pipeline.context.build_context_manifest` — derives a
    compact, persistable record of the workspace, evidence, personal
    preference and conversation context used for a turn, carrying no file IDs.
  * ``GET /v1/conversations/{id}`` — keeps the persisted orchestration
    manifest private while restoring only customer-meaningful response state.
"""

from __future__ import annotations

import pytest

from cyrenza.pipeline.context import (
    CONTEXT_LAYER_CONVERSATION,
    CONTEXT_LAYER_EVIDENCE,
    CONTEXT_LAYER_ORDER,
    CONTEXT_LAYER_PERSONAL,
    CONTEXT_LAYER_WORKSPACE,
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
            source_type=ftype.value,
            source_id=f"id-{name}",
            source_name=name,
            document_id=f"doc-{name}",
        ),
        relevance_score=rel,
        importance_score=imp,
        recency_score=rec,
    )


def _compiled(frags: list[ContextFragment], *, total=100, budget=8000, degraded=None) -> CompiledContext:
    return CompiledContext(
        fragments=frags,
        system_context="",
        total_tokens=total,
        token_budget=budget,
        degraded_reason=degraded,
    )


# ---------------------------------------------------------------------------
# build_context_manifest
# ---------------------------------------------------------------------------


class TestBuildContextManifest:
    def test_groups_fragments_by_layer(self):
        frags = [
            _frag(FragmentType.SOURCE, "Q3.pdf"),  # evidence
            _frag(FragmentType.VAULT, "deck.pptx"),  # evidence
            _frag(FragmentType.USER_PROFILE, "profile"),  # personal
            _frag(FragmentType.IDENTITY, "identity"),  # personal
            _frag(FragmentType.WORKSPACE, "workspace"),  # workspace
            _frag(FragmentType.CONVERSATION, "history"),  # conversation
        ]
        m = build_context_manifest(_compiled(frags))

        assert m["by_layer"][CONTEXT_LAYER_EVIDENCE] == 2
        assert m["by_layer"][CONTEXT_LAYER_PERSONAL] == 2
        assert m["by_layer"][CONTEXT_LAYER_WORKSPACE] == 1
        assert m["by_layer"][CONTEXT_LAYER_CONVERSATION] == 1
        assert len(m["items"]) == 6
        profile = next(i for i in m["items"] if i["fragment_type"] == "user_profile")
        assert profile["layer"] == CONTEXT_LAYER_PERSONAL
        assert profile["source_name"] == "profile"

    def test_by_layer_always_has_all_four_keys(self):
        # Even when only one layer is present, all four keys exist (0-filled)
        # so the FE can render every layer heading deterministically.
        m = build_context_manifest(_compiled([_frag(FragmentType.SOURCE, "only.pdf")]))
        assert set(m["by_layer"].keys()) == set(CONTEXT_LAYER_ORDER)
        assert m["by_layer"][CONTEXT_LAYER_PERSONAL] == 0
        assert m["by_layer"][CONTEXT_LAYER_WORKSPACE] == 0
        assert m["by_layer"][CONTEXT_LAYER_CONVERSATION] == 0

    def test_carries_no_file_ids(self):
        # The manifest rides MessageRow.metadata to the client; it must not
        # carry raw file/chunk ids (source_id / document_id).
        m = build_context_manifest(_compiled([_frag(FragmentType.SOURCE, "secret.pdf")]))
        for item in m["items"]:
            assert "source_id" not in item
            assert "document_id" not in item
            assert set(item.keys()) == {
                "layer",
                "fragment_type",
                "source_type",
                "source_name",
                "score",
                "tokens",
            }

    def test_empty_fragments_yields_empty_manifest(self):
        m = build_context_manifest(_compiled([]))
        assert m["items"] == []
        assert all(m["by_layer"][layer] == 0 for layer in CONTEXT_LAYER_ORDER)

    def test_surfaces_totals_and_degraded_reason(self):
        m = build_context_manifest(
            _compiled([_frag(FragmentType.SOURCE, "x.pdf")], total=4321, budget=16000, degraded="pii_redacted"),
        )
        assert m["total_tokens"] == 4321
        assert m["token_budget"] == 16000
        assert m["degraded_reason"] == "pii_redacted"

    def test_score_reflects_layer_weight(self):
        # Evidence outranks presentation preferences in the contestable tier.
        frag = _frag(FragmentType.SOURCE, "source", rel=1.0, imp=1.0, rec=1.0)
        m = build_context_manifest(_compiled([frag]))
        assert m["items"][0]["score"] == pytest.approx(1.20)


# ---------------------------------------------------------------------------
# GET /v1/conversations/{id} keeps the manifest private
# ---------------------------------------------------------------------------


class TestConversationDetailKeepsManifestPrivate:
    @pytest.mark.asyncio
    async def test_assistant_message_does_not_surface_context_manifest(self, test_client):
        from cyrenza.models import ConversationRow, MessageRow

        manifest = {
            "items": [
                {
                    "layer": "evidence",
                    "fragment_type": "source",
                    "source_type": "rag",
                    "source_name": "Q3.pdf",
                    "score": 0.82,
                    "tokens": 120,
                },
                {
                    "layer": "personal_preference",
                    "fragment_type": "user_profile",
                    "source_type": "explicit_user_preferences",
                    "source_name": "Preferences",
                    "score": 0.9,
                    "tokens": 30,
                },
            ],
            "by_layer": {"workspace_context": 0, "evidence": 1, "personal_preference": 1, "conversation": 0},
            "total_tokens": 150,
            "token_budget": 8000,
            "degraded_reason": None,
        }

        factory = test_client._transport.app.state.session_factory_test
        async with factory() as session:
            session.add(
                ConversationRow(
                    id="conv-m34",
                    tenant_id="test-tenant-456",
                    workspace_id="test-ws-001",
                    user_id="test-user-123",
                    agent_id="test-analyst",
                    title="Spine view",
                )
            )
            session.add(
                MessageRow(
                    id="msg-m34-asst",
                    conversation_id="conv-m34",
                    tenant_id="test-tenant-456",
                    role="assistant",
                    content="Here is the analysis.",
                    sequence=1,
                    metadata_={
                        "context_manifest": manifest,
                        "context_receipt": {
                            "source_id": "secret-file-id",
                            "content_hash": "a" * 64,
                        },
                    },
                )
            )
            await session.commit()

        resp = await test_client.get(
            "/v1/conversations/conv-m34",
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        msg = next(m for m in resp.json()["messages"] if m["message_id"] == "msg-m34-asst")
        assert "context_manifest" not in msg
        assert "context_receipt" not in msg
        assert "metadata" not in msg
        assert "secret-file-id" not in resp.text
        assert "Q3.pdf" not in resp.text
        assert "Preferences" not in resp.text

    @pytest.mark.asyncio
    async def test_message_without_public_metadata_returns_none(self, test_client):
        from cyrenza.models import ConversationRow, MessageRow

        factory = test_client._transport.app.state.session_factory_test
        async with factory() as session:
            session.add(
                ConversationRow(
                    id="conv-m34-none",
                    tenant_id="test-tenant-456",
                    workspace_id="test-ws-001",
                    user_id="test-user-123",
                    agent_id="test-analyst",
                    title="No manifest",
                )
            )
            session.add(
                MessageRow(
                    id="msg-m34-none",
                    conversation_id="conv-m34-none",
                    tenant_id="test-tenant-456",
                    role="user",
                    content="hello",
                    sequence=1,
                    metadata_={},
                )
            )
            await session.commit()

        resp = await test_client.get(
            "/v1/conversations/conv-m34-none",
            headers=auth_headers(),
        )
        assert resp.status_code == 200
        msg = next(m for m in resp.json()["messages"] if m["message_id"] == "msg-m34-none")
        assert "context_manifest" not in msg
        assert "metadata" not in msg

    @pytest.mark.asyncio
    async def test_user_instruction_context_receipt_remains_private(self, test_client):
        from cyrenza.models import ConversationRow, MessageRow

        factory = test_client._transport.app.state.session_factory_test
        async with factory() as session:
            session.add(ConversationRow(
                id="conv-private-receipt",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                user_id="test-user-123",
                title="Private receipt",
            ))
            session.add(MessageRow(
                id="msg-private-receipt",
                conversation_id="conv-private-receipt",
                tenant_id="test-tenant-456",
                role="user",
                content="Review the lease.",
                sequence=1,
                metadata_={
                    "context_receipt": {
                        "source_id": "private-source-id",
                        "content_hash": "c" * 64,
                    },
                },
            ))
            await session.commit()

        response = await test_client.get(
            "/v1/conversations/conv-private-receipt",
            headers=auth_headers(),
        )
        assert response.status_code == 200
        assert "private-source-id" not in response.text
        assert "context_receipt" not in response.text

    @pytest.mark.asyncio
    async def test_stale_result_is_visible_without_disclosing_private_receipt(
        self, test_client,
    ):
        from cyrenza.models import ConversationRow, MessageRow

        factory = test_client._transport.app.state.session_factory_test
        async with factory() as session:
            session.add(ConversationRow(
                id="conv-stale-result",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                user_id="test-user-123",
                title="Stale result",
            ))
            session.add(MessageRow(
                id="msg-stale-result",
                conversation_id="conv-stale-result",
                tenant_id="test-tenant-456",
                role="assistant",
                content="The prior result.",
                sequence=1,
                metadata_={
                    "stale": True,
                    "stale_reason": "A source used for this result has a newer version.",
                    "context_receipt": {"source_id": "private-source-id"},
                },
            ))
            await session.commit()

        response = await test_client.get(
            "/v1/conversations/conv-stale-result",
            headers=auth_headers(),
        )
        message = response.json()["messages"][0]
        assert message["metadata"] == {
            "stale": True,
            "stale_reason": "A source used for this result has a newer version.",
        }
        assert "private-source-id" not in response.text

    @pytest.mark.asyncio
    async def test_interrupted_saved_document_does_not_look_like_completed_work(self, test_client):
        from cyrenza.models import ConversationRow, MessageRow

        factory = test_client._transport.app.state.session_factory_test
        async with factory() as session:
            session.add(ConversationRow(id="conv-incomplete-document", tenant_id="test-tenant-456",
                workspace_id="test-ws-001", user_id="test-user-123", title="Interrupted document"))
            session.add(MessageRow(id="msg-incomplete-document", conversation_id="conv-incomplete-document",
                tenant_id="test-tenant-456", role="assistant", content="", sequence=1,
                stop_reason="error", metadata_={"duration_ms": 62207,
                    "context_receipt": {"source_id": "private-source-id"}}))
            await session.commit()

        response = await test_client.get("/v1/conversations/conv-incomplete-document", headers=auth_headers())
        assert response.status_code == 200
        metadata = response.json()["messages"][0]["metadata"]
        assert metadata["stop_reason"] == "error"
        assert metadata["partial"] is True
        assert metadata["duration_ms"] == 62207
        assert "did not finish" in metadata["error"]
        assert "private-source-id" not in response.text
