"""Tests for Phase C batch-routing guardrails (Tranche 6, updated Tranche 7).

Tranche 7 split ``vault_fetch`` into three tools; loop detection now
counts ``vault_fetch_file`` only. ``vault_fetch_chunks`` (query-scoped)
and ``vault_fetch_folder`` (fan-out) are intentional compound
operations and never contribute to the loop count.
"""

from __future__ import annotations

from cyrenza.pipeline.tool_routing import (
    LOOP_HARD_CEILING,
    LOOP_SOFT_WARN,
    LOOP_TARGET_TOOL,
    RoutingDecision,
    build_routing_nudge_system_message,
    detect_loop_pattern,
    should_refuse_loop,
)


def _call(name: str, **input_args) -> dict:
    return {"id": name + "-id", "name": name, "input": input_args}


def test_loop_target_is_vault_fetch_file():
    assert LOOP_TARGET_TOOL == "vault_fetch_file"


def test_no_nudge_below_threshold():
    history = [_call(LOOP_TARGET_TOOL, file_id=f"f{i}") for i in range(3)]
    decision = detect_loop_pattern(history, LOOP_TARGET_TOOL)
    assert not decision.should_warn
    assert not decision.should_refuse


def test_nudge_at_soft_threshold():
    history = [_call(LOOP_TARGET_TOOL, file_id=f"f{i}")
               for i in range(LOOP_SOFT_WARN)]
    decision = detect_loop_pattern(history, LOOP_TARGET_TOOL)
    assert decision.should_warn
    assert not decision.should_refuse
    assert "batch_process" in decision.nudge_message.lower()


def test_refuse_at_hard_ceiling():
    history = [_call(LOOP_TARGET_TOOL, file_id=f"f{i}")
               for i in range(LOOP_HARD_CEILING)]
    decision = detect_loop_pattern(history, LOOP_TARGET_TOOL)
    assert decision.should_refuse
    assert "loop detected" in decision.error_message.lower()
    assert "batch_process" in decision.error_message.lower()


def test_chunks_calls_do_not_count():
    """vault_fetch_chunks is query-scoped compound work; it shouldn't
    contribute to the single-file loop count."""
    history = [_call("vault_fetch_chunks", file_id=f"f{i}", query="Q")
               for i in range(15)]
    decision = detect_loop_pattern(history, LOOP_TARGET_TOOL)
    assert not decision.should_warn
    assert not decision.should_refuse


def test_folder_calls_do_not_count():
    """vault_fetch_folder is one-call-many-files fan-out; not a loop."""
    history = [_call("vault_fetch_folder", folder_id=f"fld{i}")
               for i in range(15)]
    decision = detect_loop_pattern(history, LOOP_TARGET_TOOL)
    assert not decision.should_warn
    assert not decision.should_refuse


def test_other_tools_not_counted():
    """Loop detection only fires on vault_fetch_file — vault_search is independent."""
    history = [_call("vault_search", query="x") for _ in range(20)]
    decision = detect_loop_pattern(history, LOOP_TARGET_TOOL)
    assert not decision.should_warn
    assert not decision.should_refuse


def test_upcoming_is_not_target_never_fires():
    history = [_call(LOOP_TARGET_TOOL, file_id=f"f{i}") for i in range(20)]
    decision = detect_loop_pattern(history, "vault_search")
    assert not decision.should_warn
    assert not decision.should_refuse


def test_should_refuse_loop_shim_agrees():
    history = [_call(LOOP_TARGET_TOOL, file_id=f"f{i}")
               for i in range(LOOP_HARD_CEILING)]
    assert should_refuse_loop(history, LOOP_TARGET_TOOL, {"file_id": "fN"})
    # Other tools never refused.
    assert not should_refuse_loop(history, "vault_search", {"query": "q"})
    assert not should_refuse_loop(
        history, "vault_fetch_folder", {"folder_id": "fld"},
    )


def test_nudge_message_content():
    msg = build_routing_nudge_system_message(
        tool_name=LOOP_TARGET_TOOL, count=7,
    )
    assert LOOP_TARGET_TOOL in msg
    assert "7" in msg
    assert "batch_process" in msg


def test_thresholds_stable():
    """Pin thresholds for ops docs + dashboards."""
    assert LOOP_SOFT_WARN == 5
    assert LOOP_HARD_CEILING == 10


def test_routing_decision_dataclass_fields():
    d = RoutingDecision(
        tool_name="x", call_count=0,
        should_warn=False, should_refuse=False,
    )
    assert d.nudge_message == ""
    assert d.error_message == ""


def test_mixed_history_counts_only_single_file_target():
    """Mixed history — only vault_fetch_file calls count."""
    history = (
        [_call(LOOP_TARGET_TOOL, file_id=f"f{i}") for i in range(6)]
        + [_call("vault_fetch_chunks", file_id="fQ", query="q")]
        + [_call("vault_fetch_folder", folder_id="fld")]
    )
    decision = detect_loop_pattern(history, LOOP_TARGET_TOOL)
    # 6 single-file calls (past 5) — should warn.
    assert decision.should_warn
    assert decision.call_count == 6


def test_nudge_injected_in_prompt_copy():
    """The Phase C stream plumbing injects the nudge as a text block
    into the next user message — grep-level verification that the
    pipeline still references the nudge variable.

    STALE (fixed): the per-round tool-execution plumbing (including the
    routing-nudge injection) was extracted from ``stream.py`` into the
    sibling ``_tool_execution.py`` module (PR-S1), and the internal
    variable lost its leading underscore (``_pending_routing_nudge`` ->
    ``pending_routing_nudge``). Grep the module that now owns the
    plumbing with the current symbol names.
    """
    from pathlib import Path
    src = Path("cyrenza/pipeline/_tool_execution.py").read_text()
    assert "pending_routing_nudge" in src
    assert "tool_loop_nudge_injected" in src
    assert "tool_loop_hard_refuse" in src
