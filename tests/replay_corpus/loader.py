"""Replay corpus loader (Phase B5).

A fixture is a YAML file describing ONE representative Cyrenza
request + the structural assertions that should continue to hold.

    id: cre-cma-sea-point-001
    industry: residential_real_estate
    agent_id: residential-cma-agent
    input_text: |
      I just signed a mandate for a 3-bedroom apartment in Sea Point...
    vault_files: []
    expected:
      routed_industry: residential_real_estate
      min_input_chars: 50
      required_tool_categories:
        - vault
        - artifact
    tags: [smoke]

Fixtures tagged ``smoke`` are run on every PR via the
``@pytest.mark.replay_smoke`` path. All fixtures run nightly via
``@pytest.mark.replay_full`` (the full set covers every industry).

The loader is intentionally dependency-light — just PyYAML — so
``pytest --collect-only`` works without pulling in the app.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@dataclass
class FixtureExpected:
    """Structural assertions a fixture's output must satisfy.

    All fields are optional — a fixture only asserts what makes sense
    for its request. The replay harness skips absent fields rather
    than requiring every fixture to specify every axis.
    """
    routed_industry: str | None = None
    routed_agent_id: str | None = None
    min_input_chars: int | None = None
    required_tool_categories: list[str] = field(default_factory=list)
    artifact_format: str | None = None
    max_routing_latency_ms: float | None = None


@dataclass
class Fixture:
    id: str
    industry: str                       # canonical industry tag
    agent_id: str | None                # specific agent to invoke, or None = auto-route
    input_text: str
    vault_files: list[str] = field(default_factory=list)
    expected: FixtureExpected = field(default_factory=FixtureExpected)
    tags: list[str] = field(default_factory=list)
    notes: str | None = None

    @property
    def is_smoke(self) -> bool:
        return "smoke" in self.tags


def load_fixture(path: Path) -> Fixture:
    """Load a single YAML fixture. Raises if the file is malformed."""
    raw = yaml.safe_load(path.read_text())
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: fixture must be a top-level mapping")

    expected_dict = raw.get("expected") or {}
    if not isinstance(expected_dict, dict):
        raise ValueError(f"{path}: 'expected' must be a mapping")

    expected = FixtureExpected(
        routed_industry=expected_dict.get("routed_industry"),
        routed_agent_id=expected_dict.get("routed_agent_id"),
        min_input_chars=expected_dict.get("min_input_chars"),
        required_tool_categories=list(
            expected_dict.get("required_tool_categories") or [],
        ),
        artifact_format=expected_dict.get("artifact_format"),
        max_routing_latency_ms=expected_dict.get("max_routing_latency_ms"),
    )

    required = {"id", "industry", "input_text"}
    missing = required - set(raw.keys())
    if missing:
        raise ValueError(f"{path}: missing required fields {sorted(missing)}")

    return Fixture(
        id=raw["id"],
        industry=raw["industry"],
        agent_id=raw.get("agent_id"),
        input_text=raw["input_text"],
        vault_files=list(raw.get("vault_files") or []),
        expected=expected,
        tags=list(raw.get("tags") or []),
        notes=raw.get("notes"),
    )


def load_all_fixtures(directory: Path | None = None) -> list[Fixture]:
    """Load every ``*.yaml`` fixture in ``directory`` (default:
    ``tests/replay_corpus/fixtures``). Sorted by ``id`` for stable
    iteration order in test collection."""
    directory = directory or FIXTURES_DIR
    out: list[Fixture] = []
    if not directory.exists():
        return out
    for path in sorted(directory.glob("*.yaml")):
        out.append(load_fixture(path))
    out.sort(key=lambda f: f.id)
    return out


def load_smoke_fixtures(directory: Path | None = None) -> list[Fixture]:
    """Load only the fixtures tagged ``smoke`` — the PR-tier subset."""
    return [f for f in load_all_fixtures(directory) if f.is_smoke]


# ---------------------------------------------------------------------------
# Pipeline invocation — route-only, so smoke runs fast with mocked
# embeddings. Full-pipeline replays are the nightly tier.
# ---------------------------------------------------------------------------


@dataclass
class ReplayResult:
    """What the replay harness captures from one fixture run."""
    fixture_id: str
    routed_industry: str | None
    routed_agent_id: str | None
    routing_latency_ms: float
    agent_tool_ids: list[str] = field(default_factory=list)
    error: str | None = None


async def run_route_only(
    fixture: Fixture,
    *,
    registry: Any,
    tenant_ctx: Any,
) -> ReplayResult:
    """Run the fixture through the real routing pipeline (no LLM
    inference — the router uses cached agent embeddings + cosine
    similarity). This is fast enough for PR CI and catches any
    regression that breaks agent selection for a known request."""
    import time

    from cyrenza.agents.router import route_to_agent

    t0 = time.monotonic()
    try:
        agent, decision = await route_to_agent(
            fixture.input_text,
            registry,
            tenant_ctx=tenant_ctx,
        )
    except Exception as e:
        return ReplayResult(
            fixture_id=fixture.id,
            routed_industry=None,
            routed_agent_id=None,
            routing_latency_ms=(time.monotonic() - t0) * 1000,
            error=str(e)[:400],
        )

    return ReplayResult(
        fixture_id=fixture.id,
        routed_industry=getattr(agent, "industry", None),
        routed_agent_id=getattr(agent, "agent_id", None),
        routing_latency_ms=(time.monotonic() - t0) * 1000,
        agent_tool_ids=[
            getattr(t, "tool_id", None) or str(t)
            for t in getattr(agent, "tools", []) or []
        ],
    )
