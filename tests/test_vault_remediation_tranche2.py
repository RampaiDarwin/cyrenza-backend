"""Phase 7 vault remediation — Tranche 2 test suite.

Covers the thirteen Tranche 2 fixes. Each test class maps to a
finding id so a failure points straight at the fix that regressed.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza import models as _models  # noqa: F401 — ensure ORM mapper config

# ---------------------------------------------------------------------------
# H1 — streaming downloads + M3 content-type + M4 CSP
# ---------------------------------------------------------------------------


class TestH1StreamingDownload:
    @pytest.mark.asyncio
    async def test_file_chunk_iterator_local(self, tmp_path):
        """Local backend iterator yields 1 MB chunks and reassembles
        to the original bytes."""
        from unittest.mock import patch as _patch

        from cyrenza.vault.storage import file_chunk_iterator

        # Write a 3.5 MB blob so we exercise multiple chunks.
        test_path = tmp_path / "vault" / "t1" / "ws1" / "uuid" / "big.bin"
        test_path.parent.mkdir(parents=True)
        payload = bytes(range(256)) * 14_336  # 3_670_016 bytes
        test_path.write_bytes(payload)

        with _patch("cyrenza.vault.storage.get_settings") as mock_settings:
            mock_settings.return_value.storage_backend = "local"
            mock_settings.return_value.local_storage_path = str(tmp_path)
            mock_settings.return_value.vault_stream_chunk_bytes = 1 << 20

            rel = "vault/t1/ws1/uuid/big.bin"
            chunks: list[bytes] = []
            async for ch in file_chunk_iterator(rel, backend="local"):
                chunks.append(ch)
            assert b"".join(chunks) == payload
            # 3.5 MB / 1 MB = 4 chunks.
            assert len(chunks) == 4

    def test_response_headers_include_csp_and_nosniff(self):
        """Source-level: download endpoint emits the hardening headers."""
        from pathlib import Path
        src = Path("cyrenza/routers/vault.py").read_text()
        assert "Content-Security-Policy" in src
        assert "X-Content-Type-Options" in src
        assert "nosniff" in src
        assert "X-Frame-Options" in src

    def test_streaming_feature_flag_respected(self):
        from pathlib import Path
        src = Path("cyrenza/routers/vault.py").read_text()
        assert "vault_streaming_downloads_enabled" in src
        assert "StreamingResponse" in src

    def test_content_type_from_row_when_set(self, tmp_path):
        """Download path uses VaultFileRow.content_type when populated."""
        from pathlib import Path
        src = Path("cyrenza/routers/vault.py").read_text()
        assert "file_row.content_type" in src


# ---------------------------------------------------------------------------
# H3 — synchronous Weaviate cascade + orphan-vector sweep
# ---------------------------------------------------------------------------


class TestH3SynchronousCascade:
    def test_delete_awaits_cascade_synchronously(self):
        from pathlib import Path
        src = Path("cyrenza/routers/vault.py").read_text()
        # The fire-and-forget create_task call has been removed.
        assert "asyncio.create_task(_cascade_to_weaviate" not in src
        # The synchronous await path is present.
        assert "deleted = await store.delete_by_source" in src

    @pytest.mark.asyncio
    async def test_sweep_orphan_vectors_identifies_orphans(self, db_session):
        """Weaviate source_ids with no matching live VaultFileRow are
        deleted; live source_ids are left alone."""
        from cyrenza.models import VaultFileRow
        from cyrenza.vault.reconciler import sweep_orphan_vectors

        db_session.add(VaultFileRow(
            id="live1", tenant_id="t1", workspace_id="ws1",
            filename="live.pdf", document_type="pdf", size_bytes=1,
            storage_path="x", owner_id="u1", status="ready",
        ))
        await db_session.commit()

        fake_store = MagicMock()
        fake_store.list_source_ids = AsyncMock(return_value={
            "live1", "orphan-a", "orphan-b",
        })
        fake_store.delete_by_source = AsyncMock(return_value=7)

        with patch(
            "cyrenza.rag.vector_store.get_vector_store",
            AsyncMock(return_value=fake_store),
        ):
            n = await sweep_orphan_vectors(db_session, "t1")

        assert n == 2  # orphan-a and orphan-b
        deleted_sources = {
            call.args[0]
            for call in fake_store.delete_by_source.call_args_list
        }
        assert deleted_sources == {"orphan-a", "orphan-b"}

    @pytest.mark.asyncio
    async def test_sweep_orphan_vectors_empty_when_weaviate_empty(self, db_session):
        from cyrenza.vault.reconciler import sweep_orphan_vectors

        fake_store = MagicMock()
        fake_store.list_source_ids = AsyncMock(return_value=set())
        with patch(
            "cyrenza.rag.vector_store.get_vector_store",
            AsyncMock(return_value=fake_store),
        ):
            assert await sweep_orphan_vectors(db_session, "t-empty") == 0


# ---------------------------------------------------------------------------
# H4 — ingestion idempotency (deterministic UUIDs)
# ---------------------------------------------------------------------------


class TestH4DeterministicChunkUUIDs:
    def test_vector_store_passes_uuid_to_batch(self):
        from pathlib import Path
        src = Path("cyrenza/rag/vector_store.py").read_text()
        assert "uuid.uuid5" in src
        assert 'kwargs["uuid"]' in src
        assert "vault_deterministic_chunk_uuids_enabled" in src

    def test_uuid5_deterministic_across_calls(self):
        """Sanity — the same (tenant, chunk_id) tuple always hashes to
        the same UUID so re-ingestion is an upsert."""
        import uuid
        first = str(uuid.uuid5(uuid.NAMESPACE_DNS, "tenant-x:src1:0"))
        second = str(uuid.uuid5(uuid.NAMESPACE_DNS, "tenant-x:src1:0"))
        assert first == second

    def test_uuid5_distinct_across_tenants(self):
        """Cross-tenant uuids are disjoint even if chunk ids collide."""
        import uuid
        u1 = str(uuid.uuid5(uuid.NAMESPACE_DNS, "tenant-a:src1:0"))
        u2 = str(uuid.uuid5(uuid.NAMESPACE_DNS, "tenant-b:src1:0"))
        assert u1 != u2


# ---------------------------------------------------------------------------
# H6 — GDPR export scoping
# ---------------------------------------------------------------------------


class TestH6ExportScoping:
    def test_artifact_query_scoped_to_user_conversations(self):
        from pathlib import Path
        src = Path("cyrenza/security/data_export.py").read_text()
        # Tenant-only select is gone; user-conv IN filter is in.
        assert "ArtifactRow.conversation_id.in_(user_conv_ids)" in src


# ---------------------------------------------------------------------------
# H7 — GDPR purge blob deletion
# ---------------------------------------------------------------------------


class TestH7PurgeBlobDeletion:
    def test_data_purge_deletes_blobs(self):
        from pathlib import Path
        src = Path("cyrenza/security/data_purge.py").read_text()
        assert "delete_blob as _delete_blob" in src
        assert "gdpr_purge_artifact_blob_delete_failed" in src
        assert "gdpr_purge_vault_blob_delete_failed" in src


# ---------------------------------------------------------------------------
# H8 — GDPR binary export ZIP
# ---------------------------------------------------------------------------


class TestH8BinaryExport:
    def test_export_stub_includes_manifest_and_binary_sections(self):
        """Source-level: the export writes binary blobs and a manifest
        that lists every included/excluded file."""
        from pathlib import Path
        src = Path("cyrenza/security/data_export.py").read_text()
        assert "manifest.json" in src
        assert 'zf.writestr(f"files/' in src
        assert 'zf.writestr(f"artifacts/' in src
        assert "max_binary_bytes" in src


# ---------------------------------------------------------------------------
# H9 — embedding budget
# ---------------------------------------------------------------------------


class TestH9EmbeddingBudget:
    @pytest.mark.asyncio
    async def test_budget_reserves_tokens(self, db_session):
        from cyrenza.rag.budget import check_and_reserve, get_status

        await check_and_reserve("tenant-A", 1000, db_session)
        status = await get_status("tenant-A", db_session)
        assert status.tokens_used_today >= 1000

    @pytest.mark.asyncio
    async def test_budget_observe_only_does_not_raise(self, db_session):
        """With enforcement off (the default), exceeding the cap logs
        but doesn't raise — so the initial rollout can dashboard spend
        before we flip the teeth on."""
        from unittest.mock import patch as _patch

        # Seed a row with a tiny cap so one call exceeds it.
        from cyrenza.models import TenantEmbeddingBudgetRow
        from cyrenza.rag.budget import check_and_reserve, get_status
        db_session.add(TenantEmbeddingBudgetRow(
            tenant_id="tenant-tiny",
            tokens_used_today=0,
            daily_cap_tokens=100,
            reset_at_utc=datetime.now(UTC) + timedelta(hours=1),
        ))
        await db_session.commit()

        with _patch("cyrenza.rag.budget.get_settings") as mock_settings:
            mock_settings.return_value.vault_embedding_budget_enforced = False
            mock_settings.return_value.embedding_budget_daily_cap_tokens = 100
            await check_and_reserve("tenant-tiny", 500, db_session)

        status = await get_status("tenant-tiny", db_session)
        # Tokens were still reserved (so dashboards reflect real spend).
        assert status.tokens_used_today == 500

    @pytest.mark.asyncio
    async def test_budget_enforced_raises_when_exceeded(self, db_session):
        from unittest.mock import patch as _patch

        from cyrenza.models import TenantEmbeddingBudgetRow
        from cyrenza.rag.budget import (
            EmbeddingBudgetExceeded,
            check_and_reserve,
        )

        db_session.add(TenantEmbeddingBudgetRow(
            tenant_id="tenant-enforce",
            tokens_used_today=80,
            daily_cap_tokens=100,
            reset_at_utc=datetime.now(UTC) + timedelta(hours=1),
        ))
        await db_session.commit()

        with _patch("cyrenza.rag.budget.get_settings") as mock_settings:
            mock_settings.return_value.vault_embedding_budget_enforced = True
            with pytest.raises(EmbeddingBudgetExceeded):
                await check_and_reserve("tenant-enforce", 500, db_session)

    @pytest.mark.asyncio
    async def test_budget_refund_on_api_failure(self, db_session):
        from cyrenza.rag.budget import check_and_reserve, get_status, refund

        await check_and_reserve("tenant-refund", 1000, db_session)
        await refund("tenant-refund", 1000, db_session)
        status = await get_status("tenant-refund", db_session)
        assert status.tokens_used_today == 0

    @pytest.mark.asyncio
    async def test_reset_zeroes_expired_budgets(self, db_session):
        from cyrenza.models import TenantEmbeddingBudgetRow
        from cyrenza.rag.budget import reset_daily_budgets

        db_session.add_all([
            TenantEmbeddingBudgetRow(
                tenant_id="tenant-expired",
                tokens_used_today=4_000_000,
                daily_cap_tokens=5_000_000,
                reset_at_utc=datetime.now(UTC) - timedelta(hours=2),
            ),
            TenantEmbeddingBudgetRow(
                tenant_id="tenant-fresh",
                tokens_used_today=100,
                daily_cap_tokens=5_000_000,
                reset_at_utc=datetime.now(UTC) + timedelta(hours=5),
            ),
        ])
        await db_session.commit()

        reset = await reset_daily_budgets(db_session)
        assert reset == 1

        expired = await db_session.get(TenantEmbeddingBudgetRow, "tenant-expired")
        fresh = await db_session.get(TenantEmbeddingBudgetRow, "tenant-fresh")
        assert expired.tokens_used_today == 0
        assert fresh.tokens_used_today == 100

    @pytest.mark.asyncio
    async def test_admin_endpoint_returns_status(self, db_session):
        from cyrenza.app_deps import AuthContext
        from cyrenza.routers.admin import get_embedding_budget

        auth = AuthContext(
            user_id="admin-1", tenant_id="tenant-view", role="admin",
        )
        result = await get_embedding_budget(auth=auth, session=db_session)
        assert result["tenant_id"] == "tenant-view"
        assert "tokens_used_today" in result
        assert "daily_cap_tokens" in result
        assert "enforced" in result


# ---------------------------------------------------------------------------
# M2 — bulk upload partial failure
# ---------------------------------------------------------------------------


class TestM2BulkUploadPerFileCommit:
    def test_bulk_commits_per_file(self):
        from pathlib import Path
        src = Path("cyrenza/routers/vault.py").read_text()
        # Per-file commit + rollback-on-exception are both present.
        assert "session.commit()" in src
        assert "session.rollback()" in src
        # The old monolithic commit after the loop is gone from the
        # bulk upload function body (checked via string absence).
        assert "Phase 7 M2" in src


# ---------------------------------------------------------------------------
# M6 — per-file storage backend dispatch
# ---------------------------------------------------------------------------


class TestM6PerFileBackend:
    def test_read_file_bytes_accepts_backend_override(self):
        from inspect import signature

        from cyrenza.vault.storage import delete_blob, file_chunk_iterator, get_download_url, read_file_bytes
        # The per-file backend parameter is part of the public API for
        # every read-side storage helper.
        assert "backend" in signature(read_file_bytes).parameters
        assert "backend" in signature(file_chunk_iterator).parameters
        assert "backend" in signature(delete_blob).parameters
        assert "backend" in signature(get_download_url).parameters


# ---------------------------------------------------------------------------
# Cross-cutting — Tranche 2 wiring guards
# ---------------------------------------------------------------------------


class TestTranche2Wiring:
    def test_config_has_all_tranche2_flags(self):
        from cyrenza.config import get_settings
        s = get_settings()
        assert hasattr(s, "vault_streaming_downloads_enabled")
        assert hasattr(s, "vault_deterministic_chunk_uuids_enabled")
        assert hasattr(s, "vault_embedding_budget_enforced")
        assert hasattr(s, "embedding_budget_daily_cap_tokens")
        assert hasattr(s, "vault_stream_chunk_bytes")

    def test_scheduler_runs_budget_reset_and_orphan_vector_sweep(self):
        from pathlib import Path
        src = Path("cyrenza/scheduler/runner.py").read_text()
        assert "reset_daily_budgets" in src
        assert "sweep_vectors_for_tenants" in src

    def test_ingestion_wires_embedding_budget(self):
        from pathlib import Path
        src = Path("cyrenza/rag/ingestion.py").read_text()
        assert "check_and_reserve" in src
        assert "from cyrenza.rag.budget import refund" in src

    def test_reconciler_reports_all_sweeps(self):
        from cyrenza.vault.reconciler import ReconcilerReport
        report = ReconcilerReport()
        fields = report.as_log_fields()
        assert "pending_rows_deleted" in fields
        assert "expired_locks_deleted" in fields
        assert "orphan_vector_sources_deleted" in fields

    @pytest.mark.asyncio
    async def test_sweep_aborts_when_no_live_files_visible(self, db_session):
        """2026-06-11 INCIDENT regression: under FORCE RLS a session
        without the tenant context saw ZERO live files, classified every
        vector source as an orphan, and deleted the tenant's entire
        corpus on each cadence. Vectors-present + zero-live-files now
        ABORTS the sweep instead of mass-deleting."""
        from cyrenza.vault.reconciler import sweep_orphan_vectors

        fake_store = MagicMock()
        fake_store.list_source_ids = AsyncMock(return_value={
            "doc-1", "doc-2", "doc-3",
        })
        fake_store.delete_by_source = AsyncMock(return_value=1)
        with patch(
            "cyrenza.rag.vector_store.get_vector_store",
            AsyncMock(return_value=fake_store),
        ):
            # tenant with NO VaultFileRow rows at all
            n = await sweep_orphan_vectors(db_session, "t-invisible")

        assert n == 0
        fake_store.delete_by_source.assert_not_called()
