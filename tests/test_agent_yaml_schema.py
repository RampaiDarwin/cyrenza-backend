"""Every CRE skill YAML must parse cleanly through AgentSpec.

The April 2026 audit surfaced two failure modes:
  * Malformed YAML syntax was silently dropped at registry load.
  * Legacy top-level fields could silently slip in when
    AgentSpec.model_config['extra'] was ``ignore``.

This test catches both at CI time by walking every *.yaml / *.yml in
``cyrenza/agents/definitions`` and asserting the file parses as YAML
and validates as an AgentSpec. Any rejection fails CI with a pointer
to the bad file.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from cyrenza.agents.spec import AgentSpec

_DEFINITIONS_ROOT = (
    Path(__file__).resolve().parent.parent
    / "cyrenza"
    / "agents"
    / "definitions"
)


def _discover_yaml_files() -> list[Path]:
    if not _DEFINITIONS_ROOT.exists():
        return []
    files: list[Path] = []
    for ext in ("*.yaml", "*.yml"):
        files.extend(_DEFINITIONS_ROOT.rglob(ext))
    # Exclude the ``_defaults/`` tree — those are per-tenant
    # bootstrap seed YAMLs (house styles + workflow library, T-AE
    # Phase 1 P1.3 + P1.4), not agent definitions. They live under
    # ``cyrenza/agents/definitions/_defaults/`` by convention so the
    # seed loader can find them, but they do not conform to the
    # AgentSpec shape and are not loaded by the AgentRegistry.
    files = [p for p in files if "_defaults" not in p.parts]
    return sorted(files)


_YAML_FILES = _discover_yaml_files()


def test_definitions_directory_is_populated() -> None:
    """Guard against the glob silently matching nothing (e.g. the
    directory moves, a typo in the ext pattern). If this fails the
    parametrised test below would also fail with a false green."""
    assert len(_YAML_FILES) == 19, (
        f"Expected exactly 19 internal CRE skill YAMLs in {_DEFINITIONS_ROOT}. "
        f"Found {len(_YAML_FILES)}."
    )


@pytest.mark.parametrize("yaml_path", _YAML_FILES, ids=lambda p: p.name)
def test_agent_yaml_parses_and_validates(yaml_path: Path) -> None:
    raw = yaml_path.read_text()

    # YAML syntax
    try:
        spec = yaml.safe_load(raw)
    except yaml.YAMLError as e:
        pytest.fail(
            f"YAML syntax error in {yaml_path.relative_to(_DEFINITIONS_ROOT)}: "
            f"{str(e)[:500]}"
        )

    assert isinstance(spec, dict), (
        f"{yaml_path.name} did not parse to a mapping"
    )
    assert spec.get("agent_id"), (
        f"{yaml_path.name} is missing agent_id"
    )

    # AgentSpec validation
    try:
        AgentSpec(**spec)
    except Exception as e:
        pytest.fail(
            f"AgentSpec rejected {yaml_path.relative_to(_DEFINITIONS_ROOT)}: "
            f"{str(e)[:800]}"
        )
