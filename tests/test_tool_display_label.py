"""Per-tool display-label coverage.

The FE renders ``display_label`` directly as a working-log bullet (Harvey
style: "Searching the web for X", "Drafting docx: X", "Consulting Y").
Drift on these strings is a UX regression — locked here so renaming a
tool or adjusting an input key does not silently rebrand the bullets.
"""
from __future__ import annotations

import json

import pytest

from cyrenza.pipeline.events import (
    tool_executing_event,
    tool_result_event,
)
from cyrenza.pipeline.tool_display import make_tool_display_label


# =============================================================================
# Per-tool happy-path label assertions (one per registered tool)
# =============================================================================


@pytest.mark.parametrize(
    "tool_name,args,expected_substring",
    [
        ("web_search", {"query": "closing conditions"}, "Searching the web for"),
        ("web_search", {"query": "10-K", "regulatory_only": True},
         "Searching regulatory sources"),
        ("web_fetch_url", {"url": "https://example.com/a"}, "Fetching"),
        ("vault_search", {"query": "RWI policy"}, "Searching vault for"),
        ("vault_fetch_file", {"file_id": "f-123"}, "Reading file"),
        ("vault_fetch_chunks", {"file_id": "f-1", "query": "indemnity"},
         "Reading f-1 for"),
        ("vault_fetch_folder", {"folder_id": "fld-1"}, "Reading folder"),
        ("vault_analyze_folder", {"folder_id": "fld-1", "instruction": "extract terms"},
         "Analysing folder"),
        ("vault_analyze_corpus", {"query": "Project Triton", "folder_ids": ["a", "b"]},
         "Analysing 2 folders"),
        ("vault_analyze_corpus", {"folder_ids": ["only-one"]}, "Analysing 1 folder"),
        ("vault_corpus_cluster_details", {"cluster_id": "c-7"},
         "Drilling into cluster"),
        ("vault_entity_search", {"entity_type": "matter", "entity_id": "m-7"},
         "Searching matter"),
        ("vault_search", {"query": "fairness opinion"}, "Searching vault for"),
        ("firm_knowledge_check", {"topic": "Aurora Holdings IP"},
         "Checking firm history for"),
        ("document_extract", {"file_id": "f-9"}, "Extracting content from"),
        ("create_artifact", {"title": "CMA — Sea Point", "format": "docx"},
         "Drafting docx:"),
        ("delegate_to_agent", {"to_agent_id": "reviewer-finance"}, "Consulting"),
        ("delegate_agent", {"to_agent_id": "reviewer-finance"}, "Consulting"),
        ("capiq_query", {"query": "Mercury Capital"}, "Querying Capital IQ for"),
        ("westlaw_query", {"query": "shareholder vote"}, "Searching Westlaw for"),
        ("costar_query", {"query": "Sea Point comps"}, "Searching CoStar for"),
        ("batch_process", {"file_ids": ["a", "b", "c"], "instruction": "extract"},
         "Processing 3 documents"),
        ("calculator", {"expression": "1 + 2"}, "Computing"),
        ("remember", {"kind": "preference", "entity": "Aurora"}, "Saving preference to memory"),
        ("create_watcher", {"name": "Project Triton"}, "Setting up watcher"),
    ],
)
def test_label_substrings(tool_name: str, args: dict, expected_substring: str) -> None:
    label = make_tool_display_label(tool_name, args)
    assert expected_substring in label, (
        f"{tool_name}({args!r}) → {label!r} missing {expected_substring!r}"
    )


# =============================================================================
# Defensive fallback paths
# =============================================================================


def test_unknown_tool_falls_back_to_humanised_name() -> None:
    """Unregistered tools must still produce a non-empty bullet."""
    label = make_tool_display_label("future_quantum_thing", {"x": 1})
    assert label
    assert "future" in label.lower() or "quantum" in label.lower()


def test_missing_input_args_falls_back_to_generic_prose() -> None:
    """Tools called with empty args must still produce a non-tool-id label."""
    cases = [
        ("web_search", "Searching the web"),
        ("vault_search", "Searching the vault"),
        ("create_artifact", "Drafting"),
        ("firm_knowledge_check", "Checking firm history"),
    ]
    for tool_name, expected in cases:
        label = make_tool_display_label(tool_name, {})
        assert expected in label, f"{tool_name}({{}}) → {label!r}"


def test_none_args_does_not_raise() -> None:
    """Defensive contract — None input degrades, never raises."""
    label = make_tool_display_label("web_search", None)  # type: ignore[arg-type]
    assert label  # falls back to generic "Searching the web"


def test_long_subjects_get_truncated() -> None:
    long_query = "a" * 500
    label = make_tool_display_label("web_search", {"query": long_query})
    assert "…" in label or len(label) < 200, f"unbounded label: {len(label)} chars"


def test_corrupt_input_does_not_raise() -> None:
    """Bad shapes must degrade — never crash the stream."""
    label = make_tool_display_label("vault_analyze_corpus", {"folder_ids": "not-a-list"})
    assert label  # fell back to generic prose


# =============================================================================
# SSE event integration — verifies display_label is on the wire
# =============================================================================


def _decode_sse(blob: bytes) -> dict:
    """Pull the data payload out of an SSE frame."""
    for line in blob.decode().splitlines():
        if line.startswith("data: "):
            return json.loads(line.removeprefix("data: "))
    raise AssertionError(f"no data line in SSE frame: {blob!r}")


def test_tool_executing_event_carries_display_label() -> None:
    ev = tool_executing_event(
        stream_id="s1", tool_use_id="t1",
        tool_name="web_search", input_args={"query": "M&A closing"},
    )
    payload = _decode_sse(ev.to_sse())
    assert payload["display_label"] == "Searching the web for “M&A closing”"


def test_tool_result_event_carries_display_label() -> None:
    ev = tool_result_event(
        stream_id="s1", tool_use_id="t1",
        tool_name="create_artifact",
        input_args={"title": "Closing Checklist", "format": "xlsx"},
        output="ok", is_error=False, execution_time_ms=12.0,
    )
    payload = _decode_sse(ev.to_sse())
    assert payload["display_label"] == "Drafting xlsx: Closing Checklist"


def test_executing_and_result_labels_match() -> None:
    """The bullet must remain stable from running → completed state."""
    args = {"query": "indemnity caps", "regulatory_only": False}
    ex = _decode_sse(tool_executing_event(
        stream_id="s1", tool_use_id="t1",
        tool_name="web_search", input_args=args,
    ).to_sse())
    rs = _decode_sse(tool_result_event(
        stream_id="s1", tool_use_id="t1",
        tool_name="web_search", input_args=args,
        output="x", is_error=False, execution_time_ms=1.0,
    ).to_sse())
    assert ex["display_label"] == rs["display_label"]


# =============================================================================
# Phase H.8 — agent narration_templates render server-side
# =============================================================================


class TestAgentNarrationTemplates:
    """The display_label honors per-agent narration_templates so each
    of the 160 specialists' voices show on the FE progress chip
    without the model having to narrate in prose."""

    def test_agent_template_overrides_generic_label(self):
        from cyrenza.pipeline.tool_display import make_tool_display_label
        templates = {
            "vault_fetch_folder": (
                "Fanning out across {folder} — portfolio artifacts."
            ),
        }
        label = make_tool_display_label(
            "vault_fetch_folder",
            {"folder_id": "Project Triton"},
            narration_templates=templates,
        )
        assert "Fanning out across Project Triton" in label
        assert "portfolio artifacts" in label

    def test_template_with_query_alias(self):
        from cyrenza.pipeline.tool_display import make_tool_display_label
        templates = {
            "vault_search": "Semantic search on {query} — methodology + governance.",
        }
        label = make_tool_display_label(
            "vault_search",
            {"query": "M&A integration playbook"},
            narration_templates=templates,
        )
        assert "Semantic search on M&A integration playbook" in label

    def test_template_with_missing_arg_falls_through_cleanly(self):
        """A template referencing {filename} when the call passes
        only file_id should render with file_id substituted via the
        alias map, not crash."""
        from cyrenza.pipeline.tool_display import make_tool_display_label
        templates = {
            "vault_fetch_file": "Reading {filename} in full.",
        }
        label = make_tool_display_label(
            "vault_fetch_file",
            {"file_id": "f-abc-123"},
            narration_templates=templates,
        )
        assert "Reading f-abc-123 in full." == label

    def test_no_template_uses_generic_default(self):
        from cyrenza.pipeline.tool_display import make_tool_display_label
        label = make_tool_display_label(
            "web_search",
            {"query": "demo"},
            narration_templates={},
        )
        assert "demo" in label
        # Generic per-tool registry default; no narration template ran.

    def test_template_with_unrecognized_placeholder_strips(self):
        """A template with an unexpected placeholder strips to empty
        and collapses the surrounding whitespace, rather than leaving
        a "…" artefact that earlier produced the ``across ……`` UX bug
        (see tool_display.py header — 2026-05-11)."""
        from cyrenza.pipeline.tool_display import make_tool_display_label
        templates = {
            "vault_search": "Searching for {nonexistent_field} now.",
        }
        label = make_tool_display_label(
            "vault_search",
            {"query": "x"},
            narration_templates=templates,
        )
        # The unknown placeholder is removed entirely; surrounding text
        # collapses cleanly. The trailing period is preserved (template
        # author's chosen terminator) — no auto-appended ``…``.
        assert "Searching for now." == label


# =============================================================================
# Phase H.8 wiring — tool_result_event also honors narration_templates so
# the running and completed bullets render the same agent-specific text.
# Regression for the FE bug "USED 7 SOURCES … Tool Tool Tool …" which
# stemmed from tool_result_event swap-replacing the agent label with the
# generic default once a tool finished.
# =============================================================================


class TestToolResultEventNarrationWiring:
    def test_tool_result_event_honors_narration_templates(self):
        templates = {
            "vault_fetch_folder": (
                "Fanning out across {folder} — portfolio artifacts."
            ),
        }
        ev = tool_result_event(
            stream_id="s1",
            tool_use_id="t1",
            tool_name="vault_fetch_folder",
            input_args={"folder_id": "Project Triton"},
            output="ok",
            is_error=False,
            execution_time_ms=42.0,
            narration_templates=templates,
        )
        payload = _decode_sse(ev.to_sse())
        assert payload["display_label"] == (
            "Fanning out across Project Triton — portfolio artifacts."
        )

    def test_executing_and_result_labels_match_with_narration(self):
        """Running and completed states must show the SAME agent
        bullet — the FE never swap-replaces mid-flight."""
        templates = {
            "vault_search": "Semantic search on {query} — methodology.",
        }
        args = {"query": "M&A integration"}
        ex = _decode_sse(tool_executing_event(
            stream_id="s1", tool_use_id="t1",
            tool_name="vault_search", input_args=args,
            narration_templates=templates,
        ).to_sse())
        rs = _decode_sse(tool_result_event(
            stream_id="s1", tool_use_id="t1",
            tool_name="vault_search", input_args=args,
            output="x", is_error=False, execution_time_ms=1.0,
            narration_templates=templates,
        ).to_sse())
        assert ex["display_label"] == rs["display_label"]
        assert "Semantic search on M&A integration" in ex["display_label"]

    def test_tool_result_event_without_narration_uses_generic(self):
        """Backward compat — call sites that don't pass
        narration_templates still produce the registry default."""
        ev = tool_result_event(
            stream_id="s1", tool_use_id="t1",
            tool_name="web_search", input_args={"query": "ipo guidance"},
            output="ok", is_error=False, execution_time_ms=5.0,
        )
        payload = _decode_sse(ev.to_sse())
        assert "ipo guidance" in payload["display_label"]
        assert "Searching the web" in payload["display_label"]


class TestPersistenceContract:
    """Phase H.8 — the FE post-completion render path reads
    ``MessageRow.tool_calls[i]`` (or the flattened ``/tool-calls``
    endpoint). For the bullets to stay readable after the turn ends,
    the executor must bake ``display_label`` onto each persisted tc
    entry. This test pins the field shape so a future refactor
    can't drop it.
    """

    def test_persisted_tc_entry_carries_display_label_field(self):
        """The conversations.py /tool-calls endpoint surfaces
        ``display_label`` from each persisted tc entry — verify the
        endpoint contract by inspecting the source."""
        from pathlib import Path
        src = Path(
            "cyrenza/routers/conversations.py"
        ).read_text()
        # The /tool-calls flattener must include display_label.
        assert '"display_label"' in src
        # Specifically inside the get_tool_calls handler.
        assert "tc.get(\"display_label\")" in src

    def test_executor_bakes_display_label_into_persisted_tc(self):
        """The executor must mutate tc with ``display_label`` so the
        post-completion render path can serve agent-specific bullets.
        This test inspects the source so a refactor that drops the
        bake-in step is caught even when no live pipeline test runs."""
        from pathlib import Path
        src = Path(
            "cyrenza/pipeline/_tool_execution.py"
        ).read_text()
        # Bake call must be present after tool execution.
        assert 'tc["display_label"]' in src
        # Must propagate narration_templates to the label render.
        assert "narration_templates=narration_templates" in src
