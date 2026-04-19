"""Tier A3 — efficiency + quality tests.

Covers:

* ``coercion.coerce_value`` for every supported schema type.
* ``coercion.coerce_extracted_fields`` applied mid-extractor.
* Pre-extraction dedup via ``VaultFileRow.content_hash``:
  planner populates ``ExtractionPlan.dedup_groups``, extractor
  processes leader + copies to followers.
* Confidence-weighted completeness: single number ranks 80%-at-0.95
  above 100%-at-0.3.
"""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from cyrenza.tools.batch.coercion import (
    coerce_boolean,
    coerce_currency,
    coerce_date,
    coerce_extracted_fields,
    coerce_number,
    coerce_value,
)
from cyrenza.tools.batch.models import (
    DocumentCategory,
    DocumentRole,
    EXTRACTED_META_FIELDS,
    ExtractionPlan,
)
from cyrenza.tools.batch.planner import _compute_dedup_groups


# =============================================================================
# coercion — date
# =============================================================================

class TestCoerceDate:

    def test_iso_date_passthrough(self):
        assert coerce_date("2024-01-05") == "2024-01-05"

    def test_long_form_with_comma(self):
        assert coerce_date("January 5, 2024") == "2024-01-05"
        assert coerce_date("Jan 5, 2024") == "2024-01-05"

    def test_slash_separator(self):
        # The table prefers MM/DD/YYYY (US-first) since our examples
        # use that convention. This guards regression if someone flips
        # the table order.
        assert coerce_date("01/05/2024") == "2024-01-05"

    def test_quarter_notation(self):
        assert coerce_date("Q1 2024") == "2024-01-01"
        assert coerce_date("Q3 2024") == "2024-07-01"

    def test_invalid_returns_none(self):
        assert coerce_date("not a date") is None
        assert coerce_date("") is None
        assert coerce_date(None) is None


# =============================================================================
# coercion — currency
# =============================================================================

class TestCoerceCurrency:

    def test_dollar_with_commas(self):
        assert coerce_currency("$1,234.56") == Decimal("1234.56")

    def test_parenthesised_negative(self):
        assert coerce_currency("(1,234.56)") == Decimal("-1234.56")

    def test_million_suffix(self):
        assert coerce_currency("$5M") == Decimal("5000000")
        assert coerce_currency("5 million") == Decimal("5000000")

    def test_billion_suffix(self):
        assert coerce_currency("$2.5B") == Decimal("2500000000.0")

    def test_invalid_returns_none(self):
        assert coerce_currency("nonsense") is None


# =============================================================================
# coercion — number
# =============================================================================

class TestCoerceNumber:

    def test_plain_float(self):
        assert coerce_number("1234.56") == 1234.56

    def test_commas_and_percent(self):
        assert coerce_number("1,234.56%") == 1234.56

    def test_million_suffix(self):
        assert coerce_number("5M") == 5_000_000.0

    def test_parenthesised_negative(self):
        assert coerce_number("(42)") == -42.0

    def test_invalid_returns_none(self):
        assert coerce_number("abc") is None


# =============================================================================
# coercion — boolean
# =============================================================================

class TestCoerceBoolean:

    def test_english_tokens(self):
        assert coerce_boolean("yes") is True
        assert coerce_boolean("No") is False
        assert coerce_boolean("TRUE") is True
        assert coerce_boolean("0") is False

    def test_ambiguous_returns_none(self):
        assert coerce_boolean("maybe") is None
        assert coerce_boolean(2) is None


# =============================================================================
# coerce_value + coerce_extracted_fields
# =============================================================================

class TestCoerceExtractedFields:

    def test_schema_types_applied(self):
        schema = {
            "effective_date": "date",
            "revenue": "currency",
            "headcount": "number",
            "is_active": "boolean",
            "name": "string",
        }
        extracted = {
            "effective_date": "Jan 5, 2024",
            "revenue": "$1,234.56",
            "headcount": "1,000",
            "is_active": "yes",
            "name": "Acme Corp",
        }
        out, failures = coerce_extracted_fields(extracted, schema)
        assert out["effective_date"] == "2024-01-05"
        assert out["revenue"] == Decimal("1234.56")
        assert out["headcount"] == 1000.0
        assert out["is_active"] is True
        assert out["name"] == "Acme Corp"
        assert failures == []

    def test_failed_coercion_keeps_raw_and_reports_field(self):
        schema = {"effective_date": "date", "revenue": "currency"}
        extracted = {"effective_date": "soon", "revenue": "$1,000"}
        out, failures = coerce_extracted_fields(extracted, schema)
        assert out["effective_date"] == "soon"
        assert out["revenue"] == Decimal("1000")
        assert failures == ["effective_date"]

    def test_extras_not_in_schema_pass_through(self):
        schema = {"amount": "currency"}
        extracted = {"amount": "$5", "notes": "extra free text"}
        out, failures = coerce_extracted_fields(extracted, schema)
        assert out["amount"] == Decimal("5")
        assert out["notes"] == "extra free text"
        assert failures == []


# =============================================================================
# Dedup groups from VaultFileRow.content_hash
# =============================================================================

class TestDedupGroups:

    def _row(self, file_id: str, content_hash: str | None):
        row = MagicMock()
        row.id = file_id
        row.content_hash = content_hash
        return row

    def test_identical_hash_forms_group(self):
        rows = [
            self._row("f1", "hashA"),
            self._row("f2", "hashA"),
            self._row("f3", "hashB"),
        ]
        groups = _compute_dedup_groups(rows, {"f1", "f2", "f3"})
        assert groups == {"hashA": ["f1", "f2"]}

    def test_singleton_groups_omitted(self):
        rows = [
            self._row("f1", "hashA"),
            self._row("f2", "hashB"),
        ]
        assert _compute_dedup_groups(rows, {"f1", "f2"}) == {}

    def test_missing_content_hash_excluded(self):
        rows = [
            self._row("f1", None),
            self._row("f2", None),
            self._row("f3", "hashA"),
            self._row("f4", "hashA"),
        ]
        groups = _compute_dedup_groups(rows, {"f1", "f2", "f3", "f4"})
        assert groups == {"hashA": ["f3", "f4"]}

    def test_non_target_files_excluded(self):
        """Reference / context / linking docs don't need dedup."""
        rows = [
            self._row("f1", "hashA"),
            self._row("f2", "hashA"),
            self._row("ref", "hashA"),   # reference file — excluded
        ]
        groups = _compute_dedup_groups(rows, {"f1", "f2"})
        assert groups == {"hashA": ["f1", "f2"]}


# =============================================================================
# Extractor follower propagation
# =============================================================================

class TestExtractorFollowerPropagation:

    @pytest.mark.asyncio
    async def test_follower_copies_leader_result_without_second_llm_call(self):
        """f1 + f2 share a content_hash; the extractor runs once for f1
        and produces a matching DocumentResult for f2 by copy."""
        from unittest.mock import AsyncMock, patch

        from cyrenza.tools.batch.extractor import extract_all_documents

        plan = ExtractionPlan(
            categories=[DocumentCategory(
                category_id="contracts",
                display_name="Contracts",
                description="",
                file_ids=["f1", "f2", "f3"],
                extraction_schema={"party": "string"},
                role=DocumentRole.TARGET,
            )],
            total_documents=3,
            summary="3 docs",
            dedup_groups={"hashA": ["f1", "f2"]},
        )

        def _mk_row(fid):
            r = MagicMock()
            r.id = fid
            r.filename = f"{fid}.pdf"
            r.storage_path = f"/s/{fid}.pdf"
            r.document_type = "pdf"
            r.size_bytes = 10_000
            return r

        file_rows = {fid: _mk_row(fid) for fid in ("f1", "f2", "f3")}

        # Count LLM invocations via the provider.stream path.
        stream_call_count = {"n": 0}

        async def _fake_read(*_args, **_kwargs):
            return "document body"

        async def _fake_stream(*_args, **_kwargs):
            stream_call_count["n"] += 1
            # Yield a single text delta containing a minimal JSON payload.
            from cyrenza.llm.providers import BlockDelta
            yield BlockDelta(
                delta_type="text_delta",
                text='{"extracted_fields": {"party": "Acme"}, "confidence": {"party": 0.9}}',
            )

        fake_provider = MagicMock()
        fake_provider.stream = _fake_stream

        from cyrenza.llm.registry import ModelInfo
        fake_model = ModelInfo(
            model_id="fake", provider="anthropic", display_name="fake",
            context_window=200_000, max_output_tokens=8192,
            input_price_per_m=1.0, output_price_per_m=5.0,
        )

        with (
            patch(
                "cyrenza.vault.reader.read_file_content",
                new_callable=AsyncMock, side_effect=_fake_read,
            ),
            patch(
                "cyrenza.llm.registry.resolve_model",
                return_value=fake_model,
            ),
            patch(
                "cyrenza.llm.providers.get_provider",
                return_value=fake_provider,
            ),
        ):
            results = await extract_all_documents(
                plan=plan, file_rows=file_rows, agent_prompt="",
            )

        # f1, f3 hit the LLM (2 calls). f2 is a follower — no LLM call.
        assert stream_call_count["n"] == 2

        by_id = {r.file_id: r for r in results}
        assert len(results) == 3
        # Follower shares leader's extracted_data reference.
        assert by_id["f1"].extracted_data == by_id["f2"].extracted_data
        # f2's processing_time_ms is 0.0 (copy, not extraction).
        assert by_id["f2"].processing_time_ms == 0.0


# =============================================================================
# Confidence-weighted trust_score
# =============================================================================

class TestConfidenceWeightedCompleteness:

    @pytest.mark.asyncio
    async def test_high_confidence_beats_high_fill_rate(self):
        """Per A3 #11: populated 80% @ 0.95 confidence (0.76) ranks
        above populated 100% @ 0.3 confidence (0.30)."""
        from unittest.mock import AsyncMock, patch

        from cyrenza.tools.batch.extractor import extract_all_documents

        plan = ExtractionPlan(
            categories=[DocumentCategory(
                category_id="contracts",
                display_name="Contracts",
                description="",
                file_ids=["high_conf", "low_conf"],
                extraction_schema={"a": "string", "b": "string",
                                   "c": "string", "d": "string", "e": "string"},
                role=DocumentRole.TARGET,
            )],
            total_documents=2,
            summary="2 docs",
        )

        def _mk_row(fid):
            r = MagicMock()
            r.id = fid
            r.filename = f"{fid}.pdf"
            r.storage_path = f"/s/{fid}.pdf"
            r.document_type = "pdf"
            r.size_bytes = 10_000
            r.content_hash = None  # dedup disabled for this test
            return r

        file_rows = {fid: _mk_row(fid) for fid in ("high_conf", "low_conf")}

        async def _fake_read(*_args, **_kwargs):
            return "document body"

        # 80% populated @ 0.95 confidence per field.
        high_payload = (
            '{"extracted_fields": {"a":"x","b":"x","c":"x","d":"x"}, '
            '"confidence": {"a":0.95,"b":0.95,"c":0.95,"d":0.95}}'
        )
        # 100% populated @ 0.3 confidence per field.
        low_payload = (
            '{"extracted_fields": {"a":"x","b":"x","c":"x","d":"x","e":"x"}, '
            '"confidence": {"a":0.3,"b":0.3,"c":0.3,"d":0.3,"e":0.3}}'
        )
        payloads = iter([high_payload, low_payload])

        async def _fake_stream(*_args, **_kwargs):
            from cyrenza.llm.providers import BlockDelta
            yield BlockDelta(delta_type="text_delta", text=next(payloads))

        fake_provider = MagicMock()
        fake_provider.stream = _fake_stream

        from cyrenza.llm.registry import ModelInfo
        fake_model = ModelInfo(
            model_id="fake", provider="anthropic", display_name="fake",
            context_window=200_000, max_output_tokens=8192,
            input_price_per_m=1.0, output_price_per_m=5.0,
        )

        with (
            patch(
                "cyrenza.vault.reader.read_file_content",
                new_callable=AsyncMock, side_effect=_fake_read,
            ),
            patch(
                "cyrenza.llm.registry.resolve_model",
                return_value=fake_model,
            ),
            patch(
                "cyrenza.llm.providers.get_provider",
                return_value=fake_provider,
            ),
        ):
            results = await extract_all_documents(
                plan=plan, file_rows=file_rows, agent_prompt="",
            )

        by_id = {r.file_id: r for r in results}
        high = by_id["high_conf"]
        low = by_id["low_conf"]

        # 80% × 0.95 = 0.76 ; 100% × 0.3 = 0.30 — high_conf ranks above.
        assert high.completeness_score is not None
        assert low.completeness_score is not None
        assert high.completeness_score > low.completeness_score
        assert abs(high.completeness_score - 0.76) < 0.01
        assert abs(low.completeness_score - 0.30) < 0.01


# =============================================================================
# _coercion_failures is a meta field
# =============================================================================

class TestCoercionFailuresIsMeta:

    def test_coercion_failures_in_meta_set(self):
        """The _coercion_failures sibling key must not leak into the
        XLSX / stats layer as a data column."""
        assert "_coercion_failures" in EXTRACTED_META_FIELDS
