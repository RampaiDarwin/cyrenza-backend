"""One-assistant CRE capability and review-control contract."""

from pathlib import Path

import yaml

from cyrenza.agents.registry import AgentRegistry
from cyrenza.assistant.contract import (
    CRE_OPERATING_CONTRACT,
    CYRENZA_ASSISTANT,
)
from cyrenza.pipeline.prompt import build_system_prompt

DEFINITIONS = Path("cyrenza/agents/definitions")


def test_one_assistant_has_deep_cre_specialization() -> None:
    assert CYRENZA_ASSISTANT.assistant_id == "assistant"
    assert CYRENZA_ASSISTANT.name == "Assistant"
    assert CYRENZA_ASSISTANT.specialization == "commercial_real_estate"
    assert "not a general-purpose assistant" in CRE_OPERATING_CONTRACT
    for required in (
        "rent rolls", "T-12s", "NOI", "DSCR", "IRR",
        "Firm Intelligence", "Cyrenza, Inc.", "not geographically limited",
        "A shared closing condition is not an",
    ):
        assert required in CRE_OPERATING_CONTRACT


def test_one_production_definition_exists() -> None:
    definitions = list((DEFINITIONS / "commercial_real_estate").glob("*.yaml"))
    assert [path.name for path in definitions] == ["assistant.yaml"]
    assert not list((DEFINITIONS / "_system").glob("*.yaml"))


def test_registry_contains_only_the_assistant() -> None:
    registry = AgentRegistry(str(DEFINITIONS))
    registry.load()
    assert registry.count == 1
    assert registry.list_all()[0].agent_id == "assistant"


def test_assistant_inherits_cyrenza_cre_doctrine() -> None:
    for path in (DEFINITIONS / "commercial_real_estate").glob("*.yaml"):
        spec = yaml.safe_load(path.read_text())
        prompt = build_system_prompt(spec)
        assert CRE_OPERATING_CONTRACT in prompt
        assert prompt.index(CRE_OPERATING_CONTRACT) < prompt.index(
            spec["system_prompt"].strip()
        )
        assert "## ROLE & CREDENTIALS" not in prompt
        assert "Credentials:" not in prompt
