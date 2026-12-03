"""Vault storage safety tests.

Covers every non-safename fix in Tranche 1 (safename has its own file).
Each test class maps 1:1 to a finding id from the audit so failures
point directly at the fix they regress.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from cyrenza import models as _models  # noqa: F401 — ensure mapper config

# ---------------------------------------------------------------------------
# B2 — two-phase commit + reconciler
# ---------------------------------------------------------------------------


class TestB2Atomicity:
    @pytest.fixture(autouse=True)
    async def active_storage_actor(self, db_session, seed_storage_identity):
        await seed_storage_identity(db_session, tenant_id="t1", user_id="u1", workspace_id="ws1")

    @pytest.mark.asyncio
    async def test_happy_path_ends_in_quarantine(self, db_session, tmp_path):
        """Durable storage is not equivalent to a clean security decision."""
        from unittest.mock import patch

        from cyrenza.vault.storage import store_file

        with patch("cyrenza.vault.storage.get_settings") as mock_settings:
            mock_settings.return_value.storage_backend = "local"
            mock_settings.return_value.local_storage_path = str(tmp_path)
            mock_settings.return_value.max_file_size_mb = 50
            mock_settings.return_value.signed_url_ttl_seconds = 300

            pdf_bytes = b"%PDF-1.4\nsample"
            mock_file = AsyncMock()
            mock_file.filename = "sample.pdf"
            mock_file.read = AsyncMock(return_value=pdf_bytes)

            result = await store_file(
                file=mock_file,
                tenant_id="t1",
                workspace_id="ws1",
                user_id="u1",
                folder_id=None,
                db=db_session,
            )

        from cyrenza.models import VaultFileRow
        row = await db_session.get(VaultFileRow, result.file_id)
        assert row is not None
        assert row.status == "quarantined"
        assert row.security_status == "pending"
        assert row.indexing_status == "quarantined"
        assert result.security_status == "pending"
        assert row.content_type == "application/pdf"
        assert row.storage_backend == "local"
        assert row.storage_path.startswith("quarantine/vault/")
        assert (tmp_path / row.storage_path).is_file()

    @pytest.mark.asyncio
    async def test_storage_failure_marks_row_failed(self, db_session, tmp_path):
        """If storage write raises, the row ends at status='failed'
        instead of leaking as an always-pending orphan."""
        from unittest.mock import patch

        from cyrenza.vault.storage import store_file

        with patch("cyrenza.vault.storage.get_settings") as mock_settings, \
             patch("cyrenza.vault.storage._store_local_file", side_effect=OSError("disk full")):
            mock_settings.return_value.storage_backend = "local"
            mock_settings.return_value.local_storage_path = str(tmp_path)
            mock_settings.return_value.max_file_size_mb = 50

            mock_file = AsyncMock()
            mock_file.filename = "boom.pdf"
            mock_file.read = AsyncMock(return_value=b"%PDF-1.4\ntest")

            with pytest.raises(OSError):
                await store_file(
                    file=mock_file,
                    tenant_id="t1", workspace_id="ws1", user_id="u1",
                    folder_id=None, db=db_session,
                )

        # Row exists with status='failed'.
        from sqlalchemy import select

        from cyrenza.models import VaultFileRow
        rows = (await db_session.execute(
            select(VaultFileRow).where(VaultFileRow.filename == "boom.pdf")
        )).scalars().all()
        assert len(rows) == 1
        assert rows[0].status == "failed"

    @pytest.mark.asyncio
    async def test_clean_file_is_physically_promoted(self, tmp_path):
        from unittest.mock import patch

        from cyrenza.vault.storage import promote_quarantined_file

        quarantine_path = "quarantine/vault/t1/ws1/f1/report.pdf"
        source = tmp_path / quarantine_path
        source.parent.mkdir(parents=True)
        source.write_bytes(b"%PDF-1.4\nclean")

        with patch("cyrenza.vault.storage.get_settings") as settings:
            settings.return_value.storage_backend = "local"
            settings.return_value.local_storage_path = str(tmp_path)
            trusted_path = await promote_quarantined_file(
                quarantine_path, backend="local",
            )

        assert trusted_path == "trusted/vault/t1/ws1/f1/report.pdf"
        assert source.exists()
        assert (tmp_path / trusted_path).read_bytes() == b"%PDF-1.4\nclean"

    @pytest.mark.asyncio
    async def test_pending_row_hidden_from_read(self, db_session):
        """A row at status='pending' is invisible to the user-facing
        helper (the ready-only query filters + the row-visibility check)."""
        from cyrenza.models import VaultFileRow
        from cyrenza.vault.queries import is_row_user_visible

        row = VaultFileRow(
            id="vf-pending", tenant_id="t1", workspace_id="ws1",
            filename="ghost.pdf", document_type="pdf", size_bytes=10,
            storage_path="x", owner_id="u1", status="pending",
        )
        assert is_row_user_visible(row) is False

        row.status = "failed"
        assert is_row_user_visible(row) is False

        row.status = "ready"
        assert is_row_user_visible(row) is True

        # Soft-deleted still hidden even with status='ready'.
        row.deleted_at = datetime.now(UTC)
        assert is_row_user_visible(row) is False

    @pytest.mark.asyncio
    async def test_reconciler_sweeps_old_pending(self, db_session):
        """Orphan PENDING rows older than the cutoff remain retryable;
        recent PENDING rows (still possibly in-flight) are left alone."""
        from cyrenza.models import VaultFileRow
        from cyrenza.vault.reconciler import sweep_orphan_pending_rows

        old_row = VaultFileRow(
            id="vf-old", tenant_id="t1", workspace_id="ws1",
            filename="orphan.pdf", document_type="pdf", size_bytes=1,
            storage_path="x", owner_id="u1", status="pending",
        )
        db_session.add(old_row)
        await db_session.flush()
        # Force created_at to look old.
        old_row.created_at = datetime.now(UTC) - timedelta(hours=2)

        new_row = VaultFileRow(
            id="vf-new", tenant_id="t1", workspace_id="ws1",
            filename="in_flight.pdf", document_type="pdf", size_bytes=1,
            storage_path="y", owner_id="u1", status="pending",
        )
        db_session.add(new_row)
        await db_session.commit()

        deleted = await sweep_orphan_pending_rows(db_session, max_age_minutes=60)
        assert deleted == 1

        remaining_ids = {
            r.id for r in
            (await db_session.execute(__import__("sqlalchemy").select(VaultFileRow))).scalars().all()
        }
        assert "vf-old" in remaining_ids
        assert old_row.status=="failed" and old_row.storage_path=="x"
        assert "vf-new" in remaining_ids


# ---------------------------------------------------------------------------
# H5 — magic-byte content validation
# ---------------------------------------------------------------------------


class TestH5ContentValidation:
    @pytest.fixture(autouse=True)
    async def active_storage_actor(self, db_session, seed_storage_identity):
        await seed_storage_identity(db_session, tenant_id="t1", user_id="u1", workspace_id="ws1")

    @pytest.mark.asyncio
    async def test_fake_pdf_rejected(self, db_session, tmp_path):
        """A file claimed as .pdf but without the %PDF magic-byte
        prefix is rejected with 400."""
        from unittest.mock import patch

        from fastapi import HTTPException

        from cyrenza.vault.storage import store_file

        with patch("cyrenza.vault.storage.get_settings") as mock_settings:
            mock_settings.return_value.storage_backend = "local"
            mock_settings.return_value.local_storage_path = str(tmp_path)
            mock_settings.return_value.max_file_size_mb = 50

            mock_file = AsyncMock()
            mock_file.filename = "malware.pdf"
            # MZ header = Windows PE executable.
            mock_file.read = AsyncMock(return_value=b"MZ\x90\x00evil")

            with pytest.raises(HTTPException) as exc:
                await store_file(
                    file=mock_file,
                    tenant_id="t1", workspace_id="ws1", user_id="u1",
                    folder_id=None, db=db_session,
                )
            assert exc.value.status_code == 400
            assert "content does not match" in str(exc.value.detail).lower()

    @pytest.mark.asyncio
    async def test_content_type_stored_from_magic(self, db_session, tmp_path):
        """Uploading a real PDF stores content_type='application/pdf' on
        the row (not inferred from extension alone)."""
        from unittest.mock import patch

        from cyrenza.models import VaultFileRow
        from cyrenza.vault.storage import store_file

        with patch("cyrenza.vault.storage.get_settings") as mock_settings:
            mock_settings.return_value.storage_backend = "local"
            mock_settings.return_value.local_storage_path = str(tmp_path)
            mock_settings.return_value.max_file_size_mb = 50

            mock_file = AsyncMock()
            mock_file.filename = "legit.pdf"
            mock_file.read = AsyncMock(return_value=b"%PDF-1.7\ngood")

            result = await store_file(
                file=mock_file,
                tenant_id="t1", workspace_id="ws1", user_id="u1",
                folder_id=None, db=db_session,
            )

        row = await db_session.get(VaultFileRow, result.file_id)
        assert row.content_type == "application/pdf"


class TestSeparatedObjectStorage:
    def test_s3_paths_route_to_distinct_buckets(self):
        from types import SimpleNamespace

        from cyrenza.vault.storage import _s3_location

        settings = SimpleNamespace(
            s3_bucket="legacy",
            s3_quarantine_bucket="quarantine",
            s3_trusted_bucket="trusted",
        )
        assert _s3_location(
            "quarantine/vault/t1/file.pdf", settings,
        ) == ("quarantine", "vault/t1/file.pdf")
        assert _s3_location(
            "trusted/vault/t1/file.pdf", settings,
        ) == ("trusted", "vault/t1/file.pdf")
        assert _s3_location(
            "artifacts/t1/memo.pdf", settings,
        ) == ("legacy", "artifacts/t1/memo.pdf")


# ---------------------------------------------------------------------------
# B3 — vault_search ACL + status=ready filter
# ---------------------------------------------------------------------------


class TestB3VaultSearchACL:
    @pytest.mark.asyncio
    async def test_vault_search_hides_confidential_from_non_owner(self, db_session):
        from cyrenza.models import VaultFileRow
        from cyrenza.tools.vault_search import VaultSearchTool

        # Populate one confidential + one workspace-level file, both
        # matching the same search query.
        db_session.add_all([
            VaultFileRow(
                id="conf1", tenant_id="t1", workspace_id="ws1",
                filename="confidential_strategy.pdf", document_type="pdf",
                size_bytes=1, storage_path="x",
                owner_id="alice", status="ready",
                access_level="confidential",
            ),
            VaultFileRow(
                id="shared1", tenant_id="t1", workspace_id="ws1",
                filename="strategy_shared.pdf", document_type="pdf",
                size_bytes=1, storage_path="y",
                owner_id="alice", status="ready",
                access_level="workspace",
            ),
        ])
        await db_session.commit()

        tool = VaultSearchTool()
        # Bob (non-owner) searches for 'strategy'.
        class _Ctx:
            tenant_id = "t1"
            workspace_id = "ws1"
            user_id = "bob"
            role = "member"
            db = db_session
        result = await tool.execute({"query": "strategy"}, _Ctx())
        names = {r["filename"] for r in result.data["results"]}
        assert "confidential_strategy.pdf" not in names
        assert "strategy_shared.pdf" in names

    @pytest.mark.asyncio
    async def test_vault_search_hides_deleted(self, db_session):
        from cyrenza.models import VaultFileRow
        from cyrenza.tools.vault_search import VaultSearchTool

        db_session.add(VaultFileRow(
            id="del1", tenant_id="t1", workspace_id="ws1",
            filename="deleted_report.pdf", document_type="pdf",
            size_bytes=1, storage_path="x",
            owner_id="alice", status="ready",
            deleted_at=datetime.now(UTC),
        ))
        await db_session.commit()

        class _Ctx:
            tenant_id = "t1"
            workspace_id = "ws1"
            user_id = "alice"
            role = "member"
            db = db_session
        result = await (VaultSearchTool()).execute(
            {"query": "deleted"}, _Ctx(),
        )
        assert result.data["total_found"] == 0

    @pytest.mark.asyncio
    async def test_vault_search_hides_pending_status(self, db_session):
        from cyrenza.models import VaultFileRow
        from cyrenza.tools.vault_search import VaultSearchTool

        db_session.add(VaultFileRow(
            id="p1", tenant_id="t1", workspace_id="ws1",
            filename="uploading_report.pdf", document_type="pdf",
            size_bytes=1, storage_path="x",
            owner_id="alice", status="pending",
        ))
        await db_session.commit()

        class _Ctx:
            tenant_id = "t1"
            workspace_id = "ws1"
            user_id = "alice"
            role = "member"
            db = db_session
        result = await (VaultSearchTool()).execute(
            {"query": "uploading"}, _Ctx(),
        )
        assert result.data["total_found"] == 0


# ---------------------------------------------------------------------------
# B4 — GDPR purge lock
# ---------------------------------------------------------------------------


class TestB4PurgeLock:
    @pytest.mark.asyncio
    async def test_acquire_returns_owner_token_first_time(self, db_session):
        from cyrenza.security.purge_lock import acquire_purge_lock
        ok = await acquire_purge_lock(db_session, "user-1", tenant_id="t1")
        assert isinstance(ok, str) and len(ok) == 36

    @pytest.mark.asyncio
    async def test_concurrent_acquire_second_returns_false(self, db_session):
        from cyrenza.security.purge_lock import acquire_purge_lock
        first = await acquire_purge_lock(db_session, "user-2", tenant_id="t1")
        second = await acquire_purge_lock(db_session, "user-2", tenant_id="t1")
        assert isinstance(first, str)
        assert second is None

    @pytest.mark.asyncio
    async def test_release_unblocks_next_acquire(self, db_session):
        from cyrenza.security.purge_lock import (
            acquire_purge_lock,
            release_purge_lock,
        )
        token = await acquire_purge_lock(
            db_session, "user-3", tenant_id="t1",
        )
        assert token
        await release_purge_lock(db_session, "user-3", tenant_id="t1", owner_token=token)
        await db_session.commit()
        next_token = await acquire_purge_lock(
            db_session, "user-3", tenant_id="t1",
        )
        assert next_token and next_token != token

    @pytest.mark.asyncio
    async def test_expired_lease_reclaimed(self, db_session):
        """Acquire-with-expired-lease succeeds and overwrites the stale
        row; this is how the reconciler recovers from crashed purges."""
        from cyrenza.models import GdprPurgeLockRow
        from cyrenza.security.purge_lock import acquire_purge_lock

        stale = GdprPurgeLockRow(
            user_id="user-stale",
            tenant_id="t1",
            lease_expires_at=datetime.now(UTC) - timedelta(minutes=5),
        )
        db_session.add(stale)
        await db_session.commit()

        ok = await acquire_purge_lock(
            db_session, "user-stale", tenant_id="t1",
        )
        assert isinstance(ok, str) and len(ok) == 36

    @pytest.mark.asyncio
    async def test_is_purge_in_progress_reflects_lock(self, db_session):
        from cyrenza.security.purge_lock import (
            acquire_purge_lock,
            is_purge_in_progress,
            release_purge_lock,
        )
        assert await is_purge_in_progress(
            db_session, "user-4", tenant_id="t1",
        ) is False
        token = await acquire_purge_lock(db_session, "user-4", tenant_id="t1")
        assert await is_purge_in_progress(
            db_session, "user-4", tenant_id="t1",
        ) is True
        await release_purge_lock(db_session, "user-4", tenant_id="t1", owner_token=token)
        await db_session.commit()
        assert await is_purge_in_progress(
            db_session, "user-4", tenant_id="t1",
        ) is False

    @pytest.mark.asyncio
    async def test_execute_data_purge_rejects_when_locked(self, db_session):
        from cyrenza.security.data_purge import (
            PurgeLockHeldError,
            execute_data_purge,
        )
        from cyrenza.security.purge_lock import acquire_purge_lock

        # Simulate another purge already in progress.
        await acquire_purge_lock(db_session, "user-busy", tenant_id="t1")

        with pytest.raises(PurgeLockHeldError):
            await execute_data_purge("user-busy", "t1", db_session)

    @pytest.mark.asyncio
    async def test_reconciler_sweeps_expired_locks(self, db_session):
        from cyrenza.models import GdprPurgeLockRow
        from cyrenza.vault.reconciler import sweep_expired_purge_locks

        db_session.add_all([
            GdprPurgeLockRow(
                user_id="stale-A",
                tenant_id="t1",
                lease_expires_at=datetime.now(UTC) - timedelta(hours=1),
            ),
            GdprPurgeLockRow(
                user_id="fresh-B",
                tenant_id="t1",
                lease_expires_at=datetime.now(UTC) + timedelta(hours=1),
            ),
        ])
        await db_session.commit()

        count = await sweep_expired_purge_locks(db_session)
        assert count == 1
        remaining = (await db_session.execute(
            __import__("sqlalchemy").select(GdprPurgeLockRow)
        )).scalars().all()
        assert {r.user_id for r in remaining} == {"fresh-B"}


# ---------------------------------------------------------------------------
# H2 — signed URL TTL + log scrubber
# ---------------------------------------------------------------------------


class TestH2SignedUrls:
    def test_setting_has_sensible_default(self):
        from cyrenza.config import get_settings
        ttl = get_settings().signed_url_ttl_seconds
        assert isinstance(ttl, int)
        # 5 minutes is the shipped default; operators bumping to hours
        # is allowed but anything under 60s is almost certainly wrong.
        assert 60 <= ttl <= 3600

    def test_scrubber_redacts_gcs_signature(self):
        from cyrenza.observability.log_scrubber import scrub_signed_urls
        event = {
            "event": "download",
            "url": "https://storage.googleapis.com/bucket/key?X-Goog-Algorithm=GOOG4&X-Goog-Signature=abcdef1234567890",
        }
        out = scrub_signed_urls(None, "info", event)
        assert "abcdef1234567890" not in out["url"]
        assert "REDACTED" in out["url"]

    def test_scrubber_redacts_s3_signature(self):
        from cyrenza.observability.log_scrubber import scrub_signed_urls
        event = {
            "url": "https://bucket.s3.us-east-1.amazonaws.com/key?X-Amz-Signature=SECRET_SIG_ABCDEF",
        }
        out = scrub_signed_urls(None, "info", event)
        assert "SECRET_SIG_ABCDEF" not in out["url"]

    def test_scrubber_recurses_into_dicts(self):
        from cyrenza.observability.log_scrubber import scrub_signed_urls
        event = {
            "breadcrumb": {
                "message": "failed to fetch",
                "extra": {
                    "url": "https://bucket.s3.amazonaws.com/f?X-Amz-Signature=INNER_SECRET",
                },
            },
        }
        out = scrub_signed_urls(None, "error", event)
        assert "INNER_SECRET" not in out["breadcrumb"]["extra"]["url"]

    def test_scrubber_recurses_into_lists(self):
        from cyrenza.observability.log_scrubber import scrub_signed_urls
        event = {
            "urls": [
                "https://bucket.s3.amazonaws.com/a?X-Amz-Signature=SIG_A",
                "https://storage.googleapis.com/b/k?X-Goog-Signature=SIG_B",
            ],
        }
        out = scrub_signed_urls(None, "info", event)
        assert all("SIG_" not in u for u in out["urls"])

    def test_scrubber_leaves_clean_urls_untouched(self):
        from cyrenza.observability.log_scrubber import scrub_signed_urls
        event = {
            "url": "https://example.com/healthz",
            "note": "ordinary string with no signature",
        }
        out = scrub_signed_urls(None, "info", event)
        assert out["url"] == "https://example.com/healthz"
        assert out["note"] == "ordinary string with no signature"

    def test_scrubber_handles_non_string_values(self):
        from cyrenza.observability.log_scrubber import scrub_signed_urls
        event = {"count": 42, "flag": True, "pid": None}
        out = scrub_signed_urls(None, "info", event)
        assert out == event

    def test_scrubber_redacts_inside_exception_message(self):
        from cyrenza.observability.log_scrubber import scrub_signed_urls
        event = {
            "exception": (
                "Traceback... requests.get('https://bucket.s3.amazonaws.com/"
                "file?X-Amz-Signature=EXC_SIG_1') failed"
            ),
        }
        out = scrub_signed_urls(None, "error", event)
        assert "EXC_SIG_1" not in out["exception"]


# ---------------------------------------------------------------------------
# Cross-cutting — call-site wiring verification
# ---------------------------------------------------------------------------


class TestCallSiteWiring:
    def test_store_file_calls_sanitize_and_validate(self):
        """Source-level check: store_file imports the Phase 7 safety
        helpers so a refactor can't silently regress them."""
        from pathlib import Path
        src = Path("cyrenza/vault/storage.py").read_text()
        assert "from cyrenza.vault.safename import" in src
        assert "from cyrenza.security.file_validation import validate_file_content" in src

    def test_upload_endpoint_checks_purge_lock(self):
        from pathlib import Path
        src = Path("cyrenza/routers/vault.py").read_text()
        assert "is_purge_in_progress" in src
        assert "423" in src

    def test_execute_data_purge_acquires_lock(self):
        from pathlib import Path
        src = Path("cyrenza/security/data_purge.py").read_text()
        assert "acquire_purge_lock" in src
        assert "release_purge_lock" in src
        assert "PurgeLockHeldError" in src

    def test_app_installs_log_scrubber(self):
        from pathlib import Path
        src = Path("cyrenza/app.py").read_text()
        assert "scrub_signed_urls" in src

    def test_vault_search_uses_shared_acl(self):
        """Tranche 6 moved the actual ACL call into the shared
        hybrid-search helper (vault_search now delegates to it). The
        invariant — vault_search must funnel through apply_vault_acl —
        is preserved; the file containing the call moved one level
        deeper."""
        from pathlib import Path
        src = Path("cyrenza/tools/vault/hybrid_search.py").read_text()
        assert "apply_vault_acl" in src
        # And vault_search.py still passes auth into the helper.
        delegate_src = Path("cyrenza/tools/vault_search.py").read_text()
        assert "auth=ctx" in delegate_src

    def test_scheduler_runs_reconciler(self):
        from pathlib import Path
        src = Path("cyrenza/scheduler/runner.py").read_text()
        assert "_run_vault_reconciler" in src
