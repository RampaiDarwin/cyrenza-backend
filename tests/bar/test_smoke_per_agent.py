"""Gate 1 — Smoke.

Every registered agent must:

* Load cleanly from YAML (registry already enforces this at startup).
* Have a non-empty ``system_prompt`` after assembly through
  ``build_system_prompt``.
* Declare only tools that the tool registry can resolve.
* Declare ``produces`` consistent with the produces gate (delegated
  to ``tests/test_agent_produces_resolves.py``).

This is the fastest gate in the bar — pure registry + spec checks,
no LLM calls. Runs on every PR. Failure here means a broken agent
that should be pulled from production immediately.

Why we have a separate per-agent assertion (vs. the aggregate
registry load that already happens): when CI shipped a partial fix
for tool consolidation, agents can retain deleted tools in their
tools list. The aggregate "loaded N agents"
log doesn't fail CI; per-agent tool-resolution assertions DO.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from cyrenza.agents.registry import AgentRegistry
from cyrenza.tools.registry import get_tool_registry


# Tools that aren't user-callable but are valid agent declarations
# (control flow, dynamic-response signals, etc.). Agents listing
# these in their tools array are fine.
_ALLOWED_NON_REGISTRY_TOOLS: frozenset[str] = frozenset()


def _load_registry() -> AgentRegistry:
    """Load the production agent definitions for the smoke gate.

    Mirrors what happens at server startup but as a synchronous
    test fixture. Reuses the same definitions directory so every
    YAML the server would load is what the gate checks.
    """
    definitions_path = Path(__file__).parent.parent.parent / "cyrenza" / "agents" / "definitions"
    registry = AgentRegistry(str(definitions_path))
    registry.load()
    return registry


@pytest.fixture(scope="module")
def agent_registry() -> AgentRegistry:
    return _load_registry()


@pytest.fixture(scope="module")
def tool_registry():
    return get_tool_registry()


def _all_loaded_agent_ids(registry: AgentRegistry) -> list[str]:
    return sorted(a.agent_id for a in registry.list_all())


def test_at_least_one_agent_loaded(agent_registry: AgentRegistry):
    """Registry must load SOMETHING. Empty registry = production-down."""
    ids = _all_loaded_agent_ids(agent_registry)
    assert len(ids) > 0, "Agent registry loaded zero agents — production-down condition"


def test_every_agent_has_nonempty_system_prompt(agent_registry: AgentRegistry):
    """Each agent's spec must carry a substantive system_prompt."""
    failures: list[str] = []
    for agent in agent_registry.list_all():
        prompt = (agent.spec.get("system_prompt") or "").strip()
        if len(prompt) < 100:
            failures.append(
                f"{agent.agent_id}: system_prompt is {len(prompt)} chars "
                f"(min 100 required)"
            )
    assert not failures, (
        "Agents with empty / trivial system_prompt:\n  - "
        + "\n  - ".join(failures)
    )


def _extract_tool_name(entry) -> str:
    """The agent spec's ``tools`` list permits two shapes:

      * a bare string  — ``"vault_search"``
      * a dict carrying a ``tool_id`` (and optional config) —
        ``{"tool_id": "vault_search", "min_score": 0.4}``

    Both forms are valid; this helper normalises to the registry
    lookup key. Returns an empty string for any other shape, which
    the caller treats as a malformed declaration.
    """
    if isinstance(entry, str):
        return entry.strip()
    if isinstance(entry, dict):
        name = entry.get("tool_id") or entry.get("name") or ""
        return name.strip() if isinstance(name, str) else ""
    return ""


def test_every_declared_tool_resolves_in_registry(
    agent_registry: AgentRegistry, tool_registry,
):
    """Every tool an agent declares must exist in the tool registry.

    This catches: typos, deleted tools (for example after a tool is
    folded into another surface), renames
    like ``web_fetch`` → ``web_fetch_url`` that production silently
    swallowed before the bar.

    Supports both string and dict tool declarations (see
    :func:`_extract_tool_name`).
    """
    failures: list[str] = []
    for agent in agent_registry.list_all():
        declared = agent.spec.get("tools") or []
        if not isinstance(declared, list):
            failures.append(
                f"{agent.agent_id}: 'tools' must be a list, got {type(declared).__name__}"
            )
            continue
        for entry in declared:
            tool_name = _extract_tool_name(entry)
            if not tool_name:
                failures.append(
                    f"{agent.agent_id}: malformed tool entry "
                    f"({type(entry).__name__}: {str(entry)[:60]!r})"
                )
                continue
            if tool_name in _ALLOWED_NON_REGISTRY_TOOLS:
                continue
            if tool_name not in tool_registry._tools:
                failures.append(
                    f"{agent.agent_id}: declares unknown tool '{tool_name}'"
                )
    assert not failures, (
        "Agents declaring tools that do not resolve in the tool registry:\n  - "
        + "\n  - ".join(failures)
    )


def test_every_agent_has_an_industry(agent_registry: AgentRegistry):
    """Industry classification is required — drives routing + reviewer
    overlay + benchmark lookup. _system reviewers may use an
    underscore-prefixed industry (e.g. _system) which is allowed.
    """
    failures: list[str] = []
    for agent in agent_registry.list_all():
        industry = (agent.industry or "").strip()
        if not industry:
            failures.append(f"{agent.agent_id}: no industry declared")
    assert not failures, (
        "Agents without industry classification:\n  - "
        + "\n  - ".join(failures)
    )


def test_agent_system_prompt_assembles_without_error(agent_registry: AgentRegistry):
    """Run every agent spec through ``build_system_prompt`` and assert
    it returns a non-empty string. This catches assembly-time errors
    that the load step doesn't surface (e.g. missing fields the
    builder dereferences, broken few_shot_examples).
    """
    from cyrenza.pipeline.prompt import build_system_prompt

    failures: list[str] = []
    for agent in agent_registry.list_all():
        try:
            assembled = build_system_prompt(agent.spec)
        # rationale: any assembly failure is a hard fail at the bar — surface the agent + error verbatim
        except Exception as exc:
            failures.append(
                f"{agent.agent_id}: build_system_prompt raised "
                f"{type(exc).__name__}: {str(exc)[:200]}"
            )
            continue
        if not isinstance(assembled, str) or len(assembled.strip()) < 100:
            failures.append(
                f"{agent.agent_id}: build_system_prompt returned {len(assembled or '')} "
                f"chars (min 100)"
            )
    assert not failures, (
        "Agents whose system prompt failed to assemble:\n  - "
        + "\n  - ".join(failures)
    )
