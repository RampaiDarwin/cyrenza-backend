"""
AgentRegistry tests — load YAMLs, lookup, filtering, archetype defaults.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from cyrenza.agents.registry import ARCHETYPE_DEFAULTS, AgentRegistry


def _write_agent_yaml(directory, filename: str, data: dict) -> None:
    """Write an agent YAML file into the given directory."""
    (directory / filename).write_text(yaml.dump(data))


def _base_agent(**overrides) -> dict:
    """Minimal valid agent dict with optional overrides."""
    base = {
        "agent_id": "test-agent",
        "name": "Test Agent",
        "industry": "finance",
        "status": "active",
        "system_prompt": "You are a test agent.",
        "tools": ["web_search"],
    }
    base.update(overrides)
    return base


class TestLoadAndCount:
    def test_canonical_assistant_explicitly_enables_supported_reasoning(self):
        definitions = Path(__file__).resolve().parents[1] / "cyrenza/agents/definitions"
        reg = AgentRegistry(str(definitions))
        reg.load()
        assistants = reg.get_for_tenant()
        assert [agent.agent_id for agent in assistants] == ["assistant"]
        # Raw runtime configuration and validated defaults must not disagree.
        assert assistants[0].spec["model"]["capability_tier"] == "advanced"
        assert assistants[0].spec["model"]["thinking"] is True

    def test_loads_valid_yaml(self, tmp_path):
        _write_agent_yaml(tmp_path, "a.yaml", _base_agent())
        reg = AgentRegistry(str(tmp_path))
        reg.load()
        assert reg.count == 1

    def test_counts_multiple_agents(self, tmp_path):
        _write_agent_yaml(tmp_path, "a.yaml", _base_agent(agent_id="agent-a"))
        _write_agent_yaml(tmp_path, "b.yaml", _base_agent(agent_id="agent-b"))
        _write_agent_yaml(tmp_path, "c.yaml", _base_agent(agent_id="agent-c"))
        reg = AgentRegistry(str(tmp_path))
        reg.load()
        assert reg.count == 3

    def test_empty_directory(self, tmp_path):
        reg = AgentRegistry(str(tmp_path))
        reg.load()
        assert reg.count == 0

    def test_missing_directory_no_crash(self, tmp_path):
        reg = AgentRegistry(str(tmp_path / "nonexistent"))
        reg.load()
        assert reg.count == 0

    def test_nested_industry_directories(self, tmp_path):
        finance_dir = tmp_path / "finance"
        finance_dir.mkdir()
        legal_dir = tmp_path / "legal"
        legal_dir.mkdir()

        _write_agent_yaml(finance_dir, "fa.yaml", _base_agent(
            agent_id="fin-analyst", industry="finance",
        ))
        _write_agent_yaml(legal_dir, "la.yaml", _base_agent(
            agent_id="legal-review", industry="legal",
        ))

        reg = AgentRegistry(str(tmp_path))
        reg.load()
        assert reg.count == 2


class TestGetById:
    def test_get_returns_correct_agent(self, tmp_path):
        _write_agent_yaml(tmp_path, "a.yaml", _base_agent(
            agent_id="my-agent", name="My Agent",
        ))
        reg = AgentRegistry(str(tmp_path))
        reg.load()

        agent = reg.get("my-agent")
        assert agent is not None
        assert agent.name == "My Agent"

    def test_get_returns_none_for_unknown(self, tmp_path):
        _write_agent_yaml(tmp_path, "a.yaml", _base_agent())
        reg = AgentRegistry(str(tmp_path))
        reg.load()
        assert reg.get("nonexistent-id") is None


class TestGetByIndustry:
    def test_returns_agents_for_industry(self, tmp_path):
        _write_agent_yaml(tmp_path, "f1.yaml", _base_agent(
            agent_id="fin-1", industry="finance",
        ))
        _write_agent_yaml(tmp_path, "f2.yaml", _base_agent(
            agent_id="fin-2", industry="finance",
        ))
        _write_agent_yaml(tmp_path, "l1.yaml", _base_agent(
            agent_id="legal-1", industry="legal",
        ))

        reg = AgentRegistry(str(tmp_path))
        reg.load()

        finance = reg.get_by_industry("finance")
        assert len(finance) == 2
        assert all(a.industry == "finance" for a in finance)

    def test_returns_empty_for_missing_industry(self, tmp_path):
        _write_agent_yaml(tmp_path, "a.yaml", _base_agent(industry="finance"))
        reg = AgentRegistry(str(tmp_path))
        reg.load()
        assert reg.get_by_industry("insurance") == []


class TestGetForTenant:
    def test_returns_only_cre_skills(self, tmp_path):
        _write_agent_yaml(tmp_path, "cre.yaml", _base_agent(
            agent_id="cre-agent", industry="commercial_real_estate",
        ))
        _write_agent_yaml(tmp_path, "internal.yaml", _base_agent(
            agent_id="reviewer", industry="_system",
        ))

        reg = AgentRegistry(str(tmp_path))
        reg.load()

        result = reg.get_for_tenant()
        assert len(result) == 1
        assert result[0].agent_id == "cre-agent"

class TestInactiveAgentsExcluded:
    def test_inactive_status_skipped(self, tmp_path):
        _write_agent_yaml(tmp_path, "active.yaml", _base_agent(
            agent_id="active-one", status="active",
        ))
        _write_agent_yaml(tmp_path, "draft.yaml", _base_agent(
            agent_id="draft-one", status="draft",
        ))
        _write_agent_yaml(tmp_path, "deprecated.yaml", _base_agent(
            agent_id="deprecated-one", status="deprecated",
        ))

        reg = AgentRegistry(str(tmp_path))
        reg.load()
        assert reg.count == 1
        assert reg.get("active-one") is not None
        assert reg.get("draft-one") is None
        assert reg.get("deprecated-one") is None


class TestArchetypeDefaults:
    def test_archetype_defaults_merge(self, tmp_path):
        _write_agent_yaml(tmp_path, "a.yaml", _base_agent(
            agent_id="underwriting-agent", archetype="underwriting",
        ))
        reg = AgentRegistry(str(tmp_path))
        reg.load()

        agent = reg.get("underwriting-agent")
        assert agent is not None
        assert agent.temperature == ARCHETYPE_DEFAULTS["underwriting"]["temperature"]
        assert agent.max_tokens == ARCHETYPE_DEFAULTS["underwriting"]["max_tokens"]

    def test_yaml_values_override_archetype(self, tmp_path):
        _write_agent_yaml(tmp_path, "a.yaml", _base_agent(
            agent_id="custom-agent",
            archetype="underwriting",
            model={"temperature": 0.9, "max_tokens": 4000},
        ))
        reg = AgentRegistry(str(tmp_path))
        reg.load()

        agent = reg.get("custom-agent")
        assert agent is not None
        assert agent.temperature == 0.9
        assert agent.max_tokens == 4000

    def test_unknown_archetype_uses_fallback(self, tmp_path):
        _write_agent_yaml(tmp_path, "a.yaml", _base_agent(
            agent_id="mystery-agent", archetype="totally_new",
        ))
        reg = AgentRegistry(str(tmp_path))
        reg.load()

        agent = reg.get("mystery-agent")
        assert agent is not None
        # Falls back to hardcoded defaults in LoadedAgent properties
        assert agent.temperature == 0.2
        assert agent.max_tokens == 16000


class TestDuplicateAgentId:
    def test_keeps_first_skips_second(self, tmp_path):
        _write_agent_yaml(tmp_path, "aaa_first.yaml", _base_agent(
            agent_id="dupe-agent", name="First One",
        ))
        _write_agent_yaml(tmp_path, "zzz_second.yaml", _base_agent(
            agent_id="dupe-agent", name="Second One",
        ))

        reg = AgentRegistry(str(tmp_path))
        reg.load()

        assert reg.count == 1
        agent = reg.get("dupe-agent")
        assert agent is not None
        # Sorted alphabetically, aaa_first.yaml loads before zzz_second.yaml
        assert agent.name == "First One"
