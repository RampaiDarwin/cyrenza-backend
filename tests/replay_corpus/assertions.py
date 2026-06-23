"""Structural assertions for replay corpus outputs.

Two assertion tiers:

* :func:`assert_replay_smoke` — structural only. Does NOT require
  specific-industry routing (since smoke runs with deterministic
  stub embeddings, which can't reliably recreate semantic industry
  clustering against the real agent set). Catches crashes, broken
  imports, missing agent definitions, routing latency blowups.

* :func:`assert_replay_full` — everything smoke checks plus the
  specific ``routed_industry`` / ``routed_agent_id`` assertions.
  Nightly only — runs with real LLM routing, which reliably
  matches semantic industry.

We deliberately avoid verbatim-text checks because LLM output is
stochastic; drift in prose style shouldn't fail the replay suite.
Quality-of-response checks belong in ``tests/quality_beats/``.
"""

from __future__ import annotations

from .loader import Fixture, ReplayResult

# Tool-category vocabulary. Each fixture's ``required_tool_categories``
# is a list of these slugs; we check that the routed agent has at
# least one tool in each requested category.
TOOL_CATEGORIES: dict[str, frozenset[str]] = {
    "vault": frozenset({
        "vault_search", "vault_fetch_file", "vault_fetch_chunks",
        "vault_fetch_folder", "vault_analyze_folder",
    }),
    "artifact": frozenset({
        "create_artifact",
    }),
    "rag": frozenset({
        "vault_search",
    }),
    "batch": frozenset({
        "batch_process",
    }),
    "web": frozenset({
        "web_search",
    }),
    "delegate": frozenset({
        "delegate_agent",
    }),
    "extract": frozenset({
        "document_extract",
    }),
    "calc": frozenset({
        "calculator",
    }),
}


def _tool_ids_of(result: ReplayResult) -> frozenset[str]:
    return frozenset(result.agent_tool_ids or [])


def _assert_structural(fixture: Fixture, result: ReplayResult) -> None:
    """Assertions that must hold on both smoke and full tiers."""
    fid = fixture.id

    # Hard stop: if the router raised, nothing else can be asserted.
    assert result.error is None, (
        f"[{fid}] routing raised: {result.error}"
    )

    # Router actually selected an agent.
    assert result.routed_agent_id is not None, (
        f"[{fid}] routing returned no agent_id"
    )
    assert result.routed_industry is not None, (
        f"[{fid}] routing returned no industry"
    )

    exp = fixture.expected

    if exp.min_input_chars is not None:
        # Meta-check: fixture input is rich enough to exercise routing.
        # Catches accidental fixture truncation.
        assert len(fixture.input_text) >= exp.min_input_chars, (
            f"[{fid}] fixture input shorter than declared minimum"
        )

    if exp.max_routing_latency_ms is not None:
        assert result.routing_latency_ms <= exp.max_routing_latency_ms, (
            f"[{fid}] routing took {result.routing_latency_ms:.1f} ms "
            f"(budget {exp.max_routing_latency_ms:.1f} ms)"
        )


def assert_replay_smoke(fixture: Fixture, result: ReplayResult) -> None:
    """Smoke-tier assertions: routing completes cleanly, an agent was
    selected, latency is under budget. Does NOT require a specific
    industry match — that's a full-tier assertion (needs real LLM)."""
    _assert_structural(fixture, result)


def assert_replay_full(fixture: Fixture, result: ReplayResult) -> None:
    """Full-tier assertions: everything smoke checks, plus specific
    industry / agent routing and tool-category requirements. Nightly
    tier runs with real LLM so semantic routing is reliable."""
    _assert_structural(fixture, result)
    fid = fixture.id
    exp = fixture.expected

    if exp.routed_industry is not None:
        assert result.routed_industry == exp.routed_industry, (
            f"[{fid}] expected routed_industry={exp.routed_industry}, "
            f"got {result.routed_industry}"
        )

    if exp.routed_agent_id is not None:
        assert result.routed_agent_id == exp.routed_agent_id, (
            f"[{fid}] expected routed_agent_id={exp.routed_agent_id}, "
            f"got {result.routed_agent_id}"
        )

    if exp.required_tool_categories:
        agent_tools = _tool_ids_of(result)
        for cat in exp.required_tool_categories:
            allowed = TOOL_CATEGORIES.get(cat)
            assert allowed is not None, (
                f"[{fid}] unknown tool category '{cat}' — "
                f"valid: {sorted(TOOL_CATEGORIES.keys())}"
            )
            assert agent_tools & allowed, (
                f"[{fid}] routed agent lacks any tool in category "
                f"'{cat}' (needed one of {sorted(allowed)}, "
                f"got {sorted(agent_tools)})"
            )


# Backwards-compatible alias — historical callers used assert_replay
# as the single entry-point. New callers should pick the tier they
# want explicitly.
def assert_replay(fixture: Fixture, result: ReplayResult) -> None:
    """Default tier = smoke. Kept for backwards compatibility."""
    assert_replay_smoke(fixture, result)
