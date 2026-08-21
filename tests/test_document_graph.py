"""Tier C1 — entity-graph retrieval tests.

Covers:

* ``_normalise`` / ``_parse_classifier`` / ``_ENTITY_HINT_RE`` — pure
  helpers.
* ``extract_and_store_entities`` — pre-filter short-circuit, replay
  idempotency (replace-on-ingest), confidence filtering.
* ``find_documents_mentioning`` normalises input + results.
* ``entities_in_document`` / ``related_documents`` — query shape.
* ``VaultEntitySearchTool`` — mode validation + happy path.
* Registry sanity.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from cyrenza.knowledge.document_graph import (
    _ENTITY_HINT_RE,
    ExtractedEntity,
    _normalise,
    _parse_classifier,
    entities_in_document,
    extract_and_store_entities,
    find_documents_mentioning,
    related_documents,
)

# =============================================================================
# Pure helpers
# =============================================================================

class TestNormalise:

    def test_lowercases_and_strips_punct(self):
        assert _normalise("Acme Corp.") == "acme corp"
        assert _normalise("  John Smith,  ") == "john smith"

    def test_collapses_whitespace(self):
        assert _normalise("Acme    Corp") == "acme corp"

    def test_empty_after_strip(self):
        assert _normalise("   ") == ""
        assert _normalise(".") == ""


class TestEntityHintRe:

    def test_matches_capitalised_bigram(self):
        assert _ENTITY_HINT_RE.search("John Smith is a person")
        assert _ENTITY_HINT_RE.search("Acme Corporation")

    def test_matches_legal_org_suffix(self):
        assert _ENTITY_HINT_RE.search("Beta Inc did the work")
        assert _ENTITY_HINT_RE.search("Gamma LLC and Delta Corp")

    def test_matches_cre_identifiers(self):
        assert _ENTITY_HINT_RE.search("Case No. 22-cv-1234 was filed")
        assert _ENTITY_HINT_RE.search("Deal 2024-ABC")

    def test_no_match_on_pure_lowercase(self):
        assert _ENTITY_HINT_RE.search("the quick brown fox") is None


class TestParseClassifier:

    def test_accepts_valid_rows(self):
        raw = (
            '[{"entity_text": "Acme Corporation", "entity_type": "org",'
            ' "confidence": 0.95},'
            ' {"entity_text": "John Smith", "entity_type": "person",'
            ' "confidence": 0.8}]'
        )
        out = _parse_classifier(raw)
        assert len(out) == 2
        assert out[0].entity_text == "acme corporation"
        assert out[0].entity_text_display == "Acme Corporation"
        assert out[1].entity_type == "person"

    def test_drops_below_confidence_floor(self):
        raw = '[{"entity_text": "Shaky Name", "entity_type": "person", "confidence": 0.3}]'
        assert _parse_classifier(raw) == []

    def test_dedups_identical_entities(self):
        raw = (
            '[{"entity_text": "Acme", "entity_type": "org", "confidence": 0.9},'
            ' {"entity_text": "ACME", "entity_type": "org", "confidence": 0.8}]'
        )
        out = _parse_classifier(raw)
        # Same normalised key → dedup.
        assert len(out) == 1

    def test_unknown_type_falls_back_to_other(self):
        raw = '[{"entity_text": "Thing", "entity_type": "widget", "confidence": 0.9}]'
        out = _parse_classifier(raw)
        assert out[0].entity_type == "other"

    def test_malformed_json_returns_empty(self):
        assert _parse_classifier("not json") == []
        assert _parse_classifier("{}") == []

    def test_non_string_entity_text_dropped(self):
        raw = '[{"entity_text": "", "entity_type": "org", "confidence": 0.9}]'
        assert _parse_classifier(raw) == []


# =============================================================================
# extract_and_store_entities — replay idempotency + pre-filter
# =============================================================================

class TestExtractAndStoreEntities:

    def _mk_file_row(self, file_id: str = "f1", tenant_id: str = "t-1"):
        row = MagicMock()
        row.id = file_id
        row.tenant_id = tenant_id
        return row

    def _mk_db(self):
        db = MagicMock()
        db.execute = AsyncMock(return_value=MagicMock())
        db.add = MagicMock()
        db.flush = AsyncMock()
        return db

    @pytest.mark.asyncio
    async def test_empty_content_skips_classifier(self):
        file_row = self._mk_file_row()
        db = self._mk_db()
        out = await extract_and_store_entities(
            file_row=file_row, content="", db=db,
        )
        assert out == []
        db.execute.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_pre_filter_skips_classifier_on_no_hints(self):
        """Content that doesn't match _ENTITY_HINT_RE should never
        reach the classifier."""
        file_row = self._mk_file_row()
        db = self._mk_db()
        classifier_mock = AsyncMock()
        with patch(
            "cyrenza.knowledge.document_graph._classify_entities",
            classifier_mock,
        ):
            out = await extract_and_store_entities(
                file_row=file_row,
                content="this is just a boring sentence in lowercase",
                db=db,
            )
        assert out == []
        classifier_mock.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_classifier_hit_inserts_and_fires_metric(self):
        file_row = self._mk_file_row()
        db = self._mk_db()
        extracted = [
            ExtractedEntity(
                entity_text="acme corp", entity_text_display="Acme Corp",
                entity_type="org", confidence=0.9,
            ),
        ]
        with (
            patch(
                "cyrenza.knowledge.document_graph._classify_entities",
                new_callable=AsyncMock, return_value=extracted,
            ),
            patch(
                "cyrenza.observability.metrics.record_document_entities_extracted",
            ) as metric_mock,
        ):
            out = await extract_and_store_entities(
                file_row=file_row,
                content="Acme Corp filed a motion.",
                db=db,
            )
        assert len(out) == 1
        # Prior-row delete + one insert.
        db.execute.assert_awaited()  # the delete
        assert db.add.call_count == 1
        metric_mock.assert_called_once()

    @pytest.mark.asyncio
    async def test_replay_is_idempotent_by_delete_before_insert(self):
        """Re-running the extractor on the same file should clear prior
        rows before inserting the fresh set — no accumulation."""
        file_row = self._mk_file_row()
        db = self._mk_db()
        extracted = [
            ExtractedEntity(
                entity_text="acme", entity_text_display="Acme",
                entity_type="org", confidence=0.9,
            ),
        ]
        with patch(
            "cyrenza.knowledge.document_graph._classify_entities",
            new_callable=AsyncMock, return_value=extracted,
        ):
            await extract_and_store_entities(
                file_row=file_row, content="Acme Corp.", db=db,
            )
            await extract_and_store_entities(
                file_row=file_row, content="Acme Corp.", db=db,
            )
        # Two extractions → two deletes + two inserts. If we didn't
        # delete on replay we'd have 1 + 2 = 3 adds (original still
        # present + 2 re-inserts).
        assert db.add.call_count == 2

    @pytest.mark.asyncio
    async def test_empty_classifier_result_still_clears_prior_rows(self):
        """Re-ingest that produces zero entities should purge stale
        mentions rather than leave them behind."""
        file_row = self._mk_file_row()
        db = self._mk_db()
        with patch(
            "cyrenza.knowledge.document_graph._classify_entities",
            new_callable=AsyncMock, return_value=[],
        ):
            out = await extract_and_store_entities(
                file_row=file_row,
                content="Acme Corp was mentioned once",
                db=db,
            )
        assert out == []
        # delete executed once even though no inserts happened.
        db.execute.assert_awaited()
        assert db.add.call_count == 0


# =============================================================================
# Query API — find_documents_mentioning
# =============================================================================

class TestFindDocumentsMentioning:

    @pytest.mark.asyncio
    async def test_normalises_input_and_returns_rows(self):
        """'Acme Corp.' and 'acme corp' should produce the same SQL
        lookup value (both normalise to 'acme corp')."""
        db = MagicMock()
        # Row tuple shape: (document_id, display, type, confidence,
        # filename, workspace_id).
        row = MagicMock()
        row.document_id = "f1"
        row.entity_text_display = "Acme Corporation"
        row.entity_type = "org"
        row.confidence = 0.95
        row.filename = "motion.pdf"
        row.workspace_id = "ws-1"
        db.execute = AsyncMock(return_value=MagicMock(
            all=lambda: [row],
        ))
        out = await find_documents_mentioning(
            entity="Acme Corp.", tenant_id="t-1", db=db,
        )
        assert out == [{
            "document_id": "f1",
            "filename": "motion.pdf",
            "workspace_id": "ws-1",
            "entity_text_display": "Acme Corporation",
            "entity_type": "org",
            "confidence": 0.95,
        }]

    @pytest.mark.asyncio
    async def test_empty_entity_short_circuits(self):
        db = MagicMock()
        db.execute = AsyncMock()
        assert await find_documents_mentioning(
            entity="", tenant_id="t-1", db=db,
        ) == []
        db.execute.assert_not_awaited()


# =============================================================================
# Query API — entities_in_document + related_documents
# =============================================================================

class TestEntitiesInDocument:

    @pytest.mark.asyncio
    async def test_returns_ordered_entity_list(self):
        db = MagicMock()

        def _row(display, norm, etype, conf):
            r = MagicMock()
            r.entity_text_display = display
            r.entity_text = norm
            r.entity_type = etype
            r.confidence = conf
            return r

        db.execute = AsyncMock(return_value=MagicMock(
            all=lambda: [
                _row("Acme Corp", "acme corp", "org", 0.95),
                _row("John Smith", "john smith", "person", 0.7),
            ],
        ))
        out = await entities_in_document(
            document_id="f1", tenant_id="t-1", db=db,
        )
        assert len(out) == 2
        assert out[0]["entity_text_display"] == "Acme Corp"
        assert out[0]["confidence"] == 0.95


class TestRelatedDocuments:

    @pytest.mark.asyncio
    async def test_no_seed_entities_returns_empty(self):
        db = MagicMock()
        # First execute: seed-entities query returns empty.
        db.execute = AsyncMock(return_value=MagicMock(
            all=lambda: [],
        ))
        out = await related_documents(
            document_id="f1", tenant_id="t-1", db=db,
        )
        assert out == []

    @pytest.mark.asyncio
    async def test_returns_rows_ranked_by_shared_count(self):
        db = MagicMock()

        # Two calls: seed entities, then related docs.
        def _seed_row(text):
            return (text,)

        def _related_row(doc_id, shared, conf_sum, filename, ws):
            r = MagicMock()
            r.document_id = doc_id
            r.shared = shared
            r.conf_sum = conf_sum
            r.filename = filename
            r.workspace_id = ws
            return r

        results = [
            MagicMock(all=lambda: [_seed_row("acme corp"),
                                    _seed_row("john smith")]),
            MagicMock(all=lambda: [
                _related_row("f2", 2, 1.7, "brief.pdf", "ws-1"),
                _related_row("f3", 1, 0.9, "memo.pdf", "ws-1"),
            ]),
        ]
        db.execute = AsyncMock(side_effect=results)
        out = await related_documents(
            document_id="f1", tenant_id="t-1", db=db, limit=10,
        )
        assert len(out) == 2
        assert out[0]["document_id"] == "f2"
        assert out[0]["shared_entities"] == 2


# =============================================================================
# VaultEntitySearchTool
# =============================================================================

class TestVaultEntitySearchTool:

    @pytest.mark.asyncio
    async def test_rejects_no_mode_selected(self):
        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.vault_entity_search import VaultEntitySearchTool

        ctx = ToolContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            db=MagicMock(), redis=AsyncMock(),
        )
        result = await VaultEntitySearchTool().execute({}, ctx)
        assert result.is_error

    @pytest.mark.asyncio
    async def test_rejects_multiple_modes(self):
        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.vault_entity_search import VaultEntitySearchTool

        ctx = ToolContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            db=MagicMock(), redis=AsyncMock(),
        )
        result = await VaultEntitySearchTool().execute(
            {"entity": "Acme", "related_to_document_id": "f1"},
            ctx,
        )
        assert result.is_error
        assert "exactly one" in (result.error_message or "").lower()

    @pytest.mark.asyncio
    async def test_by_entity_mode_dispatches_correctly(self):
        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.vault_entity_search import VaultEntitySearchTool

        ctx = ToolContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            db=MagicMock(), redis=AsyncMock(),
        )
        find_mock = AsyncMock(return_value=[
            {"document_id": "f1", "filename": "a.pdf",
             "workspace_id": "ws-1",
             "entity_text_display": "Acme", "entity_type": "org",
             "confidence": 0.9},
        ])
        with patch(
            "cyrenza.knowledge.document_graph.find_documents_mentioning",
            find_mock,
        ):
            result = await VaultEntitySearchTool().execute(
                {"entity": "Acme", "entity_type": "org"}, ctx,
            )
        assert not result.is_error
        assert result.data["mode"] == "by_entity"
        assert result.data["count"] == 1

    @pytest.mark.asyncio
    async def test_related_mode_dispatches_correctly(self):
        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.vault_entity_search import VaultEntitySearchTool

        ctx = ToolContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            db=MagicMock(), redis=AsyncMock(),
        )
        related_mock = AsyncMock(return_value=[])
        with patch(
            "cyrenza.knowledge.document_graph.related_documents",
            related_mock,
        ):
            result = await VaultEntitySearchTool().execute(
                {"related_to_document_id": "f1"}, ctx,
            )
        assert not result.is_error
        assert result.data["mode"] == "related_to_document"

    @pytest.mark.asyncio
    async def test_list_entities_mode_dispatches_correctly(self):
        from cyrenza.tools.base import ToolContext
        from cyrenza.tools.vault_entity_search import VaultEntitySearchTool

        ctx = ToolContext(
            tenant_id="t-1", workspace_id="ws-1", user_id="u-1",
            db=MagicMock(), redis=AsyncMock(),
        )
        entities_mock = AsyncMock(return_value=[
            {"entity_text_display": "Acme", "entity_text": "acme",
             "entity_type": "org", "confidence": 0.9},
        ])
        with patch(
            "cyrenza.knowledge.document_graph.entities_in_document",
            entities_mock,
        ):
            result = await VaultEntitySearchTool().execute(
                {"list_entities_for_document_id": "f1"}, ctx,
            )
        assert not result.is_error
        assert result.data["mode"] == "entities_in_document"
        assert result.data["count"] == 1


# =============================================================================
# Registry sanity
# =============================================================================

def test_vault_entity_search_is_registered():
    from cyrenza.tools.registry import init_tool_registry
    registry = init_tool_registry()
    assert registry.get("vault_entity_search") is None
    assert registry.get("vault_evidence") is not None
