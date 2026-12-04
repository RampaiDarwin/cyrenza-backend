"""Deal sharing on the real baseline with a non-bypass tenant worker role."""

import asyncio

import pytest
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker

from cyrenza.auth.middleware import AuthContext
from cyrenza.db import clear_current_tenant, set_current_tenant
from cyrenza.models import (
    Base,
    DealDocumentRow,
    DealRow,
    DealShareRow,
    UserRow,
    VaultFileRow,
    WorkspaceMemberRow,
    WorkspaceRow,
)
from cyrenza.routers.deal_sharing import DealShareRequest, DealShareSelection, revoke_deal_share, share_deal
from cyrenza.security.deal_access import require_deal_access
from cyrenza.security.deal_sharing import file_share_confirmation
from cyrenza.vault.acl import authorized_vault_file, authorized_vault_files
from tests.test_stream_execution_postgres import isolated_stream_database  # noqa: F401

pytestmark = pytest.mark.real_db


@pytest.fixture
async def shared_postgres_matter(isolated_stream_database):  # noqa: F811 - imported pytest fixture
    factory, admin, tenant, _ = isolated_stream_database
    owner, reader, own_space, read_space, deal_id, file_id = [
        f"{prefix}-{tenant}" for prefix in ("o", "r", "ow", "rw", "d", "f")
    ]
    async with async_sessionmaker(admin, expire_on_commit=False)() as db:
        db.add_all(
            [
                UserRow(id=uid, tenant_id=tenant, email=f"{uid}@example.test", role="user", status="active")
                for uid in (owner, reader)
            ]
        )
        await db.flush()
        db.add_all(
            [
                WorkspaceRow(id=wid, tenant_id=tenant, owner_id=uid, name="Private", slug=wid, is_personal=True)
                for wid, uid in ((own_space, owner), (read_space, reader))
            ]
        )
        await db.flush()
        db.add(
            DealRow(
                id=deal_id,
                tenant_id=tenant,
                workspace_id=own_space,
                name="Controlled sharing",
                deal_type="refinance",
                currency="USD",
                created_by_user_id=owner,
            )
        )
        db.add(
            VaultFileRow(
                id=file_id,
                tenant_id=tenant,
                workspace_id=own_space,
                owner_id=owner,
                filename="proposal.txt",
                document_type="txt",
                storage_path="controlled-test-only",
                size_bytes=20,
                status="ready",
                security_status="clean",
                content_hash="controlled-evidence",
            )
        )
        await db.flush()
        db.add(
            DealDocumentRow(
                tenant_id=tenant,
                workspace_id=own_space,
                deal_id=deal_id,
                vault_file_id=file_id,
                document_kind="lender_term_sheet",
            )
        )
        await db.commit()
    async with factory() as db:
        source = await db.get(VaultFileRow, file_id)
        request = DealShareRequest(
            user_id=reader,
            files=[DealShareSelection(file_id=file_id, basis=file_share_confirmation(source))],
            expected_version=0,
        )
    try:
        yield (
            factory,
            tenant,
            AuthContext(tenant_id=tenant, user_id=owner),
            AuthContext(tenant_id=tenant, user_id=reader),
            own_space,
            deal_id,
            file_id,
            request,
        )
    finally:
        # Only this test's random tenant is removed; no schema or role changes.
        async with admin.begin() as db:
            await db.execute(text("SET LOCAL session_replication_role = replica"))
            for table in reversed(Base.metadata.sorted_tables):
                if "tenant_id" in table.c:
                    await db.execute(table.delete().where(table.c.tenant_id == tenant))


@pytest.mark.asyncio
async def test_same_deal_grant_is_concurrent_versioned_and_revocable(shared_postgres_matter):
    factory, tenant, owner, reader, own_space, deal_id, file_id, request = shared_postgres_matter

    async def grant():
        async with factory() as db:
            try:
                result = await share_deal(deal_id, request, owner, db)
                return result["version"]
            except HTTPException as exc:
                return exc.status_code

    assert sorted(await asyncio.gather(grant(), grant())) == [1, 409]
    async with factory() as db:
        assert await require_deal_access(deal_id=deal_id, auth=reader, session=db, allow_shared_read=True)
        assert await authorized_vault_file(tenant_id=tenant, user_id=reader.user_id, file_id=file_id, db=db)
        assert not await authorized_vault_files(tenant_id=tenant, workspace_id=own_space, user_id=reader.user_id, db=db)
        assert not (
            await db.scalars(select(WorkspaceMemberRow).where(WorkspaceMemberRow.user_id == reader.user_id))
        ).all()
        with pytest.raises(HTTPException):
            await require_deal_access(deal_id=deal_id, auth=reader, session=db)
        with pytest.raises(HTTPException):
            await require_deal_access(
                deal_id=deal_id, auth=reader, session=db, allow_shared_read=True, min_role="editor"
            )
    async with factory() as db:
        await revoke_deal_share(deal_id, reader.user_id, owner, db)
    async with factory() as db:
        assert not await authorized_vault_file(tenant_id=tenant, user_id=reader.user_id, file_id=file_id, db=db)
        with pytest.raises(HTTPException):
            await require_deal_access(deal_id=deal_id, auth=reader, session=db, allow_shared_read=True)


@pytest.mark.asyncio
async def test_source_change_during_confirmation_does_not_expand_grant(shared_postgres_matter):
    factory, tenant, owner, reader, _, deal_id, file_id, request = shared_postgres_matter
    async with factory() as writer:
        source = await writer.get(VaultFileRow, file_id)
        source.version += 1
        source.content_hash = "replacement"
        await writer.flush()

        async def grant():
            async with factory() as db:
                with pytest.raises(HTTPException) as exc:
                    await share_deal(deal_id, request, owner, db)
                assert exc.value.status_code == 409

        task = asyncio.create_task(grant())
        try:
            # Ensure the grant cannot finish while the changed source is locked.
            done, _ = await asyncio.wait({task}, timeout=0.15)
            assert not done
            await writer.commit()
            await asyncio.wait_for(task, timeout=10)
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
    async with factory() as db:
        assert not (await db.scalars(select(DealShareRow))).all()
        assert not await authorized_vault_file(tenant_id=tenant, user_id=reader.user_id, file_id=file_id, db=db)


@pytest.mark.asyncio
async def test_grants_obey_forced_rls_not_only_application_filters(shared_postgres_matter):
    factory, tenant, owner, _, _, deal_id, _, request = shared_postgres_matter
    async with factory() as db:
        await share_deal(deal_id, request, owner, db)
        role = (await db.execute(text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user"))).one()
        assert role == (False, False)
        assert (
            await db.execute(
                text("SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid='deal_shares'::regclass")
            )
        ).one() == (True, True)
    try:
        set_current_tenant("unrelated-test-firm")
        async with factory() as db:
            assert not (await db.scalars(select(DealShareRow))).all()
            with pytest.raises(DBAPIError):
                await db.execute(
                    text(
                        "INSERT INTO deal_shares (id, tenant_id, deal_id, user_id, granted_by_user_id, evidence) VALUES ('denied-share', :tenant, :deal, :user, :owner, '[]')"
                    ),
                    {"tenant": tenant, "deal": deal_id, "user": request.user_id, "owner": owner.user_id},
                )
                await db.commit()
        clear_current_tenant()
        with pytest.raises(ValueError, match="requires a tenant"):
            async with factory() as db:
                await db.scalars(select(DealShareRow))
    finally:
        set_current_tenant(tenant)
