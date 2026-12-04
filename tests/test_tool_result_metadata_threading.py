"""Tests for T12.P1 — tool-result metadata threading (closes D3).

The Web Sources appendix should render
"Domain + title + date". Before this phase the rendered text said
only "reuters.com (accessed 2026-04-18)" — the title was carried by
market evidence but once lost its metadata between the domain action and renderer.

This test suite covers:
  * ToolContext.tool_results_this_turn compact dict is populated.
  * _compact_tool_result_for_turn_log projects market_data and
    vault_evidence results into compact evidence records.
  * Registry.execute accepts + forwards tool_results_this_turn.
  * create_artifact._build_web_source_metadata collapses the turn
    log into a url_hash → metadata map; later entries win on
    collision (a later source read enriches its earlier search result).
  * RenderSpec.web_source_metadata field default + threading through
    every renderer.
  * Every renderer shows title + URL when metadata is present,
    falls back to domain + accessed_date when it isn't.
"""

from __future__ import annotations

import pytest

from cyrenza.pipeline.stream import _compact_tool_result_for_turn_log
from cyrenza.tools.artifact_renderers import RENDERERS, RenderSpec
from cyrenza.tools.artifact_renderers._provenance_text import (
    apply_provenance_text_pass,
)


class TestToolContextField:
    """The new tool_results_this_turn field must exist, default to
    an empty dict, and be mutable per turn."""

    def test_field_exists_and_defaults_empty(self):
        from cyrenza.tools.base import ToolContext
        ctx = ToolContext(
            tenant_id="t", user_id="u", workspace_id="w",
            db=None, redis=None,  # type: ignore[arg-type]
        )
        assert hasattr(ctx, "tool_results_this_turn")
        assert ctx.tool_results_this_turn == {}

    def test_is_mutable_dict(self):
        from cyrenza.tools.base import ToolContext
        ctx = ToolContext(
            tenant_id="t", user_id="u", workspace_id="w",
            db=None, redis=None,  # type: ignore[arg-type]
        )
        ctx.tool_results_this_turn["market_data"] = [{"url_hash": "abc"}]
        assert ctx.tool_results_this_turn["market_data"][0]["url_hash"] == "abc"


class TestCompactProjection:
    """_compact_tool_result_for_turn_log projects a full tool result
    dict into the compact shape downstream tools need to join. Per
    D8 it's ~5-7 fields, never the full payload."""

    def test_market_search_projection(self):
        data = {
            "query": "q",
            "results": [
                {
                    "url": "https://www.reuters.com/article/fed",
                    "title": "Fed Holds Rates Steady",
                    "snippet": "The Federal Reserve...",
                    "date": "2026-04-17",
                    "domain": "reuters.com",
                    "trust_tier": 1,
                    "citation_marker": "[WEB:abc:reuters.com:2026-04-18]",
                },
                {
                    "url": "https://example.com/x",
                    "title": "Other",
                    "domain": "example.com",
                },
            ],
        }
        out = _compact_tool_result_for_turn_log("market_data", data)
        assert len(out) == 2
        # Row 1 projection carries the join key + display fields.
        row1 = out[0]
        assert "url_hash" in row1
        assert row1["url"] == "https://www.reuters.com/article/fed"
        assert row1["title"] == "Fed Holds Rates Steady"
        assert row1["published_at"] == "2026-04-17"
        assert row1["domain"] == "reuters.com"
        assert row1["trust_tier"] == 1
        # citation_marker is NOT projected — it's a full-payload
        # field the renderer doesn't need.
        assert "citation_marker" not in row1

    def test_market_search_skips_rows_without_url(self):
        data = {
            "results": [
                {"url": "https://a.com/x", "title": "A"},
                {"url": "", "title": "no-url"},
                {"title": "missing key"},
            ],
        }
        out = _compact_tool_result_for_turn_log("market_data", data)
        # Only the one with a real URL survives — it's the only
        # entry the downstream join could ever hit.
        assert len(out) == 1
        assert out[0]["title"] == "A"

    def test_market_source_read_projection(self):
        data = {
            "url": "https://example.com/page",
            "title": "Deep Article",
            "text": "full content" * 100,
            "domain": "example.com",
            "published_at": "2026-04-15",
        }
        out = _compact_tool_result_for_turn_log("market_data", data)
        assert len(out) == 1
        assert out[0]["title"] == "Deep Article"
        # Snippet is truncated from the full text (D8: ~400 bytes).
        assert len(out[0]["snippet"]) <= 500

    def test_market_data_search_projection(self):
        data = {
            "results": [{
                "url": "https://example.com/market",
                "title": "Cape Town retail market",
                "snippet": "Vacancy and rental evidence.",
                "domain": "example.com",
                "date": "2026-08-20",
            }],
        }
        out = _compact_tool_result_for_turn_log("market_data", data)
        assert len(out) == 1
        assert out[0]["title"] == "Cape Town retail market"
        assert out[0]["url_hash"]

    def test_market_structured_fact_projection(self):
        data = {
            "results": [{
                "url": "https://example.com/market",
                "title": "Cape Town retail vacancy",
                "snippet": "Vacancy was 5.2%.",
                "domain": "example.com",
                "fact_marker": "[FACT:abc123def456:example.com:answer_box]",
            }],
        }
        out = _compact_tool_result_for_turn_log("market_data", data)
        assert out[0]["fact_id"] == "abc123def456"
        assert out[0]["kind"] == "answer_box"
        assert out[0]["fact_text"] == "Vacancy was 5.2%."

    def test_market_data_read_source_projection(self):
        data = {
            "url": "https://example.com/market",
            "title": "Cape Town retail market",
            "text": "Detailed public market evidence.",
            "domain": "example.com",
            "published_at": "2026-08-20",
        }
        out = _compact_tool_result_for_turn_log("market_data", data)
        assert len(out) == 1
        assert out[0]["snippet"] == "Detailed public market evidence."

    def test_market_data_costar_projection(self):
        data = {
            "source": "paid",
            "items": [{
                "title": "Atlantic Quarter",
                "url": "https://costar.com/property/atlantic-quarter",
                "snippet": "Retail property profile.",
                "citation_marker": "[COSTAR:atlantic-quarter:2026-08-21]",
            }],
        }
        out = _compact_tool_result_for_turn_log("market_data", data)
        assert out == [{
            "provider": "costar",
            "resource_id": "atlantic-quarter",
            "qualifier": "2026-08-21",
            "display_name": "Atlantic Quarter",
            "citation": "[COSTAR:atlantic-quarter:2026-08-21]",
            "url": "https://costar.com/property/atlantic-quarter",
            "snippet": "Retail property profile.",
            "fallback_reason": None,
        }]

    def test_firm_intelligence_verification_projection(self):
        out = _compact_tool_result_for_turn_log("firm_intelligence", {
            "verification_query": "industrial acquisition precedents",
            "verification_complete": True,
            "count": 2,
            "prior_artifact_count": 3,
            "records": [{"large": "payload"}],
            "prior_artifacts": [{"large": "payload"}],
        })
        assert out == [{
            "verification_query": "industrial acquisition precedents",
            "verification_complete": True,
            "record_count": 2,
            "prior_artifact_count": 3,
        }]

    def test_vault_evidence_search_projection(self):
        data = {
            "results": [{
                "chunk_id": "chunk-1",
                "file_id": "file-1",
                "filename": "Anchor Lease.pdf",
                "page": 12,
                "section_path": "Termination",
                "snippet": "Tenant may terminate on notice.",
            }],
        }
        out = _compact_tool_result_for_turn_log("vault_evidence", data)
        assert out == [{
            "chunk_id": "chunk-1",
            "source_file_id": "file-1",
            "filename": "Anchor Lease.pdf",
            "page": 12,
            "section_path": "Termination",
            "preview": "Tenant may terminate on notice.",
        }]

    def test_vault_evidence_read_file_projection(self):
        data = {
            "file_id": "file-1",
            "filename": "T-12.xlsx",
            "mode": "single_file",
            "content": "[SRC:file-1:file-1:0]\nfilename: T-12.xlsx\n\nRevenue 42,000,000",
        }
        out = _compact_tool_result_for_turn_log("vault_evidence", data)
        assert len(out) == 1
        assert out[0]["source_file_id"] == "file-1"
        assert out[0]["preview"] == "Revenue 42,000,000"

    def test_vault_evidence_query_scoped_projection(self):
        data = {
            "file_id": "file-1",
            "filename": "Anchor Lease.pdf",
            "mode": "query_scoped",
            "chunks": [{
                "chunk_id": "chunk-termination",
                "page": 18,
                "section_path": "Termination",
                "content": "Tenant has a year-three break right.",
            }],
        }
        out = _compact_tool_result_for_turn_log("vault_evidence", data)
        assert out == [{
            "chunk_id": "chunk-termination",
            "source_file_id": "file-1",
            "filename": "Anchor Lease.pdf",
            "page": 18,
            "section_path": "Termination",
            "preview": "Tenant has a year-three break right.",
        }]

    def test_multi_file_query_reads_keep_the_same_citation_metadata(self):
        source = {"file_id": "file-1", "filename": "Lease.pdf", "mode": "query_scoped",
                  "chunks": [{"chunk_id": "lease-chunk", "page": 12, "text": "Lease terms."}]}
        assert _compact_tool_result_for_turn_log("vault_evidence", {"files": [source]}) == [
            {"chunk_id": "lease-chunk", "source_file_id": "file-1", "filename": "Lease.pdf",
             "page": 12, "section_path": "", "preview": "Lease terms."}]

    @pytest.mark.parametrize("state", ["current", "stale", "running", "rejected", "flagged"])
    def test_current_table_citations_are_inspectable_without_stashing_a_grid(self, state):
        data = {"tabular_id": "table-one", "execution": {"status": "completed"},
                "cells": [{"execution_status": "running" if state == "running" else "completed",
                           "is_stale": state == "stale", "flag": "check" if state == "flagged" else None,
                           "review_status": "rejected" if state == "rejected" else "unreviewed",
                           "value": "Private full cell value must not be copied",
                           "provenance_sources": [{"filename": "Lease.pdf", "quoted_text": "Lease terms.",
                               "source_locator": {"vault_file_id": "file-1", "vault_file_version": 2, "page": 12}}]}]}
        out = _compact_tool_result_for_turn_log("tabular", data)
        assert out[0] == {"tabular_id": "table-one"}
        assert "Private full cell value" not in str(out)
        if state == "current":
            assert out[1] == {"chunk_id": "file-1", "source_file_id": "file-1",
                "filename": "Lease.pdf", "page": 0, "section_path": "whole document", "preview": "Lease terms."}
        else:
            assert len(out) == 1

    def test_unknown_tool_returns_empty(self):
        out = _compact_tool_result_for_turn_log("removed_tool", {"result": 42})
        assert out == []

    def test_malformed_input_returns_empty(self):
        assert _compact_tool_result_for_turn_log("market_data", None) == []
        assert _compact_tool_result_for_turn_log("market_data", "not a dict") == []

    def test_projection_fits_d8_budget(self):
        """D8 memory budget: a 10-turn conversation with 20 hits
        per turn must stay under 80KB. That's ~400B average per
        projection row. A single 20-row projection may go up to
        ~12KB when every row's title + snippet are maxed out
        (500B × 20 rows + JSON overhead ≈ 12KB); the budget is
        an AVERAGE over the turn, not a per-row maximum. This
        test pins the worst-case 20-row size to confirm we stay
        close to the budget."""
        import json
        data = {
            "results": [
                {
                    "url": f"https://example-{i}.com/path",
                    "title": "Some reasonably long title about rates and policy" * 3,
                    "snippet": "Snippet text " * 30,
                    "date": "2026-04-18",
                    "domain": f"example-{i}.com",
                    "trust_tier": 2,
                }
                for i in range(20)
            ],
        }
        out = _compact_tool_result_for_turn_log("market_data", data)
        size = len(json.dumps(out).encode("utf-8"))
        # Worst-case 20 rows with maxed-out fields: ~12KB.
        # Typical workload (shorter titles, shorter snippets) runs
        # closer to 6-8KB. 15KB is a generous ceiling that catches
        # a regression (e.g., raw snippet uncapped).
        assert size < 15_000, f"compact projection is {size} bytes; exceeds 15KB ceiling"

    def test_fields_are_capped(self):
        """Each row's title / snippet must be capped at 200 chars
        even when the upstream tool returned a 5KB blob."""
        data = {
            "results": [{
                "url": "https://a.com/x",
                "title": "A" * 5000,
                "snippet": "B" * 5000,
                "domain": "a.com",
            }],
        }
        out = _compact_tool_result_for_turn_log("market_data", data)
        assert len(out) == 1
        assert len(out[0]["title"]) <= 200
        assert len(out[0]["snippet"]) <= 200


class TestRegistryForwarding:
    """Registry.execute accepts the new tool_results_this_turn kwarg
    and forwards it into the ToolContext construction."""

    @pytest.mark.asyncio
    async def test_registry_forwards_turn_log(self, monkeypatch):
        from cyrenza.tools.base import BaseTool, ToolContext, ToolResult
        from cyrenza.tools.registry import ToolRegistry

        captured: dict = {}

        class _SpyTool(BaseTool):
            @property
            def name(self) -> str:
                return "_spy"

            @property
            def description(self) -> str:
                return "spy"

            @property
            def parameters(self) -> dict:
                return {"type": "object", "properties": {}}

            async def execute(self, args, ctx: ToolContext):
                captured["turn_log"] = ctx.tool_results_this_turn
                return ToolResult.success({})

        reg = ToolRegistry()
        reg.register(_SpyTool())

        turn_log = {"market_data": [{"url_hash": "abc", "title": "T"}]}
        await reg.execute(
            tool_id="_spy", args={},
            tenant_id="t", user_id="u", workspace_id="w",
            db=None, redis=None,
            tool_results_this_turn=turn_log,
            enforce_authorization=False,
        )
        assert captured["turn_log"] is turn_log

    @pytest.mark.asyncio
    async def test_registry_default_empty_when_unset(self):
        from cyrenza.tools.base import BaseTool, ToolContext, ToolResult
        from cyrenza.tools.registry import ToolRegistry

        captured: dict = {}

        class _SpyTool(BaseTool):
            @property
            def name(self) -> str:
                return "_spy2"

            @property
            def description(self) -> str:
                return "spy2"

            @property
            def parameters(self) -> dict:
                return {"type": "object", "properties": {}}

            async def execute(self, args, ctx: ToolContext):
                captured["turn_log"] = ctx.tool_results_this_turn
                return ToolResult.success({})

        reg = ToolRegistry()
        reg.register(_SpyTool())
        await reg.execute(
            tool_id="_spy2", args={},
            tenant_id="t", user_id="u", workspace_id="w",
            db=None, redis=None,
            enforce_authorization=False,
        )
        assert captured["turn_log"] == {}


class TestBuildWebSourceMetadata:
    """create_artifact._build_web_source_metadata collapses the
    turn log into a url_hash → metadata map for the renderer."""

    def test_empty_ctx_yields_empty_map(self):
        from cyrenza.tools.create_artifact import _build_web_source_metadata
        class _Ctx:
            tool_results_this_turn = {}
        assert _build_web_source_metadata(_Ctx()) == {}

    def test_later_market_evidence_enriches_earlier_result(self):
        from cyrenza.tools.create_artifact import _build_web_source_metadata

        class _Ctx:
            tool_results_this_turn = {
                "market_data": [
                    {
                        "url_hash": "abc123",
                        "url": "https://a.com/1",
                        "title": "snippet-title",
                        "domain": "a.com",
                    },
                    {
                        "url_hash": "abc123",
                        "url": "https://a.com/1",
                        "title": "richer-title-from-fetch",
                        "domain": "a.com",
                    },
                ],
            }

        out = _build_web_source_metadata(_Ctx())
        # Later rows win, so a source read can enrich the earlier search row.
        assert out["abc123"]["title"] == "richer-title-from-fetch"

    def test_drops_rows_without_url_hash(self):
        from cyrenza.tools.create_artifact import _build_web_source_metadata

        class _Ctx:
            tool_results_this_turn = {
                "market_data": [
                    {"url_hash": "", "title": "no-key"},
                    {"title": "missing"},
                    {"url_hash": "good", "url": "https://x.com", "title": "ok"},
                ],
            }

        out = _build_web_source_metadata(_Ctx())
        assert "good" in out
        assert out["good"]["title"] == "ok"
        assert len(out) == 1

    def test_non_dict_row_ignored(self):
        from cyrenza.tools.create_artifact import _build_web_source_metadata

        class _Ctx:
            tool_results_this_turn = {
                "market_data": [
                    "not a dict",
                    {"url_hash": "a", "title": "valid"},
                ],
            }

        out = _build_web_source_metadata(_Ctx())
        assert "a" in out

    def test_returns_empty_on_attr_error(self):
        """Missing tool_results_this_turn attribute → empty map,
        no raise."""
        from cyrenza.tools.create_artifact import _build_web_source_metadata

        class _BareCtx:
            pass

        assert _build_web_source_metadata(_BareCtx()) == {}


class TestRenderSpecField:
    def test_default_empty(self):
        spec = RenderSpec(title="t", content="c")
        assert spec.web_source_metadata == {}


class TestRenderersShowTitle:
    """Every renderer's Web Sources section must show title + URL
    when metadata is present and fall back to domain + access date
    otherwise."""

    TEXT = "Per Reuters [WEB:3f1c3b95dec2:reuters.com:2026-04-18], the Fed held rates."
    META = {
        "3f1c3b95dec2": {
            "url": "https://www.reuters.com/article/fed-holds",
            "title": "Fed Holds Rates Steady",
            "published_at": "2026-04-17",
        }
    }

    def test_markdown_with_metadata(self):
        out = RENDERERS["markdown"].render(RenderSpec(
            title="T", content=self.TEXT, web_source_metadata=self.META,
        )).decode("utf-8")
        assert "Fed Holds Rates Steady" in out
        assert "https://www.reuters.com/article/fed-holds" in out
        # Markdown link shape: [title](url)
        assert "[Fed Holds Rates Steady](https://www.reuters.com/article/fed-holds)" in out

    def test_markdown_without_metadata_falls_back(self):
        out = RENDERERS["markdown"].render(RenderSpec(
            title="T", content=self.TEXT, web_source_metadata={},
        )).decode("utf-8")
        assert "Fed Holds Rates Steady" not in out
        assert "accessed 2026-04-18" in out

    def test_html_with_metadata(self):
        out = RENDERERS["html"].render(RenderSpec(
            title="T", content=self.TEXT, web_source_metadata=self.META,
        )).decode("utf-8")
        assert 'href="https://www.reuters.com/article/fed-holds"' in out
        assert "Fed Holds Rates Steady" in out
        # D3 policy: URL lives in hover (href) — not inline text.
        assert 'web-title' in out

    def test_html_anchor_has_noopener(self):
        """External links in the FE should carry rel='noopener
        noreferrer' as a defense-in-depth measure."""
        out = RENDERERS["html"].render(RenderSpec(
            title="T", content=self.TEXT, web_source_metadata=self.META,
        )).decode("utf-8")
        assert 'rel="noopener noreferrer"' in out

    def test_docx_pdf_text_pass_with_metadata(self):
        out = apply_provenance_text_pass(
            self.TEXT, render_format="docx",
            web_source_metadata=self.META,
        )
        assert "Fed Holds Rates Steady" in out
        assert "2026-04-17" in out  # published_at, not accessed

    def test_docx_pdf_text_pass_fallback(self):
        out = apply_provenance_text_pass(
            self.TEXT, render_format="docx",
        )
        assert "Fed Holds Rates Steady" not in out
        assert "accessed 2026-04-18" in out

    def test_missing_key_still_falls_back(self):
        """If the url_hash in content doesn't hit the metadata
        map (e.g. it came from a prior turn), render the safe
        domain + date fallback for that one row."""
        mixed_text = (
            "Known [WEB:3f1c3b95dec2:reuters.com:2026-04-18]. "
            "Orphan-ish [WEB:ffff00001111:bloomberg.com:2026-04-18]."
        )
        out = RENDERERS["markdown"].render(RenderSpec(
            title="T", content=mixed_text, web_source_metadata=self.META,
        )).decode("utf-8")
        # First row has title (hit); second row falls back.
        assert "Fed Holds Rates Steady" in out
        assert "bloomberg.com (accessed 2026-04-18)" in out
