"""CI gate: every active agent ships an eval dataset YAML.

Phase C requires reference-grade coverage across all 80 active agents.
Shipping a new agent without its dataset would silently break that
claim. Hard gate from day one.
"""

from __future__ import annotations


def test_every_active_agent_has_dataset(real_agent_registry):
    """Every ``status: active`` agent must have a loadable dataset
    YAML at ``cyrenza/eval/datasets/<agent_id>.yaml``."""
    from cyrenza.eval.runner import load_dataset

    missing: list[str] = []
    for agent in real_agent_registry.list_all():
        # The ``_system`` bucket (e.g. the reviewer) is excluded.
        if agent.industry.startswith("_"):
            continue
        ds = load_dataset(agent.agent_id)
        if ds is None:
            missing.append(f"{agent.industry}/{agent.agent_id}")

    assert not missing, (
        f"{len(missing)} active agent(s) lack an eval dataset. "
        "Add YAMLs to cyrenza/eval/datasets/<agent_id>.yaml with "
        f"version='t9.v1':\n  - " + "\n  - ".join(sorted(missing))
    )
