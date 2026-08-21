"""Cyrenza routes through small CRE capability packs, never a visible workforce."""

from pathlib import Path

import yaml

from cyrenza.agents.registry import AgentRegistry
from cyrenza.agents.spec import AgentSpec
from cyrenza.assistant.contract import CRE_OPERATING_CONTRACT, SKILL_CAPABILITY_MAP
from cyrenza.tools.registry import init_tool_registry

ROOT = Path(__file__).parents[1]
DEFINITIONS = ROOT / "cyrenza" / "agents" / "definitions"
CRE = DEFINITIONS / "commercial_real_estate"


def _documents() -> list[dict]:
    return [yaml.safe_load(path.read_text()) for path in sorted(CRE.glob("*.yaml"))]


def test_exactly_seven_declared_cre_capability_packs_load() -> None:
    documents = _documents()
    assert {item["agent_id"] for item in documents} == set(SKILL_CAPABILITY_MAP)
    registry = AgentRegistry(str(DEFINITIONS))
    registry.load()
    assert {item.agent_id for item in registry.list_all()} == set(SKILL_CAPABILITY_MAP)


def test_capability_packs_are_small_valid_and_not_personas() -> None:
    for document in _documents():
        AgentSpec.model_validate(document)
        assert document["industry"] == "commercial_real_estate"
        assert document["status"] == "active"
        assert "persona" not in document
        assert "plan_mode_policy" not in document
        assert "few_shot_examples" not in document
        assert len(document["system_prompt"]) < 1_600
        assert len(document["tools"]) <= 7


def test_every_capability_uses_only_authoritative_domain_tools() -> None:
    registered = {tool.name for tool in init_tool_registry().list_all()}
    for document in _documents():
        assert set(document["tools"]) <= registered
        assert "request_user_action" in document["tools"]


def test_shared_contract_preserves_cre_depth_beneath_small_packs() -> None:
    required = {
        "rent roll", "lease", "T-12", "NOI", "DSCR", "debt yield",
        "exit cap rate", "diligence", "underwriting", "refinancing",
        "disposition", "workout", "source facts", "professional judgements",
    }
    lower = CRE_OPERATING_CONTRACT.lower()
    assert all(term.lower() in lower for term in required)


def test_no_runtime_agent_catalog_or_system_workforce_remains() -> None:
    assert not (ROOT / "cyrenza" / "agents" / "catalog").exists() or not list(
        (ROOT / "cyrenza" / "agents" / "catalog").rglob("*.yaml")
    )
    system_dir = DEFINITIONS / "_system"
    assert not system_dir.exists() or not list(system_dir.glob("*.yaml"))
