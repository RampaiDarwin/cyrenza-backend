"""Same Deal, different private accounts; grants never become workspace access."""

import hashlib
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from cyrenza.auth.middleware import AuthContext
from cyrenza.models import (
    ConversationRow,
    DealDocumentRow,
    DealRow,
    DealShareRow,
    MessageRow,
    UserRow,
    VaultFileRow,
    WorkspaceMemberRow,
    WorkspaceRow,
)
from tests.conftest import auth_headers

TENANT = "test-tenant-456"
OWNER = "test-user-123"
READER = "deal-colleague"


@pytest.fixture
async def shared_matter(test_client, tmp_path, monkeypatch):
    from cyrenza.config import get_settings
    from cyrenza.vault.storage import store_artifact

    monkeypatch.setattr(get_settings(), "storage_backend", "local")
    monkeypatch.setattr(get_settings(), "local_storage_path", str(tmp_path))
    factory = test_client._transport.app.state.session_factory_test
    async with factory() as db:
        db.add(UserRow(id=READER, tenant_id=TENANT, email="colleague@example.test", role="user", status="active"))
        await db.flush()
        db.add(
            WorkspaceRow(
                id="colleague-private",
                tenant_id=TENANT,
                owner_id=READER,
                is_personal=True,
                name="Colleague",
                slug="colleague",
            )
        )
        db.add_all(
            [
                DealRow(
                    id=id,
                    tenant_id=TENANT,
                    workspace_id="test-ws-001",
                    name=name,
                    deal_type="refinance",
                    currency="USD",
                    created_by_user_id=OWNER,
                )
                for id, name in (("shared-deal", "Northbank refinancing"), ("private-deal", "Unrelated matter"))
            ]
        )
        db.add(
            ConversationRow(
                id="owner-conversation",
                tenant_id=TENANT,
                workspace_id="test-ws-001",
                user_id=OWNER,
                deal_id="shared-deal",
            )
        )
        for id in ("shared-proposal", "private-file"):
            content = b"Fixed annual interest: 6%." if id == "shared-proposal" else b"UNRELATED PRIVATE EVIDENCE"
            path, _ = await store_artifact(id, f"{id}.txt", content, TENANT)
            db.add(
                VaultFileRow(
                    id=id,
                    tenant_id=TENANT,
                    workspace_id="test-ws-001",
                    owner_id=OWNER,
                    filename=f"{id}.txt",
                    document_type="txt",
                    storage_path=path,
                    size_bytes=len(content),
                    storage_backend="local",
                    status="ready",
                    security_status="clean",
                    content_hash=hashlib.sha256(content).hexdigest(),
                )
            )
        await db.flush()
        db.add(
            DealDocumentRow(
                id="shared-document",
                tenant_id=TENANT,
                workspace_id="test-ws-001",
                deal_id="shared-deal",
                vault_file_id="shared-proposal",
                document_kind="lender_term_sheet",
                extraction_status="completed",
            )
        )
        await db.commit()
    return factory


async def invite(client, *, version=0, user=OWNER, files=None):
    selected = ["shared-proposal"] if files is None else files
    preview = await client.get("/v1/deals/shared-deal/sharing", headers=auth_headers(user_id=user, role="user"))
    available = {file["file_id"]: file["basis"] for file in preview.json().get("files", [])}
    return await client.put(
        "/v1/deals/shared-deal/sharing",
        headers=auth_headers(user_id=user, role="user"),
        json={
            "user_id": READER,
            "files": [{"file_id": id, "basis": available.get(id, "0" * 64)} for id in selected],
            "expected_version": version,
        },
    )


@pytest.mark.asyncio
async def test_invitation_exposes_only_selected_deal_and_exact_files(test_client, shared_matter):
    headers = auth_headers(user_id=READER, role="user")
    before = await test_client.get("/v1/deals/shared-deal", headers=headers)
    assert before.status_code in {403, 404}
    grant = await invite(test_client)
    assert grant.status_code == 200, grant.text
    assert grant.json()["version"] == 1
    listed = await test_client.get("/v1/deals", params={"workspace_id": "colleague-private"}, headers=headers)
    assert listed.status_code == 200, listed.text
    assert [row["deal_id"] for row in listed.json()["deals"]] == ["shared-deal"]
    opened = await test_client.get("/v1/deals/shared-deal", headers=headers)
    assert opened.status_code == 200, opened.text
    assert not opened.json()["capabilities"]["can_attach_files"]
    source = await test_client.get("/v1/vault/files/shared-proposal", headers=headers)
    assert source.status_code == 200, source.text
    downloaded = await test_client.get("/v1/vault/files/shared-proposal/download", headers=headers)
    assert downloaded.status_code == 200, downloaded.text
    assert downloaded.content == b"Fixed annual interest: 6%."
    for path in (
        "/v1/deals/private-deal",
        "/v1/vault/files/private-file",
        "/v1/conversations/owner-conversation",
        "/v1/workspaces/test-ws-001",
    ):
        denied = await test_client.get(path, headers=headers)
        assert denied.status_code in {403, 404}, (path, denied.text)
    private_vault = await test_client.get("/v1/vault/files", params={"workspace_id": "test-ws-001"}, headers=headers)
    assert private_vault.status_code in {403, 404}
    async with shared_matter() as db:
        assert not (await db.scalars(select(WorkspaceMemberRow).where(WorkspaceMemberRow.user_id == READER))).all()
        from cyrenza.cre.context import build_deal_context_projection

        projection = await build_deal_context_projection(
            db,
            tenant_id=TENANT,
            workspace_id="colleague-private",
            deal_id="shared-deal",
            user_id=READER,
            query="What evidence supports this Deal?",
        )
        assert "shared-proposal.txt" in str(projection)
        assert "private-file" not in str(projection)
        assert projection["payload"]["shared_access"]["permission"] == "read"


@pytest.mark.asyncio
async def test_revoke_and_source_change_do_not_preserve_old_grants(test_client, shared_matter):
    assert (await invite(test_client)).status_code == 200
    async with shared_matter() as db:
        file = await db.get(VaultFileRow, "shared-proposal")
        file.content_hash = "corrected-source"
        await db.commit()
    headers = auth_headers(user_id=READER, role="user")
    assert (await test_client.get("/v1/vault/files/shared-proposal", headers=headers)).status_code == 404
    assert (await invite(test_client, version=0)).status_code == 409
    assert (await invite(test_client, version=1)).status_code == 200
    assert (await test_client.get("/v1/vault/files/shared-proposal", headers=headers)).status_code == 200
    revoke = await test_client.delete(f"/v1/deals/shared-deal/sharing/{READER}", headers=auth_headers(role="user"))
    assert revoke.status_code == 204
    assert (await test_client.get("/v1/deals/shared-deal", headers=headers)).status_code in {403, 404}
    assert (await test_client.get("/v1/vault/files/shared-proposal", headers=headers)).status_code == 404
    assert (
        await test_client.delete(f"/v1/deals/shared-deal/sharing/{READER}", headers=auth_headers(role="user"))
    ).status_code == 204


@pytest.mark.asyncio
async def test_read_share_does_not_grant_write_approval_or_resharing(test_client, shared_matter):
    assert (await invite(test_client)).status_code == 200
    assert (await invite(test_client, version=1, user=READER)).status_code == 403
    from cyrenza.tools.authorization import ToolAuthorizationRequirement, require_tool_authority
    from cyrenza.tools.base import ToolContext

    async with shared_matter() as db:
        ctx = ToolContext(
            tenant_id=TENANT,
            user_id=READER,
            workspace_id="colleague-private",
            deal_id="shared-deal",
            db=db,
            redis=AsyncMock(),
            tenant_role="user",
        )
        await require_tool_authority(ctx, ToolAuthorizationRequirement("viewer", "read", allow_shared_read=True))
        with pytest.raises(PermissionError):
            await require_tool_authority(ctx, ToolAuthorizationRequirement("viewer", "read"))
        with pytest.raises(PermissionError):
            await require_tool_authority(ctx, ToolAuthorizationRequirement("editor", "edit"))
        with pytest.raises(PermissionError):
            await require_tool_authority(ctx, ToolAuthorizationRequirement("admin", "approve"))


@pytest.mark.asyncio
async def test_stream_rechecks_revocation_between_frames(test_client, shared_matter):
    from cyrenza.pipeline.sse_accumulator import sse_frame
    from cyrenza.security.derived_access import guard_stream_output

    assert (await invite(test_client)).status_code == 200

    async def frames():
        yield sse_frame("text_delta", "1", '{"text":"Allowed"}')
        async with shared_matter() as db:
            share = await db.scalar(select(DealShareRow))
            share.is_active = False
            await db.commit()
        yield sse_frame("text_delta", "2", '{"text":"DO NOT DISCLOSE"}')

    output = b"".join(
        [
            item
            async for item in guard_stream_output(
                frames(),
                auth=AuthContext(tenant_id=TENANT, user_id=READER),
                session_factory=shared_matter,
                stream_id="test",
                workspace_id="colleague-private",
                references={("deal", "shared-deal")},
            )
        ]
    )
    assert b"Allowed" in output and b"ACCESS_REVOKED" in output and b"DO NOT DISCLOSE" not in output


@pytest.mark.asyncio
async def test_invitee_reads_evidence_through_the_same_assistant_and_keeps_a_private_conversation(
    test_client, shared_matter, mock_redis, monkeypatch, controlled_prose_review
):
    from tests.test_pipeline import _stream

    assert (await invite(test_client)).status_code == 200
    monkeypatch.setattr("cyrenza.routers.chat.get_redis", lambda: mock_redis)
    provider = _stream(
        [
            (
                "",
                [
                    {
                        "id": "read-shared-file",
                        "name": "vault_evidence",
                        "input": {"instruction": "Read the shared proposal.", "file_ids": ["shared-proposal"]},
                    }
                ],
            ),
            ("The shared proposal states a fixed annual interest rate of 6%.", None),
        ]
    )
    monkeypatch.setattr("cyrenza.pipeline.stream.stream_with_fallback", provider)
    monkeypatch.setattr("cyrenza.pipeline.stream.record_usage", AsyncMock())
    monkeypatch.setattr("cyrenza.pipeline.stream._generate_title_inline", AsyncMock(return_value=None))
    response = await test_client.post(
        "/v1/chat/completions",
        headers=auth_headers(user_id=READER, role="user"),
        json={
            "workspace_id": "colleague-private",
            "deal_id": "shared-deal",
            "message": "What rate is offered in the shared proposal?",
            "stream": False,
        },
    )
    assert response.status_code == 200, response.text
    assert "fixed annual interest rate of 6%" in response.text
    assert provider.count() == 2
    async with shared_matter() as db:
        conversation = await db.scalar(select(ConversationRow).where(ConversationRow.user_id == READER))
        assert conversation.workspace_id == "colleague-private"
        assert conversation.deal_id == "shared-deal"
        message = await db.scalar(
            select(MessageRow).where(MessageRow.conversation_id == conversation.id, MessageRow.role == "assistant")
        )
        assert not message.tool_calls[0]["result_is_error"], message.tool_calls[0]["result_content"]
        assert "6%" in message.tool_calls[0]["result_content"]
        cid = conversation.id
    reopened = await test_client.get(f"/v1/conversations/{cid}", headers=auth_headers(user_id=READER, role="user"))
    assert reopened.status_code == 200
    assert (await test_client.get(f"/v1/conversations/{cid}", headers=auth_headers(role="user"))).status_code == 404
    assert (
        await test_client.delete(f"/v1/deals/shared-deal/sharing/{READER}", headers=auth_headers(role="user"))
    ).status_code == 204
    assert (
        await test_client.get(f"/v1/conversations/{cid}", headers=auth_headers(user_id=READER, role="user"))
    ).status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("invalid", ["unlinked", "confidential", "wrong_firm", "inactive", "wall"])
async def test_owner_cannot_grant_unavailable_evidence_or_recipient(test_client, shared_matter, monkeypatch, invalid):
    if invalid == "wall":

        async def excluded(**kwargs):
            return frozenset({"shared-deal"}) if kwargs["user_id"] == READER else frozenset()

        monkeypatch.setattr("cyrenza.security.walls.excluded_entity_ids_for_user", excluded)
    async with shared_matter() as db:
        if invalid == "confidential":
            file = await db.get(VaultFileRow, "shared-proposal")
            file.access_level = "confidential"
        if invalid in {"wrong_firm", "inactive"}:
            user = await db.get(UserRow, READER)
            if invalid == "wrong_firm":
                user.tenant_id = "other-firm"
            else:
                user.status = "suspended"
        await db.commit()
    response = await invite(test_client, files=["private-file"] if invalid == "unlinked" else None)
    assert response.status_code in {403, 404, 409}
    async with shared_matter() as db:
        assert not (await db.scalars(select(DealShareRow))).all()


@pytest.mark.asyncio
async def test_confirmation_cannot_silently_share_a_replacement(test_client, shared_matter):
    headers = auth_headers(role="user")
    preview = (await test_client.get("/v1/deals/shared-deal/sharing", headers=headers)).json()
    selected = [{"file_id": file["file_id"], "basis": file["basis"]} for file in preview["files"]]
    async with shared_matter() as db:
        source = await db.get(VaultFileRow, "shared-proposal")
        source.version += 1
        source.content_hash = "new-revision"
        await db.commit()
    rejected = await test_client.put(
        "/v1/deals/shared-deal/sharing",
        headers=headers,
        json={"user_id": READER, "files": selected, "expected_version": 0},
    )
    assert rejected.status_code == 409
    async with shared_matter() as db:
        assert not (await db.scalars(select(DealShareRow))).all()
    assert (await invite(test_client)).status_code == 200


@pytest.mark.asyncio
async def test_sharing_cannot_bypass_another_deal_wall_on_the_same_file(test_client, shared_matter, monkeypatch):
    async def excluded(**kwargs):
        return frozenset({"private-deal"}) if kwargs["user_id"] == READER else frozenset()

    monkeypatch.setattr("cyrenza.security.walls.excluded_entity_ids_for_user", excluded)
    async with shared_matter() as db:
        db.add(
            DealDocumentRow(
                tenant_id=TENANT,
                workspace_id="test-ws-001",
                deal_id="private-deal",
                vault_file_id="shared-proposal",
                document_kind="lender_term_sheet",
            )
        )
        await db.commit()
    rejected = await invite(test_client)
    assert rejected.status_code == 403
    async with shared_matter() as db:
        assert not (await db.scalars(select(DealShareRow))).all()


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["unlinked", "acl", "owner_inactive", "recipient_inactive"])
async def test_live_grant_rechecks_its_authority_and_source_links(test_client, shared_matter, change):
    assert (await invite(test_client)).status_code == 200
    async with shared_matter() as db:
        if change == "unlinked":
            await db.delete(await db.get(DealDocumentRow, "shared-document"))
        elif change == "acl":
            (await db.get(VaultFileRow, "shared-proposal")).allowed_users = [OWNER]
        else:
            (await db.get(UserRow, OWNER if change == "owner_inactive" else READER)).status = "suspended"
        await db.commit()
    response = await test_client.get(
        "/v1/vault/files/shared-proposal", headers=auth_headers(user_id=READER, role="user")
    )
    assert response.status_code in {401, 403, 404}


@pytest.mark.asyncio
async def test_read_grant_does_not_open_private_production_routes_or_search(test_client, shared_matter):
    from cyrenza.models import DealParticipantRow

    async with shared_matter() as db:
        db.add(
            DealParticipantRow(
                id="private-party",
                tenant_id=TENANT,
                workspace_id="test-ws-001",
                deal_id="shared-deal",
                name="SecretCounterparty",
                role="lender",
                created_by_user_id=OWNER,
            )
        )
        await db.commit()
    assert (await invite(test_client)).status_code == 200
    headers = auth_headers(user_id=READER, role="user")
    for suffix in ("commercial-context", "activity", "documents", "variances", "deal-room"):
        response = await test_client.get(f"/v1/deals/shared-deal/{suffix}", headers=headers)
        assert response.status_code in {403, 404}, (suffix, response.text)
    for filters in ({"q": "SecretCounterparty"}, {"counterparty": "SecretCounterparty"}, {"attention_only": True}):
        response = await test_client.get(
            "/v1/deals", params={"workspace_id": "colleague-private", **filters}, headers=headers
        )
        assert response.status_code == 200, response.text
        assert response.json()["total"] == 0
    from cyrenza.tools.base import ToolContext
    from cyrenza.tools.deal_workspace import DealStateTool

    async with shared_matter() as db:
        ctx = ToolContext(
            tenant_id=TENANT,
            user_id=READER,
            workspace_id="colleague-private",
            db=db,
            redis=AsyncMock(),
            tenant_role="user",
        )
        result = await DealStateTool().safe_execute({"action": "list", "query": "SecretCounterparty"}, ctx)
        assert not result.is_error, result.content
        assert "shared-deal" not in str(result.data)
