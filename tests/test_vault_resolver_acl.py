"""PR2.B1 — vault resolver applies ACL.

Pre-fix, ``resolve_folder_to_file_ids`` returned every file ID in a
folder regardless of the caller's role / ``access_level`` /
``allowed_users``. Downstream tools (vault_analyze_folder,
vault_analyze_corpus, vault_search, fanout, hybrid_search scope) then
processed those IDs into artifacts that exposed confidential and
restricted content. The fix wires :func:`apply_vault_acl` into the
resolver and makes ``auth`` a required keyword argument.

This file exercises the SQL + Python ACL paths end-to-end:
  * Workspace-default file → all roles see it.
  * Confidential file → only owner sees it; member doesn't; admin
    bypasses (always sees).
  * Restricted file → owner + ``allowed_users`` see it; others don't;
    admin bypasses.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

# Import models at module level so they register with ``Base.metadata``
# before the per-test fixture runs ``create_all``. Importing them
# inside the test functions runs after schema creation → the tables
# never exist for that test.
from cyrenza.models import VaultFileRow, VaultFolderRow  # noqa: E402,F401
from cyrenza.vault.resolver import resolve_folder_to_file_ids  # noqa: E402,F401


@dataclass
class _AuthLike:
    """Duck-typed AuthContext slice the resolver passes to apply_vault_acl."""
    user_id: str
    tenant_id: str
    workspace_id: str
    role: str = "member"


@pytest_asyncio.fixture
async def isolated_db(tmp_path):
    """Per-test SQLite-on-disk session.

    In-memory SQLite databases are per-connection, which makes them
    fragile when SQLAlchemy's pool hands out a fresh connection for
    each statement (we hit ``no such table: vault_files`` on some
    orderings even with ``StaticPool``). A tmp-file SQLite gives a
    real shared backing store; the file is auto-cleaned by pytest's
    ``tmp_path`` fixture.
    """
    from cyrenza.db import Base

    db_path = tmp_path / "vault_acl_test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        yield session
    await engine.dispose()


@pytest.mark.asyncio
async def test_resolver_hides_confidential_from_non_owner(isolated_db):
    """Non-owner sees workspace-default; doesn't see confidential.
    Owner sees both. Admin bypasses ACL and sees both.
    """

    tenant_id = "test-tenant-456"
    workspace_id = "ws-2"
    folder_id = str(uuid.uuid4())
    isolated_db.add(VaultFolderRow(
        id=folder_id, tenant_id=tenant_id, workspace_id=workspace_id,
        name="m", path="/m", parent_id=None, owner_id="alice",
    ))
    public_id = str(uuid.uuid4())
    isolated_db.add(VaultFileRow(
        id=public_id, tenant_id=tenant_id, workspace_id=workspace_id,
        folder_id=folder_id, owner_id="alice", filename="public.pdf",
        access_level="workspace", status="ready", is_latest=True,
        document_type="pdf", size_bytes=100, storage_path="test/public.pdf",
    ))
    confidential_id = str(uuid.uuid4())
    isolated_db.add(VaultFileRow(
        id=confidential_id, tenant_id=tenant_id, workspace_id=workspace_id,
        folder_id=folder_id, owner_id="alice", filename="confidential.pdf",
        access_level="confidential", status="ready", is_latest=True,
        document_type="pdf", size_bytes=100, storage_path="test/confidential.pdf",
    ))
    await isolated_db.commit()

    # Non-owner member: sees workspace-default, NOT confidential.
    bob = _AuthLike(user_id="bob", tenant_id=tenant_id,
                    workspace_id=workspace_id, role="member")
    ids = await resolve_folder_to_file_ids(
        [folder_id], tenant_id, workspace_id, isolated_db, auth=bob,
    )
    assert public_id in ids
    assert confidential_id not in ids

    # Owner: sees both.
    alice = _AuthLike(user_id="alice", tenant_id=tenant_id,
                      workspace_id=workspace_id, role="member")
    ids = await resolve_folder_to_file_ids(
        [folder_id], tenant_id, workspace_id, isolated_db, auth=alice,
    )
    assert public_id in ids
    assert confidential_id in ids

    # Admin: bypass — sees both.
    admin = _AuthLike(user_id="admin1", tenant_id=tenant_id,
                      workspace_id=workspace_id, role="admin")
    ids = await resolve_folder_to_file_ids(
        [folder_id], tenant_id, workspace_id, isolated_db, auth=admin,
    )
    assert public_id in ids
    assert confidential_id in ids


@pytest.mark.asyncio
async def test_resolver_restricted_file_respects_allowed_users(isolated_db):

    tenant_id = "test-tenant-456"
    workspace_id = "ws-3"
    folder_id = str(uuid.uuid4())
    isolated_db.add(VaultFolderRow(
        id=folder_id, tenant_id=tenant_id, workspace_id=workspace_id,
        name="r", path="/r", parent_id=None, owner_id="alice",
    ))
    restricted_id = str(uuid.uuid4())
    isolated_db.add(VaultFileRow(
        id=restricted_id, tenant_id=tenant_id, workspace_id=workspace_id,
        folder_id=folder_id, owner_id="alice", filename="restricted.pdf",
        access_level="restricted", allowed_users=["carol"],
        status="ready", is_latest=True,
        document_type="pdf", size_bytes=100, storage_path="test/restricted.pdf",
    ))
    await isolated_db.commit()

    # Bob (not in allowed_users): hidden.
    bob = _AuthLike(user_id="bob", tenant_id=tenant_id,
                    workspace_id=workspace_id, role="member")
    ids = await resolve_folder_to_file_ids(
        [folder_id], tenant_id, workspace_id, isolated_db, auth=bob,
    )
    assert restricted_id not in ids

    # Carol (in allowed_users): visible.
    carol = _AuthLike(user_id="carol", tenant_id=tenant_id,
                      workspace_id=workspace_id, role="member")
    ids = await resolve_folder_to_file_ids(
        [folder_id], tenant_id, workspace_id, isolated_db, auth=carol,
    )
    assert restricted_id in ids

    # Owner Alice: visible.
    alice = _AuthLike(user_id="alice", tenant_id=tenant_id,
                      workspace_id=workspace_id, role="member")
    ids = await resolve_folder_to_file_ids(
        [folder_id], tenant_id, workspace_id, isolated_db, auth=alice,
    )
    assert restricted_id in ids


@pytest.mark.asyncio
async def test_resolver_limit_is_applied_after_restricted_acl(isolated_db):
    """Inaccessible restricted rows must not consume the caller's limit."""
    from datetime import UTC, datetime, timedelta

    tenant_id = "test-tenant-456"
    workspace_id = "ws-acl-pagination"
    folder_id = str(uuid.uuid4())
    now = datetime.now(UTC)
    isolated_db.add(VaultFolderRow(
        id=folder_id,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        name="diligence",
        path="/diligence",
        parent_id=None,
        owner_id="alice",
    ))
    for index in range(10):
        isolated_db.add(VaultFileRow(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            folder_id=folder_id,
            owner_id="alice",
            filename=f"restricted-{index}.pdf",
            access_level="restricted",
            allowed_users=[],
            status="ready",
            is_latest=True,
            document_type="pdf",
            size_bytes=100,
            storage_path=f"test/restricted-{index}.pdf",
            created_at=now - timedelta(seconds=index),
        ))
    visible_ids = [str(uuid.uuid4()), str(uuid.uuid4())]
    for index, file_id in enumerate(visible_ids):
        isolated_db.add(VaultFileRow(
            id=file_id,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            folder_id=folder_id,
            owner_id="bob",
            filename=f"visible-{index}.pdf",
            access_level="workspace",
            status="ready",
            is_latest=True,
            document_type="pdf",
            size_bytes=100,
            storage_path=f"test/visible-{index}.pdf",
            created_at=now - timedelta(seconds=100 + index),
        ))
    await isolated_db.commit()

    bob = _AuthLike(
        user_id="bob",
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        role="member",
    )
    ids = await resolve_folder_to_file_ids(
        [folder_id],
        tenant_id,
        workspace_id,
        isolated_db,
        auth=bob,
        max_files=2,
    )
    assert ids == visible_ids
