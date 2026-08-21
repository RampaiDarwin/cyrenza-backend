"""
AgentSpec model validation — strict schema, no overlapping fields.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from cyrenza.agents.spec import AgentSpec


def _minimal_spec(**overrides) -> dict:
    """Return minimal valid agent spec dict, with optional overrides."""
    base = {
        "agent_id": "cy-test-agent-v1",
        "name": "Test Agent",
        "industry": "commercial_real_estate",
        "status": "active",
        "system_prompt": "You are a test agent.",
        "tools": ["market_data", "deal_analysis"],
    }
    base.update(overrides)
    return base


class TestAgentIdValidation:
    def test_valid_lowercase_hyphens(self):
        spec = AgentSpec(**_minimal_spec(agent_id="cy-contract-review-v3"))
        assert spec.agent_id == "cy-contract-review-v3"

    def test_valid_with_numbers(self):
        spec = AgentSpec(**_minimal_spec(agent_id="agent42"))
        assert spec.agent_id == "agent42"

    def test_valid_with_underscores(self):
        spec = AgentSpec(**_minimal_spec(agent_id="cy_legacy_agent"))
        assert spec.agent_id == "cy_legacy_agent"

    def test_rejects_uppercase(self):
        with pytest.raises(ValidationError, match="agent_id"):
            AgentSpec(**_minimal_spec(agent_id="CY-Agent"))

    def test_rejects_spaces(self):
        with pytest.raises(ValidationError, match="agent_id"):
            AgentSpec(**_minimal_spec(agent_id="bad agent"))

    def test_rejects_leading_hyphen(self):
        with pytest.raises(ValidationError, match="agent_id"):
            AgentSpec(**_minimal_spec(agent_id="-bad-start"))


class TestToolNormalization:
    def test_string_tools(self):
        spec = AgentSpec(**_minimal_spec(tools=["market_data", "deal_analysis"]))
        assert spec.tool_ids == ["market_data", "deal_analysis"]

    def test_dict_tools(self):
        spec = AgentSpec(**_minimal_spec(
            tools=[{"tool_id": "vault_evidence"}, {"tool_id": "deal_review"}]
        ))
        assert spec.tool_ids == ["vault_evidence", "deal_review"]

    def test_mixed_string_and_dict(self):
        spec = AgentSpec(**_minimal_spec(
            tools=["market_data", {"tool_id": "deal_analysis"}, "vault_evidence"]
        ))
        assert spec.tool_ids == ["market_data", "deal_analysis", "vault_evidence"]

    def test_empty_dict_tool_id_filtered(self):
        spec = AgentSpec(**_minimal_spec(tools=["market_data", {"tool_id": ""}]))
        assert spec.tool_ids == ["market_data"]

    def test_empty_tools_list(self):
        spec = AgentSpec(**_minimal_spec(tools=[]))
        assert spec.tool_ids == []


class TestModelConfigDefaults:
    def test_default_model_config(self):
        spec = AgentSpec(**_minimal_spec())
        assert spec.model.capability_tier == "standard"
        assert spec.model.temperature is None
        assert spec.model.max_tokens is None
        assert spec.model.thinking is False
        assert spec.model.thinking_budget == 10_000

    def test_explicit_model_config(self):
        spec = AgentSpec(**_minimal_spec(
            model={"capability_tier": "expert", "temperature": 0.1, "thinking": True}
        ))
        assert spec.model.capability_tier == "expert"
        assert spec.model.temperature == 0.1
        assert spec.model.thinking is True


class TestRequiredFields:
    def test_missing_agent_id(self):
        data = _minimal_spec()
        del data["agent_id"]
        with pytest.raises(ValidationError, match="agent_id"):
            AgentSpec(**data)

    def test_missing_name(self):
        data = _minimal_spec()
        del data["name"]
        with pytest.raises(ValidationError, match="name"):
            AgentSpec(**data)

    def test_missing_industry(self):
        data = _minimal_spec()
        del data["industry"]
        with pytest.raises(ValidationError, match="industry"):
            AgentSpec(**data)

    def test_empty_name_rejected(self):
        with pytest.raises(ValidationError, match="name"):
            AgentSpec(**_minimal_spec(name=""))


class TestDefaults:
    def test_description_defaults_empty(self):
        spec = AgentSpec(**_minimal_spec())
        assert spec.description == ""

    def test_version_defaults(self):
        spec = AgentSpec(**_minimal_spec())
        assert spec.version == "1.0.0"

    def test_archetype_defaults_hybrid(self):
        spec = AgentSpec(**_minimal_spec())
        assert spec.archetype == "hybrid"

    def test_extra_fields_rejected(self):
        with pytest.raises(ValidationError, match="behavioral_profile"):
            AgentSpec(**_minimal_spec(behavioral_profile="must not enter runtime"))

    @pytest.mark.parametrize("field", [
        "few_shot_examples", "narration_templates", "tool_usage_guidance",
        "produces", "orchestration_phases", "register",
    ])
    def test_removed_runtime_plumbing_is_rejected(self, field: str):
        with pytest.raises(ValidationError, match=field):
            AgentSpec(**_minimal_spec(**{field: [] if field.endswith("s") else {}}))


class TestNamingConvention:
    """Enforce agent_id naming convention across the active CRE fleet."""

    def test_all_agent_ids_follow_convention(self, real_agent_registry):
        """Every agent_id: lowercase, hyphens only, no version suffix, no -agent infix."""
        import re
        violations = []
        for agent in real_agent_registry.list_all():
            aid = agent.agent_id
            if not re.match(r"^[a-z][a-z0-9-]*$", aid):
                violations.append(f"{aid}: contains invalid characters (underscores or uppercase)")
            if aid.endswith(("-v3", "-v4", "-v5")):
                violations.append(f"{aid}: has version suffix")
            if "-agent" in aid and not aid.startswith("delegate"):
                violations.append(f"{aid}: contains '-agent' infix")
        assert not violations, "Naming violations:\n" + "\n".join(violations)
