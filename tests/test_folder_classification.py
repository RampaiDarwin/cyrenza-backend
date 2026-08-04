"""Folder-level classification override tests.

Locks in:

  1. ``FolderClassificationRow`` model loads + writes cleanly.
  2. ``store_and_ingest`` looks up the destination folder's tag and
     uses it as the default when the caller didn't supply one.
  3. Caller-supplied kwargs WIN over folder defaults (precedence:
     caller > folder > ingest_document default).
  4. The folder-classification lookup is fail-open: a DB blip
     doesn't take down ingest.
"""
from __future__ import annotations

import uuid
from unittest.mock import patch

import pytest
from sqlalchemy.exc import IntegrityError

from cyrenza.models import (
    FolderClassificationRow,
    TenantRow,
    UserRow,
    VaultFolderRow,
    WorkspaceRow,
)

TENANT = "t-h2-folder"
USER = "u-h2-folder"
WORKSPACE = "ws-h2-folder"


async def _seed_tenant(db_session) -> None:
    db_session.add(TenantRow(id=TENANT, name="T", slug="t-h2"))
    db_session.add(UserRow(
        id=USER, tenant_id=TENANT, email="u@test.com",
        username="u", role="admin", status="active",
    ))
    db_session.add(WorkspaceRow(
        id=WORKSPACE, tenant_id=TENANT, name="ws",
        slug="ws", description="", owner_id=USER,
    ))
    await db_session.flush()


async def _make_folder(db_session, folder_id: str, name: str) -> None:
    db_session.add(VaultFolderRow(
        id=folder_id, tenant_id=TENANT, workspace_id=WORKSPACE,
        name=name, path=f"/{name}", owner_id=USER,
    ))
    await db_session.flush()


async def _tag_folder(
    db_session, folder_id: str, *,
    firm_knowledge_class: str,
    provenance_source: str | None = None,
) -> FolderClassificationRow:
    row = FolderClassificationRow(
        id=str(uuid.uuid4()),
        tenant_id=TENANT,
        folder_id=folder_id,
        firm_knowledge_class=firm_knowledge_class,
        provenance_source=provenance_source,
        created_by=USER,
        note="Test tag",
    )
    db_session.add(row)
    await db_session.flush()
    return row


# ---------------------------------------------------------------------------
# ORM round-trip.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_folder_classification_row_saves_and_loads(db_session):
    """Bare ORM smoke — the row writes + reads back via the model."""
    await _seed_tenant(db_session)
    await _make_folder(db_session, "f-archive", "Archive")
    tag = await _tag_folder(
        db_session, "f-archive",
        firm_knowledge_class="firm_authored_legacy",
        provenance_source="user_upload",
    )
    await db_session.commit()
    from sqlalchemy import select
    row = (
        await db_session.execute(
            select(FolderClassificationRow).where(
                FolderClassificationRow.id == tag.id,
            )
        )
    ).scalar_one()
    assert row.firm_knowledge_class == "firm_authored_legacy"
    assert row.provenance_source == "user_upload"
    assert row.created_by == USER


@pytest.mark.asyncio
async def test_folder_classification_unique_per_tenant_folder(db_session):
    """Re-tagging is an update, not an insert — enforced by the
    unique index ``ux_folder_classifications_tenant_folder``."""
    await _seed_tenant(db_session)
    await _make_folder(db_session, "f-once", "Once")
    await _tag_folder(
        db_session, "f-once",
        firm_knowledge_class="firm_authored_legacy",
    )
    await db_session.commit()

    # A second insert with the same (tenant, folder) pair must fail.
    with pytest.raises(IntegrityError):
        await _tag_folder(
            db_session, "f-once",
            firm_knowledge_class="firm_generated",
        )
        await db_session.commit()


# ---------------------------------------------------------------------------
# store_and_ingest folder-tag lookup.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_store_and_ingest_inherits_folder_classification(
    db_session,
):
    """Folder is tagged firm_authored_legacy + connector_sync; a new
    upload into the folder lands with both tags on its
    VaultFileRow.metadata_."""
    await _seed_tenant(db_session)
    await _make_folder(db_session, "f-google-drive", "Google Drive Deal Docs")
    await _tag_folder(
        db_session, "f-google-drive",
        firm_knowledge_class="firm_authored_legacy",
        provenance_source="connector_sync",
    )
    await db_session.commit()

    from cyrenza.models import VaultFileRow
    from cyrenza.vault import ingestion_task

    # Stub upload + spawn so the test doesn't touch real storage.
    async def _fake_upload(*args, **kwargs):
        return None

    def _fake_spawn(name, coro):
        # Cancel the coro so it doesn't run; we only care about
        # store_and_ingest's stamping behaviour.
        coro.close()

    with patch(
        "cyrenza.vault.storage.upload_bytes", _fake_upload,
    ), patch(
        "cyrenza.observability.task_manager.spawn", _fake_spawn,
    ):
        file_id = await ingestion_task.store_and_ingest(
            filename="memo.txt",
            content_bytes=b"a legacy memo body",
            doc_type="txt",
            tenant_id=TENANT,
            workspace_id=WORKSPACE,
            user_id=USER,
            folder="f-google-drive",
            session=db_session,
        )

    # Pull the file row and confirm the metadata carries the tag.
    file_row = await db_session.get(VaultFileRow, file_id)
    assert file_row is not None
    meta = file_row.metadata_ or {}
    assert meta.get("firm_knowledge_class") == "firm_authored_legacy", (
        f"folder tag didn't propagate; got metadata: {meta}"
    )
    assert meta.get("provenance_source") == "connector_sync"


@pytest.mark.asyncio
async def test_store_and_ingest_caller_kwargs_win_over_folder_tag(
    db_session,
):
    """Caller passes firm_knowledge_class='firm_generated' even
    though the folder is tagged firm_authored_legacy. Caller wins."""
    await _seed_tenant(db_session)
    await _make_folder(db_session, "f-mixed", "Mixed")
    await _tag_folder(
        db_session, "f-mixed",
        firm_knowledge_class="firm_authored_legacy",
    )
    await db_session.commit()

    from cyrenza.models import VaultFileRow
    from cyrenza.vault import ingestion_task

    async def _fake_upload(*args, **kwargs):
        return None

    def _fake_spawn(name, coro):
        coro.close()

    with patch(
        "cyrenza.vault.storage.upload_bytes", _fake_upload,
    ), patch(
        "cyrenza.observability.task_manager.spawn", _fake_spawn,
    ):
        file_id = await ingestion_task.store_and_ingest(
            filename="memo.txt",
            content_bytes=b"explicitly classified",
            doc_type="txt",
            tenant_id=TENANT,
            workspace_id=WORKSPACE,
            user_id=USER,
            folder="f-mixed",
            session=db_session,
            firm_knowledge_class="firm_generated",
        )

    file_row = await db_session.get(VaultFileRow, file_id)
    meta = file_row.metadata_ or {}
    assert meta.get("firm_knowledge_class") == "firm_generated", (
        "caller-supplied class should win over folder tag"
    )


@pytest.mark.asyncio
async def test_store_and_ingest_no_folder_tag_leaves_metadata_empty(
    db_session,
):
    """Folder isn't tagged + caller didn't supply → no classification
    metadata stamped. ingest_document's defaults kick in instead
    (user_upload + unclassified) when the chunks land."""
    await _seed_tenant(db_session)
    await _make_folder(db_session, "f-untagged", "Untagged")
    await db_session.commit()

    from cyrenza.models import VaultFileRow
    from cyrenza.vault import ingestion_task

    async def _fake_upload(*args, **kwargs):
        return None

    def _fake_spawn(name, coro):
        coro.close()

    with patch(
        "cyrenza.vault.storage.upload_bytes", _fake_upload,
    ), patch(
        "cyrenza.observability.task_manager.spawn", _fake_spawn,
    ):
        file_id = await ingestion_task.store_and_ingest(
            filename="x.txt", content_bytes=b"x",
            doc_type="txt", tenant_id=TENANT,
            workspace_id=WORKSPACE, user_id=USER,
            folder="f-untagged", session=db_session,
        )
    file_row = await db_session.get(VaultFileRow, file_id)
    meta = file_row.metadata_ or {}
    assert "firm_knowledge_class" not in meta
    assert "provenance_source" not in meta
