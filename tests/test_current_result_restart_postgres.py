"""Existing process-kill journeys also run on the fully migrated context schema.

Reuse the existing assignment proof; do not migrate public or change shared role
settings. An asyncpg DSN carries this generated schema into the real child process.
Provider decisions remain controlled, not actual-model recovery acceptance.
"""
import os
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from cyrenza.db import TenantWorkerSession, _current_tenant_id
from tests.test_lender_assignment_restart_postgres import test_complete_lender_assignment_restart as complete_restart
from tests.test_native_context_postgres import native_database  # noqa: F401

pytestmark = [pytest.mark.asyncio, pytest.mark.real_db]


@pytest_asyncio.fixture
async def current_restart_database(native_database):  # noqa: F811
    target = make_url(os.environ['CYRENZA_WORKER_TEST_DB_URL'])
    dsn = target.set(drivername='postgresql', query={'search_path': native_database.schema + ',pg_catalog'})
    scoped = target.update_query_dict({'dsn': dsn.render_as_string(hide_password=False)})
    scoped_url = scoped.render_as_string(hide_password=False)
    engine = create_async_engine(scoped_url, pool_pre_ping=True)
    factory = async_sessionmaker(engine, class_=TenantWorkerSession, expire_on_commit=False)
    tenant = 'stream-' + uuid.uuid4().hex[:16]
    token = _current_tenant_id.set(tenant)
    try:
        async with native_database.owner_engine.begin() as db:
            await db.execute(text("INSERT INTO tenants(id,name,slug,plan,is_active,settings) "
                "VALUES(:id,:id,:id,'enterprise',true,'{}')"), {'id': tenant})
        async with engine.connect() as db:
            assert await db.scalar(text('SELECT current_schema()')) == native_database.schema
            assert not await db.scalar(text('SELECT rolbypassrls FROM pg_roles WHERE rolname=current_user'))
        yield factory, native_database.owner_engine, tenant, scoped_url
    finally:
        _current_tenant_id.reset(token)
        await engine.dispose()


@pytest.mark.parametrize('boundary', ['after_calculations', 'revised_calculations'])
async def test_current_context_preserves_existing_complete_assignment_restart(
    current_restart_database, mock_redis, monkeypatch, tmp_path, boundary,
):
    await complete_restart(current_restart_database, mock_redis, monkeypatch, tmp_path, boundary)
