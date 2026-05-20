"""
AgentSpec model validation — strict schema, no overlapping fields.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from cyrenza.agents.spec import AgentSpec, FewShotExample, ModelConfig


def _minimal_spec(**overrides) -> dict:
    """Return minimal valid agent spec dict, with optional overrides."""
    base = {
        "agent_id": "cy-test-agent-v1",
        "name": "Test Agent",
        "industry": "finance",
        "status": "active",
        "system_prompt": "You are a test agent.",
        "tools": ["web_search", "calculator"],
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
        spec = AgentSpec(**_minimal_spec(tools=["web_search", "calculator"]))
        assert spec.tool_ids == ["web_search", "calculator"]

    def test_dict_tools(self):
        spec = AgentSpec(**_minimal_spec(
            tools=[{"tool_id": "vault_fetch"}, {"tool_id": "vault_search"}]
        ))
        assert spec.tool_ids == ["vault_fetch", "vault_search"]

    def test_mixed_string_and_dict(self):
        spec = AgentSpec(**_minimal_spec(
            tools=["web_search", {"tool_id": "calculator"}, "vault_fetch"]
        ))
        assert spec.tool_ids == ["web_search", "calculator", "vault_fetch"]

    def test_empty_dict_tool_id_filtered(self):
        spec = AgentSpec(**_minimal_spec(tools=["web_search", {"tool_id": ""}]))
        assert spec.tool_ids == ["web_search"]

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


class TestFewShotExamples:
    def test_v4_format_user_response(self):
        ex = FewShotExample(user="Review this NDA", response="I'll analyze...")
        assert ex.user_message == "Review this NDA"
        assert ex.assistant_message == "I'll analyze..."

    def test_v3_format_input_output(self):
        ex = FewShotExample(input="What is 2+2?", output="4")
        assert ex.user_message == "What is 2+2?"
        assert ex.assistant_message == "4"

    def test_v4_takes_precedence(self):
        ex = FewShotExample(user="v4 user", response="v4 resp", input="v3", output="v3")
        assert ex.user_message == "v4 user"
        assert ex.assistant_message == "v4 resp"

    def test_few_shot_in_spec(self):
        spec = AgentSpec(**_minimal_spec(few_shot_examples=[
            {"user": "Q1", "response": "A1"},
            {"input": "Q2", "output": "A2"},
        ]))
        assert len(spec.few_shot_examples) == 2
        assert spec.few_shot_examples[0].user_message == "Q1"
        assert spec.few_shot_examples[1].user_message == "Q2"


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

    def test_extra_fields_ignored(self):
        spec = AgentSpec(**_minimal_spec(behavioral_profile="should be dropped"))
        assert not hasattr(spec, "behavioral_profile")


class TestNamingConvention:
    """Enforce agent_id naming convention across all 80 production agents."""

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
        assert not violations, f"Naming violations:\n" + "\n".join(violations)
