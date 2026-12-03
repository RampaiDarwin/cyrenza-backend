"""Real PostgreSQL mail receipt/connection ownership; no live provider calls.

The existing explicitly named disposable database is mandatory. Its actual
platform role owns company transport records, not client conversations. Only
provider pages and customer admission are controlled; advisory locks, durable
rows, concurrent transactions and process/connection death are real.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import sys
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import event, func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cyrenza.assistant import mail_notifications as delivery
from cyrenza.assistant.mailbox import load_company_mailbox
from cyrenza.config import get_settings
from cyrenza.connectors.email.channel import MailChannel
from cyrenza.db import Base, _current_tenant_id
from cyrenza.models import (
    ConnectorConfigRow,
    ConnectorSyncLogRow,
    ConversationRow,
    MessageRow,
    TenantRow,
    UserRow,
    VaultFileRow,
    WorkspaceRow,
)
from cyrenza.pipeline.stream_execution import StreamOwnershipLostError, owned_stream_session
from cyrenza.security.database_roles import PLATFORM_ROLE, PLATFORM_TABLE_PRIVILEGES
from tests.test_stream_execution_postgres import isolated_stream_database  # noqa: F401

pytestmark = [pytest.mark.asyncio, pytest.mark.real_db]
SECRET = "controlled-notification-client-state-not-a-real-secret"


@pytest.fixture(params=["gmail", "outlook"])
async def pg_transport(isolated_stream_database, monkeypatch, request):  # noqa: F811
    worker_factory, admin_engine, tenant, _ = isolated_stream_database
    # The standard real_db job migrates an empty database without bootstrapping
    # the packaged runtime roles. SET ROLE needs the platform identity even
    # there. Keep it loginless in that disposable cluster.
    async with admin_engine.begin() as provision:
        await provision.execute(text("""
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'cyrenza_platform') THEN
                    CREATE ROLE cyrenza_platform NOLOGIN NOSUPERUSER NOBYPASSRLS;
                END IF;
            END;
            $$
        """))
    provider = request.param
    client_tenant = f"mail-client-{uuid.uuid4().hex[:16]}"
    operator, account, connector = (str(uuid.uuid4()) for _ in range(3))
    address = "assistant@controlled.cyrenza.example"
    settings = get_settings()
    for key, value in {
        "email_channel_enabled": True,
        "assistant_mailbox_connector_id": connector,
        "assistant_mailbox_address": address,
        "assistant_mail_notification_base_url": "https://approved.cyrenza.example",
        "assistant_mail_google_topic": "projects/controlled/topics/assistant",
        "assistant_mail_google_subscription": "projects/controlled/subscriptions/assistant",
        "assistant_mail_google_push_audience": "https://approved.cyrenza.example/v1/email/notifications/gmail",
        "assistant_mail_google_push_service_account": "push@controlled.iam.gserviceaccount.com",
    }.items():
        monkeypatch.setattr(settings, key, value)
    state = {"status": "active", "subscription_id": "controlled-subscription", "cursor": "100",
        "expires_at": (datetime.now(UTC) + timedelta(days=2)).isoformat(),
        "renew_at": (datetime.now(UTC) + timedelta(hours=20)).isoformat(),
        "started_at": datetime.now(UTC).isoformat()}
    administrator = async_sessionmaker(admin_engine, expire_on_commit=False)
    async with administrator() as seed:
        workforce = await seed.get(TenantRow, tenant)
        workforce.settings = {"identity_boundary": "platform_workforce"}
        seed.add(UserRow(id=operator, tenant_id=tenant, email=f"operator-{tenant}@cyrenza.example",
            status="active", email_verified=True, role="owner"))
        await seed.flush()
        seed.add(WorkspaceRow(id=account, tenant_id=tenant, owner_id=operator,
            name="Private operational account", slug=account, is_personal=True))
        await seed.flush()
        seed.add(ConnectorConfigRow(id=connector, tenant_id=tenant, workspace_id=account,
            created_by=operator, connector_type=provider, config={"assistant_service_mailbox": True,
                "assistant_mailbox_address": address, "assistant_mailbox_account_id": "controlled-provider-account",
                "assistant_instructions_enabled": True, "assistant_requester_delivery_enabled": True,
                "assistant_notifications": state}))
        await seed.commit()

    # The older disposable database predates the platform grant bootstrap.
    # Apply only the current canonical platform contract, remembering exactly
    # which privileges this fixture added so teardown restores its prior ACLs.
    undo_grants = []
    async with admin_engine.begin() as provision:
        if not await provision.scalar(text("SELECT has_schema_privilege(:role, 'public', 'USAGE')"), {"role": PLATFORM_ROLE}):
            await provision.execute(text(f"GRANT USAGE ON SCHEMA public TO {PLATFORM_ROLE}"))
            undo_grants.append(f"REVOKE USAGE ON SCHEMA public FROM {PLATFORM_ROLE}")
        for table, privileges in PLATFORM_TABLE_PRIVILEGES.items():
            for privilege in privileges:
                granted = await provision.scalar(text("SELECT has_table_privilege(:role, :table, :privilege)"),
                    {"role": PLATFORM_ROLE, "table": f"public.{table}", "privilege": privilege})
                if not granted:
                    await provision.execute(text(f"GRANT {privilege} ON TABLE public.{table} TO {PLATFORM_ROLE}"))
                    undo_grants.append(f"REVOKE {privilege} ON TABLE public.{table} FROM {PLATFORM_ROLE}")

    # Exercise the real existing platform DB role without altering roles,
    # grants, schema or the normal application database configuration.
    platform_engine = create_async_engine(admin_engine.url, pool_pre_ping=True)

    @event.listens_for(platform_engine.sync_engine, "connect")
    def platform_role(connection, _record):
        cursor = connection.cursor()
        cursor.execute("SET ROLE cyrenza_platform")
        cursor.close()
        connection.commit()

    factory = async_sessionmaker(platform_engine, expire_on_commit=False)
    monkeypatch.setattr(MailChannel, "identity", AsyncMock(return_value=SimpleNamespace(
        account_id="controlled-provider-account", address=address)))
    monkeypatch.setattr("cyrenza.connectors.runtime_credentials.get_decrypted_credentials",
        AsyncMock(return_value={"assistant_notification_secret": SECRET}))
    admitted = AsyncMock(return_value={"state": "accepted", "instruction_id": "controlled-client-instruction"})
    monkeypatch.setattr(delivery, "receive_company_message", admitted)
    google = {"subscription": settings.assistant_mail_google_subscription, "message": {
        "messageId": "controlled-push", "data": base64.b64encode(json.dumps({
            "emailAddress": address, "historyId": "102"}).encode()).decode()}}
    outlook = {"value": [{"subscriptionId": "controlled-subscription", "clientState": SECRET,
        "changeType": "created", "resourceData": {"@odata.type": "#Microsoft.Graph.Message", "id": "inbound-one"}}]}

    async def accept():
        if provider == "gmail":
            await delivery.accept_google_notification(google, session_factory=factory)
        else:
            await delivery.accept_outlook_notification(outlook, session_factory=factory)

    async def drain():
        return await delivery.drain_mail_notifications(platform_factory=factory,
            customer_factory=worker_factory, identity_factory=factory,
            registry=object(), redis_factory=lambda: None)

    try:
        async with factory() as db:
            assert await db.scalar(text("SELECT current_user")) == "cyrenza_platform"
            assert await db.get(ConnectorConfigRow, connector) is not None
        yield SimpleNamespace(factory=factory, administrator=administrator, admin_engine=admin_engine,
            worker_factory=worker_factory, tenant=tenant, client_tenant=client_tenant, connector=connector,
            account=account, operator=operator, address=address, provider=provider, state=state,
            admitted=admitted, accept=accept, drain=drain)
    finally:
        await platform_engine.dispose()
        # Only our random fixtures in the guarded disposable database. Replica
        # mode is transaction-local for immutable historical test records.
        async with admin_engine.begin() as clean:
            await clean.execute(text("SET LOCAL session_replication_role = replica"))
            for table in reversed(Base.metadata.sorted_tables):
                if "tenant_id" in table.c:
                    await clean.execute(table.delete().where(table.c.tenant_id.in_([tenant, client_tenant])))
            await clean.execute(TenantRow.__table__.delete().where(TenantRow.id == client_tenant))
        async with admin_engine.begin() as restore:
            for statement in reversed(undo_grants):
                await restore.execute(text(statement))


async def _saved_state(case):
    async with case.factory() as db:
        return (await db.get(ConnectorConfigRow, case.connector)).config["assistant_notifications"]


def _page(case, *, with_message=True, cursor="102"):
    if case.provider == "gmail":
        return {"historyId": cursor, "history": [{"messagesAdded": [{"message": {"id": "inbound-one"}}]}]
            if with_message else []}
    return {"value": [{"id": "inbound-one"}] if with_message else [],
        "@odata.deltaLink": delivery.GRAPH + "/me/mailFolders/inbox/messages/delta?$deltatoken=" + cursor}


async def test_concurrent_notifications_commit_one_company_receipt(pg_transport):
    case = pg_transport
    await asyncio.wait_for(asyncio.gather(*(case.accept() for _ in range(8))), 20)
    async with case.factory() as db:
        receipts = (await db.scalars(select(ConnectorSyncLogRow).where(
            ConnectorSyncLogRow.connector_id == case.connector))).all()
        assert len(receipts) == 1 and receipts[0].status == "mail_pending"
        assert receipts[0].tenant_id == case.tenant
        assert set(receipts[0].metadata_) == {"trigger", "kind", "reference"}
        assert receipts[0].metadata_["reference"] == ("102" if case.provider == "gmail" else "inbound-one")
    case.admitted.assert_not_awaited()
    # Another client's worker cannot read the company receipt even if it
    # knows the exact connector ID; the platform role is not a client store.
    token = _current_tenant_id.set(case.client_tenant)
    try:
        async with case.worker_factory() as db:
            assert await db.scalar(select(func.count()).select_from(ConnectorSyncLogRow).where(
                ConnectorSyncLogRow.connector_id == case.connector)) == 0
    finally:
        _current_tenant_id.reset(token)


@pytest.mark.parametrize("action", ["renew", "deactivate"])
async def test_config_cannot_overwrite_an_active_drains_cursor(pg_transport, monkeypatch, action):
    case = pg_transport
    entered, release = asyncio.Event(), asyncio.Event()
    mutations = []

    async def provider(mail, method, url, **_kwargs):
        if method == "GET":
            entered.set()
            await release.wait()
            return _page(case)
        mutations.append((method, url))
        return ({"historyId": "999", "expiration": str(int((datetime.now(UTC) + timedelta(days=1)).timestamp() * 1000))}
            if case.provider == "gmail" else {"id": "controlled-subscription",
                "expirationDateTime": (datetime.now(UTC) + timedelta(days=2)).isoformat()})

    monkeypatch.setattr(delivery, "_provider", provider)
    drain_task = asyncio.create_task(case.drain())
    try:
        await asyncio.wait_for(entered.wait(), 10)
        # The production configure path must acquire exactly the actual
        # connection-owned transport lock already held by the drain. Neither
        # a mocked mutex nor a timer/stale lease establishes this exclusion.
        with pytest.raises(StreamOwnershipLostError):
            await delivery.configure_notifications(session_factory=case.factory,
                renew=action == "renew", deactivate=action == "deactivate")
        assert not mutations
        assert (await _saved_state(case))["status"] == "active"
    finally:
        release.set()
        await asyncio.wait_for(drain_task, 10)
    state = await _saved_state(case)
    assert (state["cursor"] == "102" if case.provider == "gmail" else state["delta_url"].endswith("=102"))
    assert case.admitted.await_count == 1
    await delivery.configure_notifications(session_factory=case.factory,
        renew=action == "renew", deactivate=action == "deactivate")
    final = await _saved_state(case)
    assert (final["cursor"] == "102" if case.provider == "gmail" else final["delta_url"].endswith("=102"))
    assert final["status"] == ("active" if action == "renew" else "disabled")
    assert len(mutations) == 1


async def test_company_transport_role_cannot_read_client_conversation_or_evidence(pg_transport):
    case = pg_transport
    user, account, conversation, message, source = (str(uuid.uuid4()) for _ in range(5))
    async with case.administrator() as seed:
        seed.add(TenantRow(id=case.client_tenant, name="Isolated client", slug=case.client_tenant))
        await seed.flush()
        seed.add(UserRow(id=user, tenant_id=case.client_tenant, email=f"client-{user}@example.test"))
        await seed.flush()
        seed.add(WorkspaceRow(id=account, tenant_id=case.client_tenant, owner_id=user,
            name="Client private account", slug=account, is_personal=True))
        await seed.flush()
        seed.add(ConversationRow(id=conversation, tenant_id=case.client_tenant, workspace_id=account, user_id=user))
        await seed.flush()
        seed.add(MessageRow(id=message, tenant_id=case.client_tenant, conversation_id=conversation,
            role="user", content="Private client evidence must not enter mail transport", sequence=1))
        seed.add(VaultFileRow(id=source, tenant_id=case.client_tenant, workspace_id=account, owner_id=user,
            filename="private-client.txt", document_type="txt", size_bytes=10, storage_path="controlled-not-a-real-file"))
        await seed.commit()
        assert await seed.get(MessageRow, message) is not None
    async with case.factory() as db:
        assert await db.scalar(text("SELECT current_user")) == "cyrenza_platform"
        # Existing platform grants intentionally omit client production tables.
        # Permission denied is stronger than relying on an application filter.
        with pytest.raises(DBAPIError, match="permission denied"):
            await db.scalar(select(MessageRow.content).where(MessageRow.id == message))
        await db.rollback()
        with pytest.raises(DBAPIError, match="permission denied"):
            await db.scalar(select(VaultFileRow.filename).where(VaultFileRow.id == source))


_COMMITTED_CHILD = r'''
import asyncio, json, os, sys
from sqlalchemy import event
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from cyrenza.assistant import mail_notifications as delivery
from cyrenza.assistant.mailbox import load_company_mailbox
from cyrenza.config import get_settings
from cyrenza.pipeline.stream_execution import owned_stream_session
async def main():
    args = json.loads(sys.argv[1])
    settings = get_settings()
    settings.email_channel_enabled = True
    settings.assistant_mailbox_connector_id = args['connector']
    settings.assistant_mailbox_address = args['address']
    engine = create_async_engine(os.environ['CYRENZA_TEST_DB_URL'])
    @event.listens_for(engine.sync_engine, 'connect')
    def set_role(connection, record):
        cursor = connection.cursor()
        cursor.execute('SET ROLE cyrenza_platform')
        cursor.close()
        connection.commit()
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async def provider(*unused, **ignored):
        return args['page']
    delivery._provider = provider
    async with owned_stream_session(factory=factory, tenant_id=args['tenant'],
            stream_id='mail-transport:' + args['connector']) as session:
        mail, identity, row = await load_company_mailbox(session, verify=False)
        await delivery._drain_changes(mail, identity, row)
        print('MAIL_PAGE_COMMITTED', flush=True)
        await asyncio.Event().wait()
asyncio.run(main())
'''


@pytest.mark.parametrize("death", ["process", "connection"])
async def test_committed_page_survives_owner_loss_and_same_receipt_is_recovered(pg_transport, monkeypatch, death):
    case = pg_transport
    monkeypatch.setattr(delivery, "_provider", AsyncMock(return_value=_page(case, with_message=False, cursor="103")))
    process = None
    context = None
    lost = None
    try:
        if death == "process":
            args = {"tenant": case.tenant, "connector": case.connector, "address": case.address, "page": _page(case)}
            process = await asyncio.create_subprocess_exec(sys.executable, "-c", _COMMITTED_CHILD, json.dumps(args),
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, env=dict(os.environ))
            assert process.stdout is not None
            transcript = []
            while True:
                line = await asyncio.wait_for(process.stdout.readline(), 15)
                transcript.append(line.decode(errors="replace"))
                assert line, "Child exited before durable receipt: " + "".join(transcript)
                if line.strip() == b"MAIL_PAGE_COMMITTED":
                    break
        else:
            context = owned_stream_session(factory=case.factory, tenant_id=case.tenant,
                stream_id=f"mail-transport:{case.connector}")
            lost = await context.__aenter__()
            mail, identity, row = await load_company_mailbox(lost, verify=False)
            # Use the real atomic cursor+receipt persistence before simulating
            # the lost connection, without an external provider request.
            monkeypatch.setattr(delivery, "_provider", AsyncMock(return_value=_page(case)))
            await delivery._drain_changes(mail, identity, row)
            monkeypatch.setattr(delivery, "_provider", AsyncMock(return_value=_page(case, with_message=False, cursor="103")))
        async with case.factory() as reader:
            receipt = await reader.scalar(select(ConnectorSyncLogRow).where(
                ConnectorSyncLogRow.connector_id == case.connector))
            assert receipt is not None and receipt.status == "mail_pending"
            receipt_id = receipt.id
        assert await case.drain() == 0  # A live owner cannot be reclaimed.
        case.admitted.assert_not_awaited()
        if process is not None:
            process.kill()
            await asyncio.wait_for(process.wait(), 5)
        else:
            pid = await lost.scalar(text("SELECT pg_backend_pid()"))
            async with case.admin_engine.begin() as administrator:
                assert await administrator.scalar(text("SELECT pg_terminate_backend(:pid)"), {"pid": pid})
            with pytest.raises(DBAPIError):
                await lost.execute(text("SELECT 1"))
            await lost.rollback()
        assert await case.drain() == 1
        assert await case.drain() == 0
        case.admitted.assert_awaited_once()
        assert case.admitted.call_args.kwargs["message_id"] == "inbound-one"
        async with case.factory() as reader:
            receipt = await reader.get(ConnectorSyncLogRow, receipt_id)
            assert receipt.status == "mail_completed" and receipt.metadata_["outcome"] == "accepted"
            assert await reader.scalar(select(func.count()).select_from(ConnectorSyncLogRow).where(
                ConnectorSyncLogRow.connector_id == case.connector)) == 1
        if lost is not None:
            with pytest.raises(StreamOwnershipLostError, match="lost"):
                await lost.execute(text("SELECT 1"))
    finally:
        if process is not None and process.returncode is None:
            process.kill()
            await process.wait()
        if context is not None:
            await context.__aexit__(None, None, None)
