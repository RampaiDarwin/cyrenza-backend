"""
test_agent_produces_resolves.py — CI gate for the agent → artifact
mapping.

This test enforces the contract that:

  1. Every agent that has `create_artifact` in its tool list SHOULD
     declare a `produces:` list (warning today; will be promoted to
     a hard failure once the backfill is fully curated).
  2. Every entry in any `produces:` list MUST resolve to a real
     YAML under cyrenza/tools/artifact_synthesis/template_specs/.

Without this gate, the produces field would silently rot the moment
an artifact_type is renamed or removed in the codebase, and the
Workforce Catalog (which is the source-of-truth for the website
Workforce page) would point at ghosts.

Run locally:
    pytest tests/test_agent_produces_resolves.py
"""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
AGENT_ROOT = REPO / "cyrenza" / "agents" / "definitions"
TEMPLATE_SPECS = REPO / "cyrenza" / "tools" / "artifact_synthesis" / "template_specs"

VERTICALS = (
    "legal", "finance", "insurance",
    "commercial_real_estate", "residential_real_estate",
    "consulting", "marketing", "business",
)


def _valid_artifact_ids() -> set[str]:
    """Every template_spec stem is a valid artifact_type."""
    return {p.stem for p in TEMPLATE_SPECS.glob("*.yaml")}


def _active_agent_yamls() -> list[Path]:
    out: list[Path] = []
    for v in VERTICALS:
        out.extend(sorted((AGENT_ROOT / v).glob("*.yaml")))
    return out


def _load_agent(p: Path) -> dict | None:
    try:
        data = yaml.safe_load(p.read_text())
    except yaml.YAMLError:
        return None
    if not isinstance(data, dict):
        return None
    if data.get("status") and data.get("status") != "active":
        return None
    return data


@pytest.fixture(scope="module")
def valid_ids() -> set[str]:
    ids = _valid_artifact_ids()
    assert ids, "no template_specs found — repo layout regression?"
    return ids


@pytest.fixture(scope="module")
def agent_records() -> list[tuple[Path, dict]]:
    out: list[tuple[Path, dict]] = []
    for p in _active_agent_yamls():
        data = _load_agent(p)
        if data is not None:
            out.append((p, data))
    assert out, "no agent YAMLs found"
    return out


def test_every_produces_entry_resolves(
    agent_records: list[tuple[Path, dict]],
    valid_ids: set[str],
) -> None:
    """Every agent's produces: list must reference real template_specs."""
    failures: list[str] = []
    for path, data in agent_records:
        produces = data.get("produces") or []
        if not isinstance(produces, list):
            failures.append(
                f"{path.relative_to(REPO)} :: produces must be a list, "
                f"got {type(produces).__name__}"
            )
            continue
        for entry in produces:
            if not isinstance(entry, str):
                failures.append(
                    f"{path.relative_to(REPO)} :: produces entry "
                    f"is not a string: {entry!r}"
                )
                continue
            if entry not in valid_ids:
                failures.append(
                    f"{path.relative_to(REPO)} :: produces entry "
                    f"'{entry}' has no matching template_spec under "
                    f"cyrenza/tools/artifact_synthesis/template_specs/"
                )

    if failures:
        msg = "\n  - ".join(["produces entries that do not resolve:"] +
                            failures)
        pytest.fail(msg)


def test_agents_with_create_artifact_declare_produces(
    agent_records: list[tuple[Path, dict]],
) -> None:
    """Every agent that exposes create_artifact must declare produces.

    Backfill complete: 160/160 active industry agents declare a
    produces list. New agents added later must follow suit.
    """
    missing: list[str] = []
    for path, data in agent_records:
        tools = data.get("tools", []) or []
        # Tools can be strings or dicts (ToolRef) — handle both.
        tool_names: list[str] = []
        for t in tools:
            if isinstance(t, str):
                tool_names.append(t)
            elif isinstance(t, dict):
                tool_names.append(t.get("tool_id") or t.get("name") or "")
        has_ca = "create_artifact" in tool_names

        produces = data.get("produces") or []
        if has_ca and not produces:
            missing.append(str(path.relative_to(REPO)))

    if missing:
        msg = "\n  - ".join([
            "agents have create_artifact but no produces list — "
            "run scripts/website/inject_produces.py --write to "
            "regenerate, then curate manually:"
        ] + missing)
        pytest.fail(msg)


def test_produces_lists_have_no_duplicates(
    agent_records: list[tuple[Path, dict]],
) -> None:
    """Each agent's produces list must not repeat an artifact_type."""
    failures: list[str] = []
    for path, data in agent_records:
        produces = data.get("produces") or []
        if not isinstance(produces, list):
            continue
        seen: set[str] = set()
        for entry in produces:
            if not isinstance(entry, str):
                continue
            if entry in seen:
                failures.append(
                    f"{path.relative_to(REPO)} :: duplicate produces "
                    f"entry '{entry}'"
                )
            seen.add(entry)
    if failures:
        pytest.fail("\n  - ".join(["duplicates in produces:"] + failures))
