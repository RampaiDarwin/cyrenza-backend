"""Native context schema and RLS against an empty, isolated PostgreSQL schema.

Only the explicitly named disposable test database is accepted. Its public
schema and migration revision are never changed. Every case applies the real
Alembic chain into a randomly named schema, then exercises the existing
non-bypass worker role. No provider, Office client or model is involved.
"""

from __future__ import annotations

import asyncio
import os
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
import pytest_asyncio
from alembic.config import Config
from alembic.runtime.environment import EnvironmentContext
from alembic.script import ScriptDirectory
from sqlalchemy import delete, inspect, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from alembic import context
from cyrenza.db import TenantWorkerSession, _current_tenant_id
from cyrenza.models import (
    ChatRequest,
    ConversationRow,
    NativeContextReference,
    NativeContextRow,
    NativeEditRow,
    TenantRow,
    UserRow,
    VaultFileRow,
    WorkspaceRow,
)

pytestmark = [pytest.mark.asyncio, pytest.mark.real_db]
_ROOT = Path(__file__).resolve().parent.parent
_CONTEXT_TABLES = ("assistant_native_contexts", "assistant_native_edits")


def _apply_chain(connection, schema: str) -> str:
    config = Config(str(_ROOT / "alembic.ini"))
    script = ScriptDirectory.from_config(config)

    def upgrades(revisions, _migration_context):
        return script._upgrade_revs("head", revisions)

    # This runs Alembic's real revision functions and version maintenance,
    # not metadata.create_all or a copied approximation of the migration.
    with EnvironmentContext(config, script, fn=upgrades):
        context.configure(connection=connection, version_table_schema=schema)
        context.run_migrations()
    return script.get_current_head()


@pytest_asyncio.fixture
async def native_database():
    """Blank real migration schema, scoped owner/worker factories, safe cleanup."""
    admin_url = os.environ.get("CYRENZA_TEST_DB_URL", "").strip()
    worker_url = os.environ.get("CYRENZA_WORKER_TEST_DB_URL", "").strip()
    if not admin_url or not worker_url:
        pytest.skip("Explicit disposable administrator and worker database URLs are required")
    admin_target, worker_target = make_url(admin_url), make_url(worker_url)
    if (
        not admin_target.drivername.startswith("postgresql")
        or not worker_target.drivername.startswith("postgresql")
        or "test" not in (admin_target.database or "")
        or (admin_target.host, admin_target.port, admin_target.database)
        != (worker_target.host, worker_target.port, worker_target.database)
    ):
        pytest.fail("Native schema proof requires two roles on the same explicitly named test database")
    schema = "native_proof_" + uuid.uuid4().hex
    scoped_connect_args = {"server_settings": {"search_path": f'"{schema}",pg_catalog'}}
    owner_engine = create_async_engine(admin_url, pool_pre_ping=True, connect_args=scoped_connect_args)
    worker_engine = None
    token = _current_tenant_id.set(None)
    created = False
    try:
        async with owner_engine.begin() as connection:
            # Preserve evidence that an unrelated public schema did not move.
            public_revision = await connection.scalar(text(
                "SELECT to_regclass('public.alembic_version')::text"
            ))
            public_before = await connection.scalar(text(
                "SELECT version_num FROM public.alembic_version"
            )) if public_revision else None
            await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
            created = True
            await connection.execute(text(f'SET LOCAL search_path TO "{schema}", pg_catalog'))
            assert await connection.scalar(text(
                "SELECT count(*) FROM information_schema.tables WHERE table_schema=:schema"
            ), {"schema": schema}) == 0
            head = await connection.run_sync(lambda sync: _apply_chain(sync, schema))
            assert await connection.scalar(text("SELECT version_num FROM alembic_version")) == head
            # Grant only this fixture's new objects to the pre-existing worker;
            # never create/alter roles or public-schema privileges.
            role = worker_target.username
            assert role and role.replace("_", "").isalnum()
            await connection.execute(text(f'GRANT USAGE ON SCHEMA "{schema}" TO "{role}"'))
            await connection.execute(text(
                f'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA "{schema}" TO "{role}"'
            ))
        worker_engine = create_async_engine(worker_url, pool_pre_ping=True,
            connect_args=scoped_connect_args)
        factory = async_sessionmaker(worker_engine, class_=TenantWorkerSession, expire_on_commit=False)
        async with worker_engine.connect() as worker:
            role_row = (await worker.execute(text(
                "SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user"
            ))).one()
            assert not role_row.rolsuper and not role_row.rolbypassrls
        yield SimpleNamespace(factory=factory, owner_engine=owner_engine, worker_engine=worker_engine,
            administrator=async_sessionmaker(owner_engine, expire_on_commit=False), schema=schema)
        async with owner_engine.connect() as observer:
            public_after = await observer.scalar(text(
                "SELECT version_num FROM public.alembic_version"
            )) if public_revision else None
            assert public_after == public_before
    finally:
        _current_tenant_id.reset(token)
        if worker_engine is not None:
            await worker_engine.dispose()
        if created:
            # The generated schema is the exact validated target. No public
            # tables, ordinary accounts, evidence or stored objects are touched.
            async with owner_engine.begin() as clean:
                await clean.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        await owner_engine.dispose()


@pytest_asyncio.fixture
async def native_postgres(native_database):
    """The schema proof's two independent firms, layered over the blank DB."""
    async with native_database.owner_engine.begin() as connection:
        for tenant in ("native-firm-a", "native-firm-b"):
            await connection.execute(TenantRow.__table__.insert().values(id=tenant, name=tenant, slug=tenant))
            for suffix in ("owner", "colleague"):
                await connection.execute(UserRow.__table__.insert().values(
                    id=f"{tenant}-{suffix}", tenant_id=tenant,
                    email=f"{suffix}@{tenant}.example", status="active", role="user",
                ))
            await connection.execute(WorkspaceRow.__table__.insert().values(
                id=f"{tenant}-account", tenant_id=tenant, owner_id=f"{tenant}-owner",
                name="Private", slug=f"{tenant}-account", is_personal=True,
            ))
            await connection.execute(ConversationRow.__table__.insert().values(
                id=f"{tenant}-conversation", tenant_id=tenant,
                workspace_id=f"{tenant}-account", user_id=f"{tenant}-owner",
            ))
            await connection.execute(VaultFileRow.__table__.insert().values(
                id=f"{tenant}-capture", tenant_id=tenant,
                workspace_id=f"{tenant}-account", owner_id=f"{tenant}-owner",
                filename="Observed range.txt", document_type="txt", size_bytes=10,
                storage_path="controlled-not-an-object", status="ready",
            ))
            await connection.execute(NativeContextRow.__table__.insert().values(**_context_values(tenant)))
            await connection.execute(NativeEditRow.__table__.insert().values(**_edit_values(tenant)))
    yield native_database


def _context_values(tenant: str, **changes):
    return {
        "id": f"{tenant}-context", "tenant_id": tenant,
        "workspace_id": f"{tenant}-account", "owner_id": f"{tenant}-owner",
        "conversation_id": f"{tenant}-conversation", "host": "excel",
        "object_key_hash": "a" * 64, "target_id": "Budget!A1:C4",
        "current_capture_file_id": f"{tenant}-capture", "content_hash": "b" * 64,
        "revision": 1, "metadata": {}, **changes,
    }


def _edit_values(tenant: str, **changes):
    return {
        "id": f"{tenant}-edit", "tenant_id": tenant,
        "context_id": f"{tenant}-context", "owner_id": f"{tenant}-owner",
        "idempotency_key": "c" * 64, "base_revision": 1,
        "base_capture_file_id": f"{tenant}-capture", "result_basis": {},
        "operation": {"kind": "replace_cells", "values": [[115000]]},
        "after_hash": "d" * 64, **changes,
    }


async def test_full_migration_chain_creates_native_columns_indexes_and_forced_rls(native_postgres):
    async with native_postgres.owner_engine.connect() as connection:
        for model in (NativeContextRow, NativeEditRow):
            def inspect_columns(sync, model=model):
                return {column["name"] for column in inspect(sync).get_columns(
                    model.__tablename__, schema=native_postgres.schema)}

            actual = await connection.run_sync(inspect_columns)
            assert actual == {column.name for column in model.__table__.columns}
            policies = (await connection.execute(text(
                "SELECT c.relrowsecurity,c.relforcerowsecurity,p.polcmd::text AS polcmd,"
                "pg_get_expr(p.polqual,p.polrelid) AS polqual,"
                "pg_get_expr(p.polwithcheck,p.polrelid) AS polwithcheck "
                "FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                "JOIN pg_policy p ON p.polrelid=c.oid WHERE n.nspname=:schema AND c.relname=:table"
            ), {"schema": native_postgres.schema, "table": model.__tablename__})).all()
            assert len(policies) == 1
            assert policies[0].relrowsecurity and policies[0].relforcerowsecurity
            assert policies[0].polcmd == "*"
            assert "app.current_tenant_id" in policies[0].polqual
            assert "app.current_tenant_id" in policies[0].polwithcheck


@pytest.mark.parametrize("model", [NativeContextRow, NativeEditRow])
async def test_native_worker_without_tenant_sees_no_work(native_postgres, model):
    _current_tenant_id.set(None)
    with pytest.raises(ValueError, match="requires a tenant"):
        native_postgres.factory()
    # Bypass the application session guard intentionally: the actual DB
    # predicate must independently hide every tenant when no scope is bound.
    async with native_postgres.worker_engine.connect() as worker:
        assert list((await worker.scalars(select(model))).all()) == []


@pytest.mark.parametrize("model", [NativeContextRow, NativeEditRow])
async def test_native_rls_hides_other_firm_and_fences_writes(native_postgres, model):
    _current_tenant_id.set("native-firm-a")
    foreign_id = f"native-firm-b-{'context' if model is NativeContextRow else 'edit'}"
    async with native_postgres.factory() as worker:
        rows = list((await worker.scalars(select(model))).all())
        assert len(rows) == 1 and rows[0].tenant_id == "native-firm-a"
        assert await worker.get(model, foreign_id) is None
        values = {"revision": 99} if model is NativeContextRow else {"status": "applied"}
        assert (await worker.execute(update(model).where(model.id == foreign_id).values(**values))).rowcount == 0
        assert (await worker.execute(delete(model).where(model.id == foreign_id))).rowcount == 0
        await worker.commit()
        # WITH CHECK rejects writes naming another tenant even though all
        # referenced foreign IDs actually exist in that other tenant.
        values = _context_values("native-firm-b", id=str(uuid.uuid4()), target_id="Other!A1") \
            if model is NativeContextRow else _edit_values("native-firm-b", id=str(uuid.uuid4()), idempotency_key="e" * 64)
        with pytest.raises(DBAPIError, match="row-level security"):
            await worker.execute(model.__table__.insert().values(**values))
        await worker.rollback()


@pytest.mark.parametrize("mismatch", ["owner", "tenant"])
async def test_edit_scope_cannot_point_to_another_owner_or_tenant_context(native_postgres, mismatch):
    # A privileged connection bypasses RLS, proving the composite FK rather
    # than mistaking an RLS failure for relational consistency.
    async with native_postgres.owner_engine.connect() as writer:
        await writer.execute(text(f'SET search_path TO "{native_postgres.schema}", pg_catalog'))
        values = _edit_values("native-firm-a", id=str(uuid.uuid4()), idempotency_key="e" * 64)
        values.update({"owner_id": "native-firm-a-colleague"} if mismatch == "owner"
            else {"tenant_id": "native-firm-b"})
        with pytest.raises(IntegrityError, match="fk_native_edit_context_scope"):
            await writer.execute(NativeEditRow.__table__.insert().values(**values))
        await writer.rollback()


@pytest.mark.parametrize("constraint", ["target", "idempotency", "capture_restrict", "context_restrict"])
async def test_native_unique_receipts_and_referenced_history_are_preserved(native_postgres, constraint):
    _current_tenant_id.set("native-firm-a")
    async with native_postgres.factory() as worker:
        if constraint == "target":
            statement = NativeContextRow.__table__.insert().values(**_context_values("native-firm-a", id=str(uuid.uuid4())))
            expected = "uq_native_context_target"
        elif constraint == "idempotency":
            statement = NativeEditRow.__table__.insert().values(**_edit_values("native-firm-a", id=str(uuid.uuid4())))
            expected = "uq_native_edit_idempotency"
        elif constraint == "capture_restrict":
            statement = delete(VaultFileRow).where(VaultFileRow.id == "native-firm-a-capture")
            expected = "foreign key constraint"
        else:
            statement = delete(NativeContextRow).where(NativeContextRow.id == "native-firm-a-context")
            expected = "fk_native_edit_context_scope"
        with pytest.raises(IntegrityError, match=expected):
            await worker.execute(statement)
        await worker.rollback()
        assert await worker.get(NativeContextRow, "native-firm-a-context") is not None
        assert await worker.get(NativeEditRow, "native-firm-a-edit") is not None


async def test_reversed_native_references_keep_one_pg_lock_order_and_deduplicate(native_postgres, monkeypatch):
    """Actual context/permission/row locks; only external identity is controlled.

    The second admission attempts its first lock while the first admission
    holds that row. Reversed caller order must not create an A->B/B->A cycle.
    This is not Graph, Microsoft SSO or Office-host acceptance.
    """
    from fastapi import HTTPException

    from cyrenza.assistant import native
    from cyrenza.auth.middleware import AuthContext
    from cyrenza.connectors.email.channel import MailboxIdentity

    tenant = "native-firm-a"
    _current_tenant_id.set(tenant)
    actor = AuthContext(tenant_id=tenant, user_id=f"{tenant}-owner", email=f"owner@{tenant}.example")
    identity = MailboxIdentity(account_id="controlled-ms-account", address=actor.email)
    object_id, connector = "controlled-workbook", "controlled-ms-connector"
    first_id, second_id = f"{tenant}-context", f"{tenant}-context-second"
    pin = {"identity": {"connector_id": connector, "account_id": identity.account_id, "address": identity.address}}
    object_hash = native._object_hash("excel", object_id, identity)
    async with native_postgres.administrator() as seed:
        capture = await seed.get(VaultFileRow, f"{tenant}-capture")
        capture.security_status, capture.is_indexed = "clean", True
        first = await seed.get(NativeContextRow, first_id)
        first.object_key_hash, first.metadata_ = object_hash, pin
        seed.add(NativeContextRow(**{
            **{key: value for key, value in _context_values(tenant,
                id=second_id, object_key_hash=object_hash, target_id="Budget!E1:G4").items()
                if key != "metadata"}, "metadata_": pin}))
        await seed.commit()

    async def controlled_identity(**_kwargs):
        return actor, identity

    monkeypatch.setattr(native, "resolve_office_actor", controlled_identity)
    first_locked, second_attempted = asyncio.Event(), asyncio.Event()
    original_context = native._context
    order = {"native-first": [], "native-second": []}

    async def observed_context(session, **kwargs):
        task = asyncio.current_task()
        name = task.get_name()
        visits = order[name]
        visits.append(kwargs["identifier"])
        if name == "native-second" and len(visits) == 1:
            await first_locked.wait()
            second_attempted.set()
        result = await original_context(session, **kwargs)
        if name == "native-first" and len(visits) == 1:
            first_locked.set()
            await second_attempted.wait()
            # Yield to the actual second PG connection before acquiring the
            # next row; without ordering it would already hold the other row.
            await asyncio.sleep(0.05)
        return result

    monkeypatch.setattr(native, "_context", observed_context)
    first = NativeContextReference(context_id=first_id, connector_id=connector,
        object_id=object_id, target_id="Budget!A1:C4", expected_revision=1)
    second = first.model_copy(update={"context_id": second_id, "target_id": "Budget!E1:G4"})

    async def admit(references):
        async with native_postgres.factory() as worker:
            await worker.execute(text("SET LOCAL statement_timeout='5s'"))
            result = await native.resolve_native_inputs(body=ChatRequest(message="Reconcile current work",
                workspace_id=f"{tenant}-account", conversation_id=f"{tenant}-conversation",
                native_contexts=references), auth=actor, session=worker)
            await worker.commit()
            return result.vault_file_ids

    # Test-owned tasks are always cancelled and joined on a failed assertion.
    tasks = [asyncio.create_task(admit([first, second]), name="native-first"),
        asyncio.create_task(admit([second, first]), name="native-second")]
    try:
        results = await asyncio.wait_for(asyncio.gather(*tasks), 8)
        assert results == [[f"{tenant}-capture"], [f"{tenant}-capture"]]
        assert order == {"native-first": [first_id, second_id], "native-second": [first_id, second_id]}
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    monkeypatch.setattr(native, "_context", original_context)
    assert await admit([first, first, second]) == [f"{tenant}-capture"]
    with pytest.raises(HTTPException) as conflict:
        await admit([first, first.model_copy(update={"expected_revision": 2})])
    assert conflict.value.status_code == 422
