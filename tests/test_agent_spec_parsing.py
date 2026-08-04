"""Phase 2 — AgentSpec schema tests.

Covers the tightened validator (min 2 few-shot) and the new optional fields
(persona, narration_templates, collaboration_rules). Also runs every YAML
in the repo through AgentSpec to catch drift at merge time.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

DEFINITIONS_ROOT = Path("cyrenza/agents/definitions")


def _all_agent_yamls() -> list[Path]:
    """Return only USER-FACING agent YAMLs.

    Tranche 10: agents under ``_system/`` are internal (e.g.
    ``system-reviewer``) and don't carry the same schema requirements
    as the customer-facing fleet — no narration_templates, no
    persona, etc. Skip them in fleet-iteration tests.
    """
    _skip = {"_system", "_archive_history", "_archetype_references",
             "_defaults", "_archived"}
    return sorted(
        p for p in DEFINITIONS_ROOT.rglob("*.yaml")
        if not (_skip & set(p.parts))
    )


class TestSchemaFields:
    def test_persona_model_parses(self):
        from cyrenza.agents.spec import Persona

        p = Persona(
            title="Senior Analyst",
            years_experience=12,
            credentials=["CFA"],
            voice="peer-to-peer",
        )
        assert p.title == "Senior Analyst"
        assert p.years_experience == 12

    def test_persona_tolerates_missing_fields(self):
        from cyrenza.agents.spec import Persona

        p = Persona()  # all defaults
        assert p.title == ""
        assert p.years_experience is None
        assert p.credentials == []

    def test_agentspec_accepts_new_fields(self):
        from cyrenza.agents.spec import AgentSpec, FewShotExample

        spec = AgentSpec(
            agent_id="test-agent",
            name="Test",
            industry="commercial_real_estate",
            persona={"title": "Senior Analyst", "years_experience": 10},
            narration_templates={"vault_search": "Let me pull {x}…"},
            collaboration_rules=["Rule 1", "Rule 2"],
            few_shot_examples=[
                FewShotExample(user="q1", response="a1"),
                FewShotExample(user="q2", response="a2"),
            ],
        )
        assert spec.persona is not None
        assert spec.persona.title == "Senior Analyst"
        assert spec.narration_templates["vault_search"].startswith("Let me pull")
        assert len(spec.collaboration_rules) == 2

    def test_narration_templates_reject_empty_values(self):
        from cyrenza.agents.spec import AgentSpec, FewShotExample

        with pytest.raises(ValidationError):
            AgentSpec(
                agent_id="test",
                name="Test",
                industry="commercial_real_estate",
                narration_templates={"vault_search": ""},
                few_shot_examples=[
                    FewShotExample(user="q", response="a"),
                    FewShotExample(user="q2", response="a2"),
                ],
            )

    def test_collaboration_rules_reject_empty_entries(self):
        from cyrenza.agents.spec import AgentSpec, FewShotExample

        with pytest.raises(ValidationError):
            AgentSpec(
                agent_id="test",
                name="Test",
                industry="commercial_real_estate",
                collaboration_rules=["valid rule", "   "],
                few_shot_examples=[
                    FewShotExample(user="q", response="a"),
                    FewShotExample(user="q2", response="a2"),
                ],
            )


class TestFewShotMinimum:
    def test_rejects_zero_examples(self):
        from cyrenza.agents.spec import AgentSpec

        with pytest.raises(ValidationError):
            AgentSpec(agent_id="test", name="Test", industry="commercial_real_estate", few_shot_examples=[])

    def test_rejects_one_usable_example(self):
        from cyrenza.agents.spec import AgentSpec, FewShotExample

        with pytest.raises(ValidationError):
            AgentSpec(
                agent_id="test",
                name="Test",
                industry="commercial_real_estate",
                few_shot_examples=[
                    FewShotExample(user="q", response="a"),
                    FewShotExample(user="", response=""),  # not usable
                ],
            )

    def test_accepts_two_usable_examples(self):
        from cyrenza.agents.spec import AgentSpec, FewShotExample

        spec = AgentSpec(
            agent_id="test",
            name="Test",
            industry="commercial_real_estate",
            few_shot_examples=[
                FewShotExample(user="q1", response="a1"),
                FewShotExample(user="q2", response="a2"),
            ],
        )
        assert len(spec.few_shot_examples) == 2

    def test_v3_dict_outputs_count_as_usable(self):
        """v3 agents ship `output: <dict>` — that should not trip the
        stringly-typed validator."""
        from cyrenza.agents.spec import AgentSpec, FewShotExample

        spec = AgentSpec(
            agent_id="test",
            name="Test",
            industry="commercial_real_estate",
            few_shot_examples=[
                FewShotExample(input="question 1", output={"summary": "structured"}),
                FewShotExample(input="question 2", output={"summary": "another"}),
            ],
        )
        assert len(spec.few_shot_examples) == 2


class TestRepoYamlValidation:
    def test_all_eighty_yamls_pass_validation(self):
        files = _all_agent_yamls()
        assert len(files) == 19, f"expected 19 user-facing CRE agent YAMLs (pure CRE reset + Tier-1 wedge agents cre-credit-memo + cre-rent-roll), found {len(files)}"

        from cyrenza.agents.spec import AgentSpec

        errors: list[str] = []
        for f in files:
            with open(f) as fh:
                spec = yaml.safe_load(fh) or {}
            try:
                AgentSpec(**spec)
            except Exception as e:
                errors.append(f"{f}: {e}")

        assert not errors, (
            f"{len(errors)} YAML(s) failed validation:\n" + "\n".join(errors[:5])
        )

    def test_every_yaml_has_persona_block_after_refresh(self):
        """Every active YAML should carry a non-empty tool-usage guidance
        persona block. This guards against future additions skipping the
        refresh step."""
        files = _all_agent_yamls()
        missing: list[str] = []
        for f in files:
            with open(f) as fh:
                spec = yaml.safe_load(fh) or {}
            p = spec.get("persona") or {}
            if not isinstance(p, dict) or not p.get("title"):
                missing.append(str(f))
        assert not missing, (
            f"{len(missing)} agent(s) missing a persona.title — run "
            "agent YAMLs:\n" + "\n".join(missing[:5])
        )

    def test_every_yaml_has_narration_templates(self):
        files = _all_agent_yamls()
        missing: list[str] = []
        for f in files:
            with open(f) as fh:
                spec = yaml.safe_load(fh) or {}
            nt = spec.get("narration_templates") or {}
            if not isinstance(nt, dict) or not nt:
                missing.append(str(f))
        assert not missing, (
            f"{len(missing)} agent(s) missing narration_templates:\n"
            + "\n".join(missing[:5])
        )

    def test_every_yaml_has_collaboration_rules(self):
        files = _all_agent_yamls()
        missing: list[str] = []
        for f in files:
            with open(f) as fh:
                spec = yaml.safe_load(fh) or {}
            rules = spec.get("collaboration_rules") or []
            if not isinstance(rules, list) or len(rules) < 4:
                missing.append(f"{f} (rules={len(rules) if isinstance(rules, list) else 'n/a'})")
        assert not missing, (
            f"{len(missing)} agent(s) missing collaboration_rules:\n"
            + "\n".join(missing[:5])
        )
