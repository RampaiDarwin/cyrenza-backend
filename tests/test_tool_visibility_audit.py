"""2026-05-11 — pin the user-visibility classification for all tools.

This is a tripwire test. If anyone adds a new tool, they must set its
``user_visible`` flag intentionally. The default is True (visible),
matching ``BaseTool`` default; this test enforces the curated lists
below so a misclassification on a new tool gets caught in CI.

Performance product principle: agents should be FELT, not announced.
Tool chips that don't carry evidence the user trusts (vault reads,
web searches, domain provider queries, document extraction, batch
processing, artifact generation) are noise. Internal mechanisms
(firm_knowledge_check, remember, calculator,
delegate_agent, control-flow signals) should surface in the response
quality, not as performative working-log chips.
"""
from __future__ import annotations

from cyrenza.tools.registry import get_tool_registry

# Tools whose chips SHOULD surface — external evidence + the user's
# own documents + long-running operations + deliverables.
EXPECTED_VISIBLE: frozenset[str] = frozenset({
    # Vault — the firm's library; user wants to see the agent reading it
    "vault_fetch_file",
    "vault_fetch_chunks",
    "vault_fetch_folder",
    "vault_search",
    "vault_analyze_folder",
    "vault_analyze_corpus",
    "vault_corpus_cluster_details",
    "vault_entity_search",
    # Web — user wants to see what sites the agent hit
    "web_search",
    "web_fetch_url",
    # Domain providers — external data, same trust signal as web
    "capiq_query",
    "westlaw_query",
    "costar_query",
    # Vault + firm corpus (cross-source) — same trust signal as
    # vault_search: the user wants to see the agent searching their own
    # library. Its working-log chip carries a source-mix preview
    # ("12 hits · 4 artifact · 3 connector · 3 vault"), which is exactly
    # the evidence a visible chip should surface.
    "firm_knowledge_corpus_search",
    # Reading the user's own documents
    "document_extract",
    # Long-running multi-doc operation; progress matters
    "batch_process",
    # The deliverable IS the chip
    "create_artifact",
    # Deterministic CRE underwriting model — produces a live-formula XLSX
    # workbook (a deliverable, same trust category as create_artifact).
    # The user wants to see "Building underwriting model…" as it runs.
    "build_underwriting_model",
})


# Tools whose chips should NOT surface — internal mechanisms whose
# effect is felt in the agent's output, not announced mid-stream.
EXPECTED_SILENT: frozenset[str] = frozenset({
    # Firm memory verification — Verification-Before-Denial mechanism
    "firm_knowledge_check",
    # Memory write — surfaces on recall, not on save
    "remember",
    # Proactive setup — the watcher firing IS the surface
    "create_watcher",
    # Agent-to-agent coordination — CONSULT citations carry the surface
    "delegate_to_agent",
    # Internal computation — the number is the surface
    "calculator",
    # Internal state writes — matter panel is the surface
    "update_matter_workplan",
    # Phase D (2026-05-15) — dialogue-control tools. The affordance the
    # FE renders (choice / upload / next-step button) IS the surface —
    # rendering a chip alongside the affordance would clutter the
    # working log without adding signal.
    "ask_user",
    "present_options",
    "pause_at_checkpoint",
    "propose_next_step",
    "request_vault_upload",
    # Phase D (2026-05-15) — ``declare_multi_stage_plan`` and
    # ``declare_incomplete`` were demoted from the tool registry. They
    # remain as importable classes in ``cyrenza.tools.dynamic_response``
    # for the legacy [PLAN:...]/[INCOMPLETE:...] marker handler path
    # but are no longer registered, so the visibility audit doesn't
    # need to classify them.
})


def test_all_expected_visible_tools_are_visible():
    registry = get_tool_registry()
    missing = []
    misconfigured = []
    for name in EXPECTED_VISIBLE:
        if name not in registry._tools:
            missing.append(name)
            continue
        if not registry.is_user_visible(name):
            misconfigured.append(name)
    assert not missing, f"Tools not registered: {sorted(missing)}"
    assert not misconfigured, (
        f"Tools that should be VISIBLE are marked silent: "
        f"{sorted(misconfigured)}"
    )


def test_all_expected_silent_tools_are_silent():
    registry = get_tool_registry()
    missing = []
    misconfigured = []
    for name in EXPECTED_SILENT:
        if name not in registry._tools:
            missing.append(name)
            continue
        if registry.is_user_visible(name):
            misconfigured.append(name)
    assert not missing, f"Tools not registered: {sorted(missing)}"
    assert not misconfigured, (
        f"Tools that should be SILENT are marked visible (would "
        f"emit performative chips to the user): {sorted(misconfigured)}"
    )


def test_every_registered_tool_is_classified():
    """Tripwire: every registered tool MUST be in one of the curated
    lists above. Adding a new tool means deciding visibility on
    purpose — there is no implicit default.
    """
    registry = get_tool_registry()
    classified = EXPECTED_VISIBLE | EXPECTED_SILENT
    unclassified = sorted(set(registry._tools.keys()) - classified)
    assert not unclassified, (
        "New tools registered without a visibility classification. "
        "Add each to EXPECTED_VISIBLE (chip surfaces to user) or "
        "EXPECTED_SILENT (internal mechanism, no chip) in "
        f"tests/test_tool_visibility_audit.py: {unclassified}"
    )


def test_registry_lookup_is_failsafe():
    """Unknown tool names default to visible. We never want a typo or
    a stale name to silently suppress a real tool's chip.
    """
    registry = get_tool_registry()
    assert registry.is_user_visible("not_a_real_tool") is True
    assert registry.is_user_visible("") is True
