"""Durable Deal Intake API and atomic confirmation tests."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from tests.conftest import auth_headers


def _session_factory_from(test_client):
    return test_client._transport.app.state.session_factory_test


async def _add_assistant_conversation(factory, conversation_id: str) -> None:
    from cyrenza.models import ConversationRow

    async with factory() as session:
        session.add(ConversationRow(
            id=conversation_id,
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            user_id="test-user-123",
            title="Bring a Deal",
        ))
        await session.commit()


async def _confirmation_body(
    factory,
    *,
    intake_id: str,
    conversation_id: str,
    action_id: str,
) -> dict[str, object]:
    from cyrenza.models import DealIntakeRow, UserActionRequestRow

    async with factory() as session:
        intake = await session.get(DealIntakeRow, intake_id)
        action = UserActionRequestRow(
            id=action_id,
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            conversation_id=conversation_id,
            action_kind="confirmation",
            reason="reserved_authority",
            prompt_text="Bring this Deal to Cyrenza?",
            options=[
                {"id": "confirm", "label": "Bring Deal to Cyrenza"},
                {"id": "cancel", "label": "Cancel"},
            ],
            target={
                "object_type": "deal_intake",
                "object_id": intake_id,
                "capability": "confirm_deal_context",
                "proposal_version": intake.proposal_version,
            },
            status="pending",
            requested_by_user_id="test-user-123",
        )
        session.add(action)
        await session.commit()
        return {
            "proposal_version": intake.proposal_version,
            "conversation_id": conversation_id,
            "user_action_request_id": action_id,
        }


@pytest.mark.asyncio
async def test_deal_intake_is_assistant_only(test_client) -> None:
    response = await test_client.post(
        "/v1/deal-intakes",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "idempotency_key": "manual-intake-is-not-a-mode",
            "evidence_mode": "none",
        },
    )
    assert response.status_code == 422
    assert "conversation_id" in response.text


@pytest.mark.asyncio
async def test_deal_intake_package_to_confirmed_deal_is_idempotent(
    test_client, monkeypatch,
) -> None:
    from cyrenza.models import (
        DealDocumentRow,
        DealIntakeRow,
        DealRow,
        PropertyRow,
        VaultFileRow,
        VaultFolderRow,
    )

    monkeypatch.setattr(
        "cyrenza.routers.cre_intake.schedule_deal_document_ingestion",
        lambda *_args, **_kwargs: None,
    )
    factory = _session_factory_from(test_client)
    conversation_id = "atlantic-intake-conversation"
    await _add_assistant_conversation(factory, conversation_id)
    async with factory() as session:
        session.add_all([
            VaultFileRow(
                id="intake-om-file",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                filename="Atlantic Quarter OM.pdf",
                document_type="pdf",
                size_bytes=1000,
                storage_path="test/atlantic-quarter-om.pdf",
                content_hash="a" * 64,
                status="ready",
                owner_id="test-user-123",
            ),
            VaultFileRow(
                id="intake-rent-roll-file",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                filename="Atlantic Quarter Rent Roll.xlsx",
                document_type="xlsx",
                size_bytes=2000,
                storage_path="test/atlantic-quarter-rent-roll.xlsx",
                content_hash="b" * 64,
                status="ready",
                owner_id="test-user-123",
            ),
            VaultFileRow(
                id="intake-unknown-file",
                tenant_id="test-tenant-456",
                workspace_id="test-ws-001",
                filename="AQ supporting schedule.pdf",
                document_type="pdf",
                size_bytes=500,
                storage_path="test/aq-supporting-schedule.pdf",
                content_hash="c" * 64,
                status="ready",
                owner_id="test-user-123",
            ),
        ])
        await session.commit()

    create_body = {
        "workspace_id": "test-ws-001",
        "conversation_id": conversation_id,
        "idempotency_key": "atlantic-quarter-package-001",
        "evidence_mode": "local",
    }
    created = await test_client.post(
        "/v1/deal-intakes", headers=auth_headers(), json=create_body,
    )
    assert created.status_code == 201, created.text
    intake_id = created.json()["intake"]["intake_id"]

    repeated_create = await test_client.post(
        "/v1/deal-intakes", headers=auth_headers(), json=create_body,
    )
    assert repeated_create.status_code == 201
    assert repeated_create.json()["intake"]["intake_id"] == intake_id

    source_paths = {
        "intake-om-file": "Seller Data Room/05 Property Information/Atlantic Quarter OM.pdf",
        "intake-rent-roll-file": "Seller Data Room/01 Financial/Atlantic Quarter Rent Roll.xlsx",
        "intake-unknown-file": "Seller Data Room/05 Property Information/AQ supporting schedule.pdf",
    }
    for file_id, source_path in source_paths.items():
        attached = await test_client.post(
            f"/v1/deal-intakes/{intake_id}/files",
            headers=auth_headers(),
            json={
                "vault_file_id": file_id,
                "source_provider": "local",
                "source_path": source_path,
            },
        )
        assert attached.status_code == 201, attached.text

    package = attached.json()
    assert package["intake"]["document_summary"]["file_count"] == 3
    assert package["intake"]["document_summary"]["by_document_kind"] == {
        "offering_memorandum": 1,
        "rent_roll": 1,
        "other": 1,
    }
    attention_file = next(row for row in package["files"] if row["requires_confirmation"])
    assert attention_file["filename"] == "AQ supporting schedule.pdf"

    prepared = await test_client.post(
        f"/v1/deal-intakes/{intake_id}/prepare",
        headers=auth_headers(),
        json={
            "proposal": {
                "name": "Atlantic Quarter Acquisition",
                "deal_type": "acquisition",
                "currency": "ZAR",
                "target_price": "480000000",
                "property": {
                    "name": "Atlantic Quarter",
                    "asset_class": "retail",
                    "city": "Cape Town",
                    "gross_leasable_area": "84200",
                    "area_unit": "sqm",
                },
            },
        },
    )
    assert prepared.status_code == 200, prepared.text
    # Document classification uncertainty is carried into the Deal Room; it
    # does not turn Deal identity confirmation into a processing form.
    assert prepared.json()["intake"]["status"] == "ready_for_confirmation"

    reviewed = await test_client.patch(
        f"/v1/deal-intakes/{intake_id}/files/{attention_file['intake_file_id']}",
        headers=auth_headers(),
        json={
            "document_kind": "other",
            "requires_confirmation": False,
            "is_duplicate": False,
        },
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["intake"]["attention_items"] == []

    ready = await test_client.post(
        f"/v1/deal-intakes/{intake_id}/prepare",
        headers=auth_headers(),
        json={"proposal": {}},
    )
    assert ready.status_code == 200
    assert ready.json()["intake"]["status"] == "ready_for_confirmation"

    confirmation_body = await _confirmation_body(
        factory,
        intake_id=intake_id,
        conversation_id=conversation_id,
        action_id="atlantic-confirm-action",
    )

    confirmed = await test_client.post(
        f"/v1/deal-intakes/{intake_id}/confirm",
        headers=auth_headers(),
        json=confirmation_body,
    )
    assert confirmed.status_code == 200, confirmed.text
    deal_id = confirmed.json()["deal_id"]
    property_id = confirmed.json()["property_id"]

    repeated_confirmation = await test_client.post(
        f"/v1/deal-intakes/{intake_id}/confirm",
        headers=auth_headers(),
        json=confirmation_body,
    )
    assert repeated_confirmation.status_code == 200
    assert repeated_confirmation.json()["deal_id"] == deal_id

    async with factory() as session:
        assert await session.scalar(select(func.count()).select_from(DealRow)) == 1
        assert await session.scalar(select(func.count()).select_from(PropertyRow)) == 1
        assert await session.scalar(select(func.count()).select_from(DealDocumentRow)) == 3
        intake = await session.get(DealIntakeRow, intake_id)
        deal = await session.get(DealRow, deal_id)
        assert intake.status == "confirmed"
        assert intake.confirmed_deal_id == deal_id
        assert deal.property_id == property_id
        assert deal.metadata_["missing_evidence"] == ["operating_statement"]

        folders = list((await session.scalars(
            select(VaultFolderRow).where(
                VaultFolderRow.workspace_id == "test-ws-001",
            )
        )).all())
        folder_paths = {row.path for row in folders}
        assert "Properties/Atlantic Quarter/Deals/Atlantic Quarter Acquisition/Source Documents" in folder_paths
        assert "Properties/Atlantic Quarter/Deals/Atlantic Quarter Acquisition/Outputs" in folder_paths
        financial_path = (
            "Properties/Atlantic Quarter/Deals/Atlantic Quarter Acquisition/"
            "Source Documents/Seller Data Room/01 Financial"
        )
        property_information_path = (
            "Properties/Atlantic Quarter/Deals/Atlantic Quarter Acquisition/"
            "Source Documents/Seller Data Room/05 Property Information"
        )
        assert financial_path in folder_paths
        assert property_information_path in folder_paths

        folder_ids = {row.path: row.id for row in folders}
        files = list((await session.scalars(select(VaultFileRow).where(
            VaultFileRow.id.in_({
                "intake-om-file", "intake-rent-roll-file", "intake-unknown-file",
            })
        ))).all())
        files_by_id = {row.id: row for row in files}
        assert files_by_id["intake-rent-roll-file"].folder_id == folder_ids[financial_path]
        assert files_by_id["intake-om-file"].folder_id == folder_ids[property_information_path]
        assert files_by_id["intake-unknown-file"].folder_id == folder_ids[property_information_path]

    events = await test_client.get(
        f"/v1/deal-intakes/{intake_id}/events",
        headers=auth_headers(),
    )
    assert events.status_code == 200
    assert "event: file_received" in events.text
    assert "event: proposal_ready" in events.text
    assert "event: confirmation_completed" in events.text


@pytest.mark.asyncio
async def test_document_interpretation_attention_does_not_block_deal_creation(test_client) -> None:
    from cyrenza.models import VaultFileRow

    factory = _session_factory_from(test_client)
    conversation_id = "document-attention-conversation"
    await _add_assistant_conversation(factory, conversation_id)
    async with factory() as session:
        session.add(VaultFileRow(
            id="intake-unresolved-file",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="unknown-package-file.bin",
            document_type="bin",
            size_bytes=100,
            storage_path="test/unknown.bin",
            status="ready",
            owner_id="test-user-123",
        ))
        await session.commit()

    created = await test_client.post(
        "/v1/deal-intakes",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "conversation_id": conversation_id,
            "idempotency_key": "unresolved-attention-001",
            "proposal": {
                "name": "Unresolved Deal",
                "deal_type": "acquisition",
                "property": {"name": "Unresolved Property", "asset_class": "office"},
            },
        },
    )
    intake_id = created.json()["intake"]["intake_id"]
    await test_client.post(
        f"/v1/deal-intakes/{intake_id}/files",
        headers=auth_headers(),
        json={"vault_file_id": "intake-unresolved-file"},
    )
    await test_client.post(
        f"/v1/deal-intakes/{intake_id}/prepare",
        headers=auth_headers(),
        json={"proposal": {}},
    )

    confirmation_body = await _confirmation_body(
        factory,
        intake_id=intake_id,
        conversation_id=conversation_id,
        action_id="document-attention-action",
    )

    confirmation = await test_client.post(
        f"/v1/deal-intakes/{intake_id}/confirm",
        headers=auth_headers(),
        json=confirmation_body,
    )
    assert confirmation.status_code == 200, confirmation.text
    assert confirmation.json()["deal_id"]


@pytest.mark.asyncio
async def test_assistant_confirmation_requires_current_authenticated_action(test_client) -> None:
    from cyrenza.models import ConversationRow, UserActionRequestRow

    factory = _session_factory_from(test_client)
    async with factory() as session:
        session.add(ConversationRow(
            id="assistant-deal-conversation",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            user_id="test-user-123",
            title="Create Northbank Acquisition",
        ))
        await session.commit()

    created = await test_client.post(
        "/v1/deal-intakes",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "conversation_id": "assistant-deal-conversation",
            "idempotency_key": "assistant-deal-confirmation-001",
            "proposal": {
                "name": "Northbank Acquisition",
                "deal_type": "acquisition",
                "property": {"name": "Northbank", "asset_class": "industrial"},
            },
        },
    )
    assert created.status_code == 201, created.text
    intake_id = created.json()["intake"]["intake_id"]
    prepared = await test_client.post(
        f"/v1/deal-intakes/{intake_id}/prepare",
        headers=auth_headers(),
        json={"proposal": {}},
    )
    assert prepared.status_code == 200, prepared.text
    proposal_version = prepared.json()["intake"]["proposal_version"]

    missing_action = await test_client.post(
        f"/v1/deal-intakes/{intake_id}/confirm",
        headers=auth_headers(),
        json={
            "proposal_version": proposal_version,
            "conversation_id": "assistant-deal-conversation",
        },
    )
    assert missing_action.status_code == 409

    async with factory() as session:
        session.add(UserActionRequestRow(
            id="assistant-deal-confirm-action",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            conversation_id="assistant-deal-conversation",
            action_kind="confirmation",
            reason="reserved_authority",
            prompt_text="Create Northbank Acquisition?",
            options=[{"id": "confirm", "label": "Bring Deal to Cyrenza"}, {"id": "cancel", "label": "Cancel"}],
            target={
                "object_type": "deal_intake",
                "object_id": intake_id,
                "capability": "confirm_deal_context",
                "proposal_version": proposal_version - 1,
            },
            status="pending",
            requested_by_user_id="test-user-123",
        ))
        await session.commit()

    stale_action = await test_client.post(
        f"/v1/deal-intakes/{intake_id}/confirm",
        headers=auth_headers(),
        json={
            "proposal_version": proposal_version,
            "conversation_id": "assistant-deal-conversation",
            "user_action_request_id": "assistant-deal-confirm-action",
        },
    )
    assert stale_action.status_code == 409

    async with factory() as session:
        action = await session.get(UserActionRequestRow, "assistant-deal-confirm-action")
        action.target = {**dict(action.target or {}), "proposal_version": proposal_version}
        await session.commit()

    confirmed = await test_client.post(
        f"/v1/deal-intakes/{intake_id}/confirm",
        headers=auth_headers(),
        json={
            "proposal_version": proposal_version,
            "conversation_id": "assistant-deal-conversation",
            "user_action_request_id": "assistant-deal-confirm-action",
        },
    )
    assert confirmed.status_code == 200, confirmed.text

    async with factory() as session:
        conversation = await session.get(ConversationRow, "assistant-deal-conversation")
        action = await session.get(UserActionRequestRow, "assistant-deal-confirm-action")
        assert conversation.deal_id == confirmed.json()["deal_id"]
        assert action.status == "resolved"
        assert action.selected_option_id == "confirm"


@pytest.mark.asyncio
async def test_assistant_cancellation_resolves_action_without_creating_deal(test_client) -> None:
    from cyrenza.models import (
        ConversationRow,
        DealIntakeRow,
        DealRow,
        UserActionRequestRow,
    )

    factory = _session_factory_from(test_client)
    async with factory() as session:
        conversation = ConversationRow(
            id="cancel-deal-conversation",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            user_id="test-user-123",
            title="Do not create Northbank",
        )
        intake = DealIntakeRow(
            id="cancel-deal-intake",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            conversation_id=conversation.id,
            status="ready_for_confirmation",
            evidence_mode="none",
            proposal_version=2,
            proposal={
                "name": "Northbank Acquisition",
                "deal_type": "acquisition",
                "stage": "screening",
                "property": {"name": "Northbank", "asset_class": "industrial"},
            },
            idempotency_key="cancel-deal-intake-key",
            created_by_user_id="test-user-123",
        )
        action = UserActionRequestRow(
            id="cancel-deal-action",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            conversation_id=conversation.id,
            action_kind="confirmation",
            reason="reserved_authority",
            prompt_text="Create Northbank Acquisition?",
            options=[{"id": "confirm", "label": "Bring Deal to Cyrenza"}, {"id": "cancel", "label": "Cancel"}],
            target={
                "object_type": "deal_intake",
                "object_id": intake.id,
                "capability": "confirm_deal_context",
                "proposal_version": 2,
            },
            status="pending",
            requested_by_user_id="test-user-123",
        )
        session.add_all([conversation, intake, action])
        await session.commit()

    cancelled = await test_client.post(
        "/v1/deal-intakes/cancel-deal-intake/cancel",
        headers=auth_headers(),
        json={
            "proposal_version": 2,
            "conversation_id": "cancel-deal-conversation",
            "user_action_request_id": "cancel-deal-action",
        },
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["intake"]["status"] == "cancelled"

    async with factory() as session:
        action = await session.get(UserActionRequestRow, "cancel-deal-action")
        assert action.status == "resolved"
        assert action.selected_option_id == "cancel"
        assert await session.scalar(select(func.count()).select_from(DealRow)) == 0


@pytest.mark.asyncio
async def test_connected_source_browse_and_durable_import_start(
    test_client, monkeypatch,
) -> None:
    from cyrenza.connectors.selection import ConnectedSourceItem, ConnectedSourcePage
    from cyrenza.models import ConnectorConfigRow, DealIntakeEventRow, DealIntakeRow

    factory = _session_factory_from(test_client)
    conversation_id = "connected-intake-conversation"
    await _add_assistant_conversation(factory, conversation_id)
    async with factory() as session:
        session.add(ConnectorConfigRow(
            id="connected-drive-1",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            connector_type="google_drive",
            display_name="Acquisitions Drive",
            credentials_encrypted="encrypted-for-test",
            config={},
            is_active=True,
            created_by="test-user-123",
        ))
        await session.commit()

    async def fake_browse(*_args, **_kwargs):
        return ConnectedSourcePage(items=[ConnectedSourceItem(
            resource_id="seller-data-room",
            name="Seller Data Room",
            item_type="folder",
            is_container=True,
        )])

    monkeypatch.setattr(
        "cyrenza.connectors.selection.browse_connected_source",
        fake_browse,
    )
    browsed = await test_client.get(
        "/v1/connectors/connected-drive-1/browse",
        headers=auth_headers(),
    )
    assert browsed.status_code == 200, browsed.text
    assert browsed.json()["items"] == [{
        "resource_id": "seller-data-room",
        "name": "Seller Data Room",
        "item_type": "folder",
        "is_container": True,
        "mime_type": None,
        "size_bytes": None,
        "modified_at": None,
        "parent_id": None,
        "source_path": None,
        "metadata": {},
    }]

    created = await test_client.post(
        "/v1/deal-intakes",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "conversation_id": conversation_id,
            "idempotency_key": "connected-intake-001",
            "evidence_mode": "connected",
        },
    )
    intake_id = created.json()["intake"]["intake_id"]
    spawned: list[str] = []

    def fake_spawn(name, coroutine, **_kwargs):
        spawned.append(name)
        coroutine.close()
        return None

    monkeypatch.setattr("cyrenza.observability.task_manager.spawn", fake_spawn)
    started = await test_client.post(
        f"/v1/deal-intakes/{intake_id}/connected-imports",
        headers=auth_headers(),
        json={
            "connector_id": "connected-drive-1",
            "resource_ids": ["seller-data-room"],
            "idempotency_key": "drive-selection-001",
        },
    )
    assert started.status_code == 202, started.text
    assert started.json()["intake"]["status"] == "processing"
    assert started.json()["intake"]["evidence_mode"] == "connected"
    assert spawned == [f"deal_intake_connected_import:{intake_id}"]

    async with factory() as session:
        intake = await session.get(DealIntakeRow, intake_id)
        event = await session.scalar(select(DealIntakeEventRow).where(
            DealIntakeEventRow.intake_id == intake_id,
            DealIntakeEventRow.event_type == "connected_import_started",
        ))
        assert intake.status == "processing"
        assert event.payload["source_provider"] == "google_drive"
        assert event.payload["selected_count"] == 1
        assert event.payload["resource_ids"] == ["seller-data-room"]
        assert event.payload["requested_by_user_id"] == "test-user-123"


@pytest.mark.asyncio
async def test_interrupted_connected_import_becomes_retryable(test_client) -> None:
    from cyrenza.cre.connected_intake import recover_interrupted_connected_intakes
    from cyrenza.cre.deal_intake import append_intake_event
    from cyrenza.models import DealIntakeEventRow, DealIntakeRow

    factory = _session_factory_from(test_client)
    conversation_id = "interrupted-intake-conversation"
    await _add_assistant_conversation(factory, conversation_id)
    stale_at = datetime.now(UTC) - timedelta(hours=2)
    async with factory() as session:
        intake = DealIntakeRow(
            id="interrupted-connected-intake",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            conversation_id=conversation_id,
            status="processing",
            evidence_mode="connected",
            idempotency_key="interrupted-intake-001",
            created_by_user_id="test-user-123",
            created_at=stale_at,
            updated_at=stale_at,
        )
        session.add(intake)
        await session.flush()
        await append_intake_event(
            session,
            intake=intake,
            event_type="connected_import_started",
            payload={
                "idempotency_key": "drive-selection-interrupted-001",
                "connector_id": "connected-drive-1",
                "resource_ids": ["seller-data-room"],
            },
        )
        # A crash can happen after one or more item-progress events. Recovery
        # must key off the unmatched start, not require it to be the latest.
        await append_intake_event(
            session,
            intake=intake,
            event_type="connected_item_imported",
            payload={
                "idempotency_key": "drive-selection-interrupted-001",
                "vault_file_id": "partially-imported-file",
            },
        )
        intake.updated_at = stale_at
        await session.commit()

        recovered = await recover_interrupted_connected_intakes(
            session,
            stale_before=datetime.now(UTC) - timedelta(hours=1),
        )
        assert recovered == 1

        await session.refresh(intake)
        assert intake.status == "draft"
        assert intake.processing_errors[-1]["operation"] == "connected_import"
        event = await session.scalar(select(DealIntakeEventRow).where(
            DealIntakeEventRow.intake_id == intake.id,
            DealIntakeEventRow.event_type == "connected_import_interrupted",
        ))
        assert event.payload["retryable"] is True
        assert event.payload["idempotency_key"] == "drive-selection-interrupted-001"


@pytest.mark.asyncio
async def test_deal_intake_derives_compact_cre_proposal_from_primary_evidence(
    test_client, monkeypatch,
) -> None:
    """Prepare fills reviewable identity facts; the browser need not invent them."""
    from cyrenza.models import VaultFileRow

    async def _read_identity_source(**_kwargs):
        return {
            "text": (
                "Property: Atlantic Quarter\n"
                "Retail investment opportunity\n"
                "Asking price: ZAR 480 million\n"
                "Gross leasable area: 84,200 sqm\n"
            ),
            "quality": {},
            "tables": [],
        }

    monkeypatch.setattr(
        "cyrenza.vault.reader.read_file_with_quality",
        _read_identity_source,
    )
    factory = _session_factory_from(test_client)
    conversation_id = "derived-proposal-conversation"
    await _add_assistant_conversation(factory, conversation_id)
    async with factory() as session:
        session.add(VaultFileRow(
            id="intake-proposal-om",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            filename="Atlantic Quarter OM.pdf",
            document_type="pdf",
            size_bytes=100,
            storage_path="test/atlantic-quarter-om.pdf",
            content_hash="d" * 64,
            status="ready",
            owner_id="test-user-123",
        ))
        await session.commit()

    created = await test_client.post(
        "/v1/deal-intakes",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "conversation_id": conversation_id,
            "idempotency_key": "derived-proposal-evidence-001",
        },
    )
    intake_id = created.json()["intake"]["intake_id"]
    attached = await test_client.post(
        f"/v1/deal-intakes/{intake_id}/files",
        headers=auth_headers(),
        json={"vault_file_id": "intake-proposal-om"},
    )
    assert attached.status_code == 201, attached.text

    prepared = await test_client.post(
        f"/v1/deal-intakes/{intake_id}/prepare",
        headers=auth_headers(),
        json={"proposal": {}},
    )
    assert prepared.status_code == 200, prepared.text
    payload = prepared.json()["intake"]
    assert payload["status"] == "ready_for_confirmation"
    assert payload["proposal"]["name"] == "Atlantic Quarter Acquisition"
    assert payload["proposal"]["deal_type"] == "acquisition"
    assert payload["proposal"]["target_price"] == "480000000"
    assert payload["proposal"]["currency"] == "ZAR"
    assert payload["proposal"]["property"] == {
        "name": "Atlantic Quarter",
        "asset_class": "retail",
        "property_code": None,
        "status": None,
        "address_line_1": None,
        "address_line_2": None,
        "city": None,
        "region": None,
        "postal_code": None,
        "country_code": None,
        "gross_leasable_area": "84200",
        "area_unit": "sqm",
        "currency": "ZAR",
        "metadata": {},
    }
    assert payload["document_summary"]["missing_expected_evidence"] == [
        "rent_roll", "operating_statement",
    ]


@pytest.mark.asyncio
async def test_deal_intake_reuses_unambiguous_existing_property(
    test_client,
) -> None:
    from cyrenza.models import PropertyRow

    factory = _session_factory_from(test_client)
    conversation_id = "existing-property-conversation"
    await _add_assistant_conversation(factory, conversation_id)
    async with factory() as session:
        session.add(PropertyRow(
            id="existing-atlantic-quarter",
            tenant_id="test-tenant-456",
            workspace_id="test-ws-001",
            property_code="AQ-001",
            name="Atlantic Quarter",
            asset_class="retail",
            city="Cape Town",
            country_code="ZA",
            currency="ZAR",
            created_by_user_id="test-user-123",
        ))
        await session.commit()

    created = await test_client.post(
        "/v1/deal-intakes",
        headers=auth_headers(),
        json={
            "workspace_id": "test-ws-001",
            "conversation_id": conversation_id,
            "idempotency_key": "existing-property-reuse-001",
        },
    )
    intake_id = created.json()["intake"]["intake_id"]
    prepared = await test_client.post(
        f"/v1/deal-intakes/{intake_id}/prepare",
        headers=auth_headers(),
        json={
            "proposal": {
                "name": "Atlantic Quarter Refinance",
                "deal_type": "refinance",
                "currency": "ZAR",
                "property": {
                    "name": "Atlantic Quarter",
                    "asset_class": "retail",
                    "property_code": "AQ-001",
                },
            },
        },
    )
    assert prepared.status_code == 200, prepared.text
    assert (
        prepared.json()["intake"]["proposal"]["property_id"]
        == "existing-atlantic-quarter"
    )


@pytest.mark.asyncio
async def test_same_named_properties_and_deals_receive_distinct_vault_folders(
    test_client, monkeypatch,
) -> None:
    from cyrenza.models import DealIntakeRow, VaultFolderRow

    monkeypatch.setattr(
        "cyrenza.routers.cre_intake.schedule_deal_document_ingestion",
        lambda *_args, **_kwargs: None,
    )
    deal_ids: list[str] = []
    property_ids: list[str] = []
    factory = _session_factory_from(test_client)
    for sequence in (1, 2):
        conversation_id = f"same-name-conversation-{sequence}"
        await _add_assistant_conversation(factory, conversation_id)
        created = await test_client.post(
            "/v1/deal-intakes",
            headers=auth_headers(),
            json={
                "workspace_id": "test-ws-001",
                "conversation_id": conversation_id,
                "idempotency_key": f"same-name-folder-{sequence:03d}",
            },
        )
        intake_id = created.json()["intake"]["intake_id"]
        prepared = await test_client.post(
            f"/v1/deal-intakes/{intake_id}/prepare",
            headers=auth_headers(),
            json={
                "proposal": {
                    "name": "Common Acquisition",
                    "deal_type": "acquisition",
                    "currency": "ZAR",
                    "property": {
                        "name": "Common Property",
                        "asset_class": "retail",
                    },
                },
            },
        )
        assert prepared.status_code == 200, prepared.text
        if sequence == 2:
            assert prepared.json()["intake"]["proposal"]["duplicate_candidates"]
            prepared = await test_client.post(
                f"/v1/deal-intakes/{intake_id}/prepare",
                headers=auth_headers(),
                json={"proposal": {"duplicate_resolution": "create_new"}},
            )
            assert prepared.status_code == 200, prepared.text
        confirmation_body = await _confirmation_body(
            factory,
            intake_id=intake_id,
            conversation_id=conversation_id,
            action_id=f"same-name-action-{sequence}",
        )
        confirmed = await test_client.post(
            f"/v1/deal-intakes/{intake_id}/confirm",
            headers=auth_headers(),
            json=confirmation_body,
        )
        assert confirmed.status_code == 200, confirmed.text
        deal_ids.append(confirmed.json()["deal_id"])
        property_ids.append(confirmed.json()["property_id"])

    async with factory() as session:
        property_folders = list((await session.scalars(select(VaultFolderRow).where(
            VaultFolderRow.entity_type == "property",
            VaultFolderRow.entity_id.in_(property_ids),
        ))).all())
        deal_folders = list((await session.scalars(select(VaultFolderRow).where(
            VaultFolderRow.entity_type == "deal",
            VaultFolderRow.entity_id.in_(deal_ids),
        ))).all())
        assert len(property_folders) == 2
        assert len(deal_folders) == 2
        assert len({row.id for row in property_folders}) == 2
        assert len({row.id for row in deal_folders}) == 2
        assert any(" · " in row.name for row in property_folders)
        assert await session.scalar(
            select(func.count()).select_from(DealIntakeRow).where(
                DealIntakeRow.status == "confirmed",
            )
        ) >= 2
