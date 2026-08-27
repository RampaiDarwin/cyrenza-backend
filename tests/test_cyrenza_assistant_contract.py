"""One-assistant CRE capability and review-control contract."""

from pathlib import Path

import yaml

from cyrenza.agents.registry import AgentRegistry
from cyrenza.assistant.contract import (
    CRE_OPERATING_CONTRACT,
    CYRENZA_ASSISTANT,
    SKILL_CAPABILITY_MAP,
    CapabilityFamily,
)
from cyrenza.config import Settings
from cyrenza.pipeline.prompt import build_system_prompt

DEFINITIONS = Path("cyrenza/agents/definitions")


def test_one_assistant_has_deep_cre_specialization() -> None:
    assert CYRENZA_ASSISTANT.assistant_id == "cyrenza"
    assert CYRENZA_ASSISTANT.name == "Cyrenza"
    assert CYRENZA_ASSISTANT.specialization == "commercial_real_estate"
    assert "not a general-purpose assistant" in CRE_OPERATING_CONTRACT
    for required in (
        "rent rolls", "T-12s", "NOI", "DSCR", "IRR",
        "Firm Intelligence", "Cyrenza, Inc.", "not geographically limited",
    ):
        assert required in CRE_OPERATING_CONTRACT


def test_every_production_definition_has_a_declared_destination() -> None:
    skill_ids = {
        yaml.safe_load(path.read_text())["agent_id"]
        for path in (DEFINITIONS / "commercial_real_estate").glob("*.yaml")
    }
    assert skill_ids == set(SKILL_CAPABILITY_MAP)
    assert set(SKILL_CAPABILITY_MAP.values()) == set(CapabilityFamily)
    assert not list((DEFINITIONS / "_system").glob("*.yaml"))


def test_registry_contains_only_cre_skills() -> None:
    registry = AgentRegistry(str(DEFINITIONS))
    registry.load()
    assert registry.skill_count == 8
    assert len(registry.list_skills()) == 8
    assert registry.count == 8
    assert Settings.model_fields["routing_min_expected_agents"].default == 8


def test_every_skill_inherits_cyrenza_cre_doctrine() -> None:
    for path in (DEFINITIONS / "commercial_real_estate").glob("*.yaml"):
        spec = yaml.safe_load(path.read_text())
        prompt = build_system_prompt(spec)
        assert CRE_OPERATING_CONTRACT in prompt
        assert prompt.index(CRE_OPERATING_CONTRACT) < prompt.index(
            spec["system_prompt"].strip()
        )
        assert "## ROLE & CREDENTIALS" not in prompt
        assert "Credentials:" not in prompt
