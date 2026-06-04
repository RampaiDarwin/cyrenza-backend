"""Phase 7 vault remediation — Tranche 3 test suite.

Covers the 10 Tranche 3 fixes (M7 retry backoff + DLQ, M8 atomic
reindex, M9 soft-delete filter, M10 workspace cascade stub, M11
folder case normalisation, M12 parent chunk source validation, L1
async exception handler, L2 immutable audit entries, L3 export format
doc, L4 error-message consistency).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza import models as _models  # noqa: F401 — ORM mapper config

# ---------------------------------------------------------------------------
# M7 — retry backoff + DLQ + admin endpoints
# ---------------------------------------------------------------------------


class TestM7RetryBackoff:
    def test_backoff_doubles_until_clamp(self):
        from cyrenza.vault.ingestion_task import _compute_next_retry_at

        now = datetime.now(timezone.utc)
        d0 = (_compute_next_retry_at(0) - now).total_seconds()
        d3 = (_compute_next_retry_at(3) - now).total_seconds()
        d10 = (_compute_next_retry_at(10) - now).total_seconds()

        # retry_count=0 → 60s, retry_count=3 → 480s, retry_count=10 → clamped 3600s
        assert 58 <= d0 <= 62
        assert 478 <= d3 <= 482
        # Clamped at _BACKOFF_MAX_SECONDS (3600)
        assert 3598 <= d10 <= 3602

    @pytest.mark.asyncio
    async def test_dlq_lists_dead_letter_rows_for_tenant(self, db_session):
        from cyrenza.app_deps import AuthContext
        from cyrenza.models import PendingIngestionRow
        from cyrenza.routers.admin import list_ingestion_dlq

        db_session.add_all([
            PendingIngestionRow(
                file_id="f1", tenant_id="t1", workspace_id="ws1",
                storage_path="x", filename="a.pdf",
                document_type="pdf", status="dead_letter",
                last_error="boom",
            ),
            PendingIngestionRow(
                file_id="f2", tenant_id="t1", workspace_id="ws1",
                storage_path="y", filename="b.pdf",
                document_type="pdf", status="completed",  # not a DLQ row
            ),
            PendingIngestionRow(
                file_id="f3", tenant_id="t2", workspace_id="ws2",
                storage_path="z", filename="c.pdf",
                document_type="pdf", status="dead_letter",  # other tenant
            ),
        ])
        await db_session.commit()

        auth = AuthContext(user_id="admin-1", tenant_id="t1", role="admin")
        result = await list_ingestion_dlq(auth=auth, session=db_session)
        assert result["count"] == 1
        assert result["items"][0]["filename"] == "a.pdf"
        assert result["items"][0]["last_error"] == "boom"

    @pytest.mark.asyncio
    async def test_dlq_requires_admin(self, db_session):
        from fastapi import HTTPException

        from cyrenza.app_deps import AuthContext
        from cyrenza.routers.admin import list_ingestion_dlq

        auth = AuthContext(user_id="u1", tenant_id="t1", role="member")
        with pytest.raises(HTTPException) as exc:
            await list_ingestion_dlq(auth=auth, session=db_session)
        assert exc.value.status_code == 403

    @pytest.mark.asyncio
    async def test_retry_resets_dead_letter_row(self, db_session):
        from cyrenza.app_deps import AuthContext
        from cyrenza.models import PendingIngestionRow
        from cyrenza.routers.admin import retry_ingestion

        db_session.add(PendingIngestionRow(
            id="pi-retry", file_id="fx", tenant_id="t1",
            workspace_id="ws1", storage_path="x", filename="stuck.pdf",
            document_type="pdf", status="dead_letter",
            attempts=3, retry_count=2,
            last_error="nothing ever works",
        ))
        await db_session.commit()

        auth = AuthContext(user_id="admin-1", tenant_id="t1", role="admin")
        # Patch the source module (the endpoint imports inside its body).
        with patch(
            "cyrenza.vault.ingestion_task.ingest_vault_file",
            AsyncMock(return_value=None),
        ):
            result = await retry_ingestion(
                pending_id="pi-retry", auth=auth, session=db_session,
            )
        assert result["status"] == "pending"

        row = await db_session.get(PendingIngestionRow, "pi-retry")
        assert row.status == "pending"
        assert row.attempts == 0
        assert row.retry_count == 0
        assert row.last_error is None
        assert row.next_retry_at is None

    @pytest.mark.asyncio
    async def test_retry_rejects_non_dead_letter(self, db_session):
        from fastapi import HTTPException

        from cyrenza.app_deps import AuthContext
        from cyrenza.models import PendingIngestionRow
        from cyrenza.routers.admin import retry_ingestion

        db_session.add(PendingIngestionRow(
            id="pi-running", file_id="fx", tenant_id="t1",
            workspace_id="ws1", storage_path="x", filename="s.pdf",
            document_type="pdf", status="processing",
        ))
        await db_session.commit()

        auth = AuthContext(user_id="admin-1", tenant_id="t1", role="admin")
        with pytest.raises(HTTPException) as exc:
            await retry_ingestion(
                pending_id="pi-running", auth=auth, session=db_session,
            )
        assert exc.value.status_code == 409


# ---------------------------------------------------------------------------
# L1 — async exception handler
# ---------------------------------------------------------------------------


class TestL1AsyncExceptionHandler:
    def test_ingest_wraps_inner_in_try_except(self):
        from pathlib import Path
        src = Path("cyrenza/vault/ingestion_task.py").read_text()
        # The public entrypoint delegates to the inner body wrapped in
        # a try/except so uncaught bugs surface to DLQ + logs.
        assert "_ingest_vault_file_inner" in src
        assert "ingestion_task_unhandled_exception" in src
        # Old version cleanup is wrapped too.
        assert "vault_old_version_cleanup_unhandled" in src


# ---------------------------------------------------------------------------
# M8 + M9 — atomic reindex with soft-delete filter
# ---------------------------------------------------------------------------


class TestM8AtomicReindex:
    def test_reindex_commits_per_file(self):
        from pathlib import Path
        src = Path("cyrenza/rag/reindex.py").read_text()
        # Per-file commit + rollback-on-exception.
        assert "await db.commit()" in src
        assert "await db.rollback()" in src
        assert "Phase 7 M8" in src

    def test_reindex_excludes_soft_deleted(self):
        from pathlib import Path
        src = Path("cyrenza/rag/reindex.py").read_text()
        assert "VaultFileRow.deleted_at.is_(None)" in src
        assert "Phase 7 M9" in src

    def test_reindex_excludes_non_ready_status(self):
        from pathlib import Path
        src = Path("cyrenza/rag/reindex.py").read_text()
        assert "VaultFileRow.status == \"ready\"" in src


# ---------------------------------------------------------------------------
# M10 — workspace cascade stub
# ---------------------------------------------------------------------------


class TestM10WorkspaceCascade:
    @pytest.mark.asyncio
    async def test_assert_empty_raises_when_files_present(self, db_session):
        from cyrenza.models import VaultFileRow
        from cyrenza.workspaces.cascade import (
            WorkspaceNotEmpty,
            assert_workspace_empty_of_vault,
        )

        db_session.add(VaultFileRow(
            id="f-live", tenant_id="t1", workspace_id="ws-populated",
            filename="x.pdf", document_type="pdf", size_bytes=1,
            storage_path="x", owner_id="u1", status="ready",
        ))
        await db_session.commit()

        with pytest.raises(WorkspaceNotEmpty) as exc:
            await assert_workspace_empty_of_vault(db_session, "ws-populated")
        assert exc.value.vault_file_count == 1

    @pytest.mark.asyncio
    async def test_assert_empty_noop_when_no_files(self, db_session):
        from cyrenza.workspaces.cascade import assert_workspace_empty_of_vault
        # No rows for this workspace at all.
        await assert_workspace_empty_of_vault(db_session, "ws-empty")

    @pytest.mark.asyncio
    async def test_assert_empty_ignores_soft_deleted(self, db_session):
        from cyrenza.models import VaultFileRow
        from cyrenza.workspaces.cascade import assert_workspace_empty_of_vault

        db_session.add(VaultFileRow(
            id="f-gone", tenant_id="t1", workspace_id="ws-trashed",
            filename="x.pdf", document_type="pdf", size_bytes=1,
            storage_path="x", owner_id="u1", status="ready",
            deleted_at=datetime.now(timezone.utc),
        ))
        await db_session.commit()
        # Soft-deleted rows don't block a workspace deletion.
        await assert_workspace_empty_of_vault(db_session, "ws-trashed")

    @pytest.mark.asyncio
    async def test_cascade_soft_deletes_files(self, db_session):
        from cyrenza.models import VaultFileRow
        from cyrenza.workspaces.cascade import cascade_delete_vault_for_workspace

        db_session.add_all([
            VaultFileRow(
                id=f"f-{i}", tenant_id="t1", workspace_id="ws-doomed",
                filename=f"{i}.pdf", document_type="pdf", size_bytes=1,
                storage_path=f"x{i}", owner_id="u1", status="ready",
            )
            for i in range(3)
        ])
        await db_session.commit()

        count = await cascade_delete_vault_for_workspace(
            db_session, "ws-doomed", deleted_by="admin-1",
        )
        assert count == 3

        # All three are now soft-deleted.
        from sqlalchemy import select
        stmt = select(VaultFileRow).where(
            VaultFileRow.workspace_id == "ws-doomed",
            VaultFileRow.deleted_at.isnot(None),
        )
        rows = list((await db_session.execute(stmt)).scalars().all())
        assert len(rows) == 3
        assert all(r.deleted_by == "admin-1" for r in rows)


# ---------------------------------------------------------------------------
# M11 — folder case normalisation
# ---------------------------------------------------------------------------


class TestM11FolderNormalisation:
    """Tranche 4 deprecated the path-normalisation + deterministic-hash
    machinery. The case-insensitive uniqueness behaviour those helpers
    enforced is now a constraint at the helper layer (``folders.create_folder``)
    and is covered by ``tests/test_vault_folders.py::test_duplicate_name_case_insensitive``.
    The stub below documents the migration path; the tests survive in
    name only so the section number remains stable in PR review.
    """

    def test_helpers_replaced_by_first_class_folder_model(self):
        # The functions that lived here are gone in Tranche 4.
        import cyrenza.vault.resolver as r
        assert not hasattr(r, "normalise_folder_path")
        assert not hasattr(r, "_deterministic_folder_id")


# ---------------------------------------------------------------------------
# M12 — parent chunk source validation
# ---------------------------------------------------------------------------


class TestM12ParentChunkSourceValidation:
    def test_fetch_by_chunk_ids_accepts_whitelist(self):
        from inspect import signature

        from cyrenza.rag.vector_store import VectorStore
        params = signature(VectorStore._fetch_by_chunk_ids).parameters
        assert "source_id_whitelist" in params

    def test_caller_builds_whitelist_from_children(self):
        from pathlib import Path
        src = Path("cyrenza/rag/vector_store.py").read_text()
        # The search-with-parent-expansion path builds the whitelist
        # from the children it found.
        assert "source_id_whitelist" in src
        assert "source_id_whitelist.add" in src


# ---------------------------------------------------------------------------
# L2 — immutable audit entries
# ---------------------------------------------------------------------------


class TestL2ImmutableAudit:
    @pytest.mark.asyncio
    async def test_log_security_event_writes_immutable_flag(self, db_session):
        from sqlalchemy import select

        from cyrenza.models import ActivityLogRow
        from cyrenza.security.audit import log_security_event

        await log_security_event(
            event_type="account.purged",
            tenant_id="t1", actor_id="system",
            resource_type="user", resource_id="u1",
            details={"note": "test"},
            db=db_session,
            immutable=True,
        )
        # flush happens inside; commit here so the select sees the row.
        await db_session.commit()

        stmt = select(ActivityLogRow).where(
            ActivityLogRow.action == "account.purged",
        )
        rows = list((await db_session.execute(stmt)).scalars().all())
        assert len(rows) == 1
        assert rows[0].immutable is True

    @pytest.mark.asyncio
    async def test_log_security_event_default_is_mutable(self, db_session):
        from sqlalchemy import select

        from cyrenza.models import ActivityLogRow
        from cyrenza.security.audit import log_security_event

        await log_security_event(
            event_type="file.uploaded",
            tenant_id="t1", actor_id="u1",
            resource_type="vault_file", resource_id="f1",
            db=db_session,
        )
        await db_session.commit()
        stmt = select(ActivityLogRow).where(
            ActivityLogRow.action == "file.uploaded",
        )
        rows = list((await db_session.execute(stmt)).scalars().all())
        assert len(rows) == 1
        assert rows[0].immutable is False

    def test_purge_writes_immutable_account_purged(self):
        from pathlib import Path
        src = Path("cyrenza/security/data_purge.py").read_text()
        # The purge-complete log entry is immutable.
        assert "immutable=True" in src


# ---------------------------------------------------------------------------
# L3 — export format doc
# ---------------------------------------------------------------------------


class TestL3ExportFormatDoc:
    def test_markdown_doc_exists(self):
        from pathlib import Path
        assert Path("docs/vault/export_format_v1.md").is_file()

    def test_json_schema_exists_and_is_valid_json(self):
        import json
        from pathlib import Path
        schema_path = Path("docs/vault/export_format_v1.schema.json")
        assert schema_path.is_file()
        schema = json.loads(schema_path.read_text())
        assert schema["$schema"].startswith("https://json-schema.org/")
        assert "definitions" in schema
        assert "manifest" in schema["definitions"]

    def test_export_metadata_points_at_spec(self):
        from pathlib import Path
        src = Path("cyrenza/security/data_export.py").read_text()
        assert "format_spec_url" in src


# ---------------------------------------------------------------------------
# L4 — error-message consistency
# ---------------------------------------------------------------------------


class TestL4ErrorMessageConsistency:
    def test_download_403_messages_identical(self):
        from pathlib import Path
        src = Path("cyrenza/routers/vault.py").read_text()
        # Both 403 branches of download_vault_file now emit the SAME
        # message so non-owners can't distinguish "this file exists"
        # from "this file doesn't exist" via the response copy.
        assert src.count('"You do not have access to this file"') >= 2
        # The old copy is gone.
        assert "This file is confidential" not in src


# ---------------------------------------------------------------------------
# Cross-cutting — Tranche 3 wiring guards
# ---------------------------------------------------------------------------


class TestTranche3Wiring:
    def test_dlq_retry_endpoints_registered(self):
        from cyrenza.routers.admin import list_ingestion_dlq, retry_ingestion
        assert callable(list_ingestion_dlq)
        assert callable(retry_ingestion)

    def test_workspaces_package_exports_cascade(self):
        from cyrenza.workspaces.cascade import (
            WorkspaceNotEmpty,
            assert_workspace_empty_of_vault,
            cascade_delete_vault_for_workspace,
            count_live_vault_files,
        )
        assert issubclass(WorkspaceNotEmpty, RuntimeError)

    def test_activity_log_immutable_column_present(self):
        from cyrenza.models import ActivityLogRow
        # Column descriptor carries the Boolean type; raw attribute
        # check is enough to pin the schema.
        assert "immutable" in ActivityLogRow.__table__.columns.keys()

    def test_pending_ingestion_retry_columns_present(self):
        from cyrenza.models import PendingIngestionRow
        cols = PendingIngestionRow.__table__.columns.keys()
        assert "retry_count" in cols
        assert "next_retry_at" in cols
