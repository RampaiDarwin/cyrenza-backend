"""Tier F3 — entity-backfill script tests.

Covers:

* CLI arg parsing + help text + defaults.
* ``--dry-run`` performs zero DB writes.
* ``--skip-existing`` (default on) short-circuits files that already
  have entity-mention rows.
* ``--no-skip-existing`` forces reprocess.
* Rate limiter slot is acquired per file.
* Batch commit fires at ``--batch-size`` boundary.
* Reader errors on a single file don't crash the batch.
* Empty-content files are counted as ``skipped_empty``, not ``error``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def _mk_row(file_id: str, age_days: int = 10):
    row = MagicMock()
    row.id = file_id
    row.tenant_id = "t-1"
    row.workspace_id = "ws-1"
    row.storage_path = f"/s/{file_id}.pdf"
    row.document_type = "pdf"
    row.filename = f"{file_id}.pdf"
    row.created_at = datetime.now(timezone.utc)
    return row


# =============================================================================
# CLI parsing
# =============================================================================

class TestArgParsing:

    def test_requires_tenant_id(self):
        from scripts.backfill_document_entities import _parse_args
        with pytest.raises(SystemExit):
            _parse_args([])

    def test_default_flags(self):
        from scripts.backfill_document_entities import _parse_args
        args = _parse_args(["--tenant-id", "t-1"])
        assert args.tenant_id == "t-1"
        assert args.limit == 1000
        assert args.batch_size == 25
        assert args.dry_run is False
        assert args.no_skip_existing is False

    def test_limit_and_batch_size_parse_as_int(self):
        from scripts.backfill_document_entities import _parse_args
        args = _parse_args([
            "--tenant-id", "t-1",
            "--limit", "50", "--batch-size", "5",
        ])
        assert args.limit == 50
        assert args.batch_size == 5


# =============================================================================
# _backfill_one
# =============================================================================

class TestBackfillOne:

    @pytest.mark.asyncio
    async def test_happy_path_fires_capacity_limiter_and_extractor(self):
        from scripts.backfill_document_entities import _backfill_one

        row = _mk_row("f1")
        db = MagicMock()

        read_mock = AsyncMock(return_value="document body text")
        limiter = AsyncMock()
        limiter.__aenter__ = AsyncMock(return_value=limiter)
        limiter.__aexit__ = AsyncMock(return_value=None)

        extract_mock = AsyncMock(return_value=[MagicMock(), MagicMock()])

        with (
            patch(
                "cyrenza.vault.reader.read_file_content", read_mock,
            ),
            patch(
                "cyrenza.llm.capacity.get_capacity_limiter",
                return_value=limiter,
            ),
            patch(
                "cyrenza.knowledge.document_graph.extract_and_store_entities",
                extract_mock,
            ),
        ):
            outcome, count = await _backfill_one(
                row=row, db=db, dry_run=False,
            )

        assert outcome == "ok"
        assert count == 2
        extract_mock.assert_awaited_once()
        limiter.__aenter__.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_dry_run_skips_extractor(self):
        from scripts.backfill_document_entities import _backfill_one

        row = _mk_row("f1")
        db = MagicMock()

        read_mock = AsyncMock(return_value="body")
        extract_mock = AsyncMock()

        with (
            patch(
                "cyrenza.vault.reader.read_file_content", read_mock,
            ),
            patch(
                "cyrenza.knowledge.document_graph.extract_and_store_entities",
                extract_mock,
            ),
        ):
            outcome, count = await _backfill_one(
                row=row, db=db, dry_run=True,
            )

        assert outcome == "dry_run"
        assert count == 0
        extract_mock.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_empty_content_returns_skipped_empty(self):
        from scripts.backfill_document_entities import _backfill_one

        row = _mk_row("f1")
        db = MagicMock()

        with patch(
            "cyrenza.vault.reader.read_file_content",
            new_callable=AsyncMock, return_value="   \n  ",
        ):
            outcome, count = await _backfill_one(
                row=row, db=db, dry_run=False,
            )
        assert outcome == "skipped_empty"
        assert count == 0

    @pytest.mark.asyncio
    async def test_read_error_returns_error_not_crash(self):
        from scripts.backfill_document_entities import _backfill_one

        row = _mk_row("f1")
        db = MagicMock()

        with patch(
            "cyrenza.vault.reader.read_file_content",
            new_callable=AsyncMock,
            side_effect=RuntimeError("storage fault"),
        ):
            outcome, count = await _backfill_one(
                row=row, db=db, dry_run=False,
            )
        # Error surfaces but doesn't raise.
        assert outcome == "error"
        assert count == 0


# =============================================================================
# _select_candidate_files
# =============================================================================

class TestSelectCandidateFiles:

    @pytest.mark.asyncio
    async def test_skip_existing_filters_out_docs_with_entity_rows(self):
        from scripts.backfill_document_entities import _select_candidate_files

        rows = [_mk_row(f"f{i}") for i in range(5)]

        # Two execute calls: first returns rows, second returns
        # "these doc_ids already have entity mentions".
        call_state = {"n": 0}

        async def _exec(_stmt):
            call_state["n"] += 1
            result = MagicMock()
            if call_state["n"] == 1:
                result.scalars = lambda: MagicMock(all=lambda: rows)
            else:
                # f1 + f3 already have rows.
                result.all = lambda: [("f1",), ("f3",)]
            return result

        db = MagicMock()
        db.execute = AsyncMock(side_effect=_exec)

        candidates = await _select_candidate_files(
            tenant_id="t-1", workspace_id=None,
            limit=10, skip_existing=True, db=db,
        )
        ids = [c.id for c in candidates]
        assert "f1" not in ids
        assert "f3" not in ids
        assert set(ids) == {"f0", "f2", "f4"}

    @pytest.mark.asyncio
    async def test_no_skip_existing_returns_all(self):
        from scripts.backfill_document_entities import _select_candidate_files

        rows = [_mk_row(f"f{i}") for i in range(3)]
        db = MagicMock()
        db.execute = AsyncMock(return_value=MagicMock(
            scalars=lambda: MagicMock(all=lambda: rows),
        ))
        candidates = await _select_candidate_files(
            tenant_id="t-1", workspace_id=None,
            limit=10, skip_existing=False, db=db,
        )
        assert len(candidates) == 3

    @pytest.mark.asyncio
    async def test_limit_caps_result_set(self):
        from scripts.backfill_document_entities import _select_candidate_files

        rows = [_mk_row(f"f{i}") for i in range(20)]
        db = MagicMock()
        db.execute = AsyncMock(return_value=MagicMock(
            scalars=lambda: MagicMock(all=lambda: rows),
        ))
        candidates = await _select_candidate_files(
            tenant_id="t-1", workspace_id=None,
            limit=5, skip_existing=False, db=db,
        )
        assert len(candidates) == 5


# =============================================================================
# End-to-end _run with mocked db + capacity limiter
# =============================================================================

class TestEndToEnd:

    @pytest.mark.asyncio
    async def test_dry_run_performs_zero_writes(self):
        from scripts.backfill_document_entities import _parse_args, _run

        rows = [_mk_row(f"f{i}") for i in range(3)]
        db = MagicMock()

        async def _exec(_stmt):
            result = MagicMock()
            result.scalars = lambda: MagicMock(all=lambda: rows)
            result.all = lambda: []
            return result

        db.execute = AsyncMock(side_effect=_exec)
        db.commit = AsyncMock()

        class _SessionFactory:
            def __call__(self):
                return self
            async def __aenter__(self):
                return db
            async def __aexit__(self, *_a):
                return None

        extract_mock = AsyncMock()

        with (
            patch(
                "cyrenza.db._session_factory", _SessionFactory(),
            ),
            patch(
                "cyrenza.db.init_db",
                new_callable=AsyncMock, return_value=None,
            ),
            patch(
                "cyrenza.vault.reader.read_file_content",
                new_callable=AsyncMock, return_value="body",
            ),
            patch(
                "cyrenza.knowledge.document_graph.extract_and_store_entities",
                extract_mock,
            ),
        ):
            code = await _run(_parse_args([
                "--tenant-id", "t-1", "--dry-run", "--limit", "3",
            ]))

        assert code == 0
        # Extractor was not called in dry-run.
        extract_mock.assert_not_awaited()
        db.commit.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_real_run_commits_on_batch_size(self):
        from scripts.backfill_document_entities import _parse_args, _run

        # 5 files, batch_size=2 → commits at 2 and 4 (third commit at
        # end via final flush).
        rows = [_mk_row(f"f{i}") for i in range(5)]
        db = MagicMock()

        async def _exec(_stmt):
            result = MagicMock()
            result.scalars = lambda: MagicMock(all=lambda: rows)
            result.all = lambda: []
            return result

        db.execute = AsyncMock(side_effect=_exec)
        db.commit = AsyncMock()

        class _SessionFactory:
            def __call__(self):
                return self
            async def __aenter__(self):
                return db
            async def __aexit__(self, *_a):
                return None

        limiter = AsyncMock()
        limiter.__aenter__ = AsyncMock(return_value=limiter)
        limiter.__aexit__ = AsyncMock(return_value=None)

        with (
            patch(
                "cyrenza.db._session_factory", _SessionFactory(),
            ),
            patch(
                "cyrenza.db.init_db",
                new_callable=AsyncMock, return_value=None,
            ),
            patch(
                "cyrenza.vault.reader.read_file_content",
                new_callable=AsyncMock, return_value="body",
            ),
            patch(
                "cyrenza.llm.capacity.get_capacity_limiter",
                return_value=limiter,
            ),
            patch(
                "cyrenza.knowledge.document_graph.extract_and_store_entities",
                new_callable=AsyncMock, return_value=[MagicMock()],
            ),
        ):
            code = await _run(_parse_args([
                "--tenant-id", "t-1",
                "--limit", "5", "--batch-size", "2",
            ]))

        assert code == 0
        # Two batch commits + one final flush.
        assert db.commit.await_count == 3

    @pytest.mark.asyncio
    async def test_no_candidates_exits_cleanly(self):
        from scripts.backfill_document_entities import _parse_args, _run

        db = MagicMock()
        db.execute = AsyncMock(return_value=MagicMock(
            scalars=lambda: MagicMock(all=lambda: []),
        ))
        db.commit = AsyncMock()

        class _SessionFactory:
            def __call__(self):
                return self
            async def __aenter__(self):
                return db
            async def __aexit__(self, *_a):
                return None

        with (
            patch(
                "cyrenza.db._session_factory", _SessionFactory(),
            ),
            patch(
                "cyrenza.db.init_db",
                new_callable=AsyncMock, return_value=None,
            ),
        ):
            code = await _run(_parse_args(["--tenant-id", "t-1"]))
        assert code == 0
        db.commit.assert_not_awaited()
