"""Tool-routing guardrails (Tranche 6 Phase C, updated in Tranche 7).

Three defensive layers that stop agents from stumbling into the
wrong tool for large-N document workflows:

* :func:`detect_loop_pattern` — inspects the current turn's tool-call
  history and returns a structured nudge when looping on
  ``vault_fetch_file``.
* :func:`should_refuse_loop` — True at the hard ceiling (11+ single-file
  fetches in one turn). Caller raises ``ToolResult.error``.
* :func:`build_routing_nudge_system_message` — composes the system
  message injected into the next round so the agent sees "hey, use
  batch_process instead."

All thresholds are module constants so they're easy to reference
from tests and operational docs.

**Tranche 7 change** — the old four-mode ``vault_fetch`` was split
into three tools (``vault_fetch_file``, ``vault_fetch_chunks``,
``vault_fetch_folder``). Loop detection now counts ``vault_fetch_file``
(and only that tool) — because it's the ONE that can degenerate into
a 100-file iteration. ``vault_fetch_chunks`` is intentional compound
work (query + top-K semantic) and ``vault_fetch_folder`` is fan-out
(one call, many files). Neither is a loop smell.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

# Thresholds. Documented in docs/operations/tool_routing_guardrails.md.
LOOP_SOFT_WARN = 5      # inject routing nudge on the next round
LOOP_HARD_CEILING = 10  # 11th call errors

# The tool whose repeat calls we monitor. Kept as a module constant
# so tests, docs, and ops tooling share one name.
LOOP_TARGET_TOOL = "vault_fetch_file"


@dataclass
class RoutingDecision:
    """Outcome of :func:`detect_loop_pattern` for one tool name."""
    tool_name: str
    call_count: int
    should_warn: bool           # inject a system nudge next round
    should_refuse: bool         # current call should return an error
    nudge_message: str = ""
    error_message: str = ""


def detect_loop_pattern(
    tool_calls: Iterable[dict[str, Any]],
    tool_name_of_next_call: str,
) -> RoutingDecision:
    """Given the turn's accumulated tool-call history and the name of
    the tool the agent is *about* to call, decide whether to nudge or
    refuse.

    ``tool_calls`` is the list the stream layer already maintains —
    each entry has at least ``{"name": str, "input": dict}``. We only
    care about ``vault_fetch_file`` for loop detection right now.
    """
    prior_single_file = sum(
        1 for tc in tool_calls if tc.get("name") == LOOP_TARGET_TOOL
    )

    if tool_name_of_next_call != LOOP_TARGET_TOOL:
        return RoutingDecision(
            tool_name=tool_name_of_next_call,
            call_count=prior_single_file,
            should_warn=False, should_refuse=False,
        )

    # This call would be the (prior_single_file + 1)th single-file fetch.
    upcoming = prior_single_file + 1
    if upcoming > LOOP_HARD_CEILING:
        return RoutingDecision(
            tool_name=LOOP_TARGET_TOOL,
            call_count=prior_single_file,
            should_warn=False, should_refuse=True,
            error_message=(
                f"Loop detected — {prior_single_file} single-file "
                f"vault_fetch_file calls already in this turn (hard "
                f"ceiling {LOOP_HARD_CEILING}). Use batch_process OR "
                "vault_analyze_folder OR vault_fetch_folder for "
                "multi-file analysis. Looping single-file fetches is "
                "both expensive and produces thin output."
            ),
        )

    if prior_single_file >= LOOP_SOFT_WARN:
        return RoutingDecision(
            tool_name=LOOP_TARGET_TOOL,
            call_count=prior_single_file,
            should_warn=True, should_refuse=False,
            nudge_message=build_routing_nudge_system_message(
                tool_name=LOOP_TARGET_TOOL, count=prior_single_file,
            ),
        )

    return RoutingDecision(
        tool_name=LOOP_TARGET_TOOL,
        call_count=prior_single_file,
        should_warn=False, should_refuse=False,
    )


def should_refuse_loop(
    tool_calls: Iterable[dict[str, Any]],
    tool_name: str,
    input_args: dict[str, Any],
) -> bool:
    """Convenience shim for the stream layer. True when the upcoming
    call should be refused with a routing-guard error."""
    if tool_name != LOOP_TARGET_TOOL:
        return False
    prior = sum(
        1 for tc in tool_calls if tc.get("name") == LOOP_TARGET_TOOL
    )
    return prior >= LOOP_HARD_CEILING


def build_routing_nudge_system_message(*, tool_name: str, count: int) -> str:
    """Compose the text inserted into the conversation as a system
    notice so the model sees the guidance in the next round."""
    return (
        "SYSTEM NOTICE (stream-layer routing guard):\n"
        f"You have invoked {tool_name} {count} times this turn. "
        "For bulk document analysis, use batch_process (or the "
        "vault_analyze_folder shortcut) instead — it plans, extracts, "
        "synthesises in one call. For semantically-scoped reads of "
        "ONE large file, use vault_fetch_chunks (file_id + query). "
        "For folder overviews, use vault_fetch_folder. Looping "
        "vault_fetch_file is inefficient and produces thin analysis."
    )
