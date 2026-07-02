"""Phase 2 — prompt-builder injection tests.

Verify build_system_prompt wires the GLOBAL_PREAMBLE, persona block,
narration block, and collaboration rules into the final prompt without
regressing the Phase 1 artifact-creation block.
"""

from __future__ import annotations


def _minimal_spec(**overrides):
    base = {
        "agent_id": "test",
        "name": "Test",
        "industry": "finance",
        "system_prompt": "You are a test agent with domain expertise.",
        "few_shot_examples": [
            {"user": "q1", "response": "a1"},
            {"user": "q2", "response": "a2"},
        ],
    }
    base.update(overrides)
    return base


class TestGlobalPreamble:
    def test_preamble_is_first(self):
        from cyrenza.pipeline.prompt import GLOBAL_PREAMBLE, build_system_prompt

        out = build_system_prompt(_minimal_spec())
        assert out.startswith(GLOBAL_PREAMBLE)

    def test_preamble_contains_operating_principles(self):
        from cyrenza.pipeline.prompt import build_system_prompt

        out = build_system_prompt(_minimal_spec())
        # Stable preamble landmarks — these remain across preamble
        # rewrites. The earlier "Narrate your process" assertion was
        # tied to a now-removed bullet (the global preamble was
        # rewritten when the no-decoration-markers wave shipped, and
        # narration moved to server-rendered chips in Phase H.8).
        assert "OPERATING PRINCIPLES" in out
        assert "Lead with expertise" in out
        assert "[SPECIALIST REVIEW]" in out

    def test_artifact_creation_block_still_ships(self):
        """Phase 1's ## ARTIFACT CREATION block must not regress.

        The block is now gated on the agent actually declaring
        ``create_artifact`` (build_system_prompt only emits it for producing
        agents — reviewers/routers don't get the bloat). Give the spec that
        tool so the block renders; the assertion (block + findings present)
        keeps its original intent.
        """
        from cyrenza.pipeline.prompt import build_system_prompt

        out = build_system_prompt(_minimal_spec(tools=["create_artifact"]))
        assert "## ARTIFACT CREATION" in out
        assert "findings" in out


class TestPersonaBlock:
    def test_persona_renders_role_and_credentials(self):
        from cyrenza.pipeline.prompt import build_system_prompt

        spec = _minimal_spec(persona={
            "title": "Senior Financial Analyst",
            "years_experience": 12,
            "credentials": ["CFA", "MBA"],
            "voice": "quantitative",
        })
        out = build_system_prompt(spec)
        assert "## ROLE & CREDENTIALS" in out
        assert "Senior Financial Analyst" in out
        assert "12 years" in out
        assert "CFA" in out

    def test_persona_missing_fields_degrade_gracefully(self):
        from cyrenza.pipeline.prompt import build_system_prompt

        # Only title
        spec = _minimal_spec(persona={"title": "Senior Advisor"})
        out = build_system_prompt(spec)
        assert "Senior Advisor" in out
        # Still has the section header since at least one field populated
        assert "## ROLE & CREDENTIALS" in out

    def test_no_persona_means_no_role_block(self):
        from cyrenza.pipeline.prompt import build_system_prompt

        out = build_system_prompt(_minimal_spec())
        assert "## ROLE & CREDENTIALS" not in out


class TestNarrationBlock:
    def test_narration_renders_with_declared_tools(self):
        from cyrenza.pipeline.prompt import build_system_prompt

        spec = _minimal_spec(
            tools=["vault_search", "calculator"],
            narration_templates={
                "vault_search": "Let me pull {doc} from vault…",
                "calculator": "Running the scenario: {assumption}…",
            },
        )
        out = build_system_prompt(spec)
        assert "## TOOL PROGRESS CHIPS" in out
        assert "vault_search" in out
        assert "calculator" in out
        assert "Let me pull" in out

    def test_narration_skips_templates_for_undeclared_tools(self):
        """A template for a tool the agent doesn't declare is silently dropped."""
        from cyrenza.pipeline.prompt import build_system_prompt

        spec = _minimal_spec(
            tools=["vault_search"],
            narration_templates={
                "vault_search": "Let me pull…",
                "obsolete_tool": "Should not appear…",
            },
        )
        out = build_system_prompt(spec)
        assert "vault_search" in out
        assert "obsolete_tool" not in out

    def test_no_narration_means_no_narration_block(self):
        from cyrenza.pipeline.prompt import build_system_prompt

        out = build_system_prompt(_minimal_spec())
        assert "## TOOL PROGRESS CHIPS" not in out


class TestCollaborationRules:
    def test_collaboration_rules_render(self):
        from cyrenza.pipeline.prompt import build_system_prompt

        spec = _minimal_spec(collaboration_rules=[
            "Open with expertise, not disclaimers",
            "Show reasoning before conclusions",
        ])
        out = build_system_prompt(spec)
        assert "## COLLABORATION RULES" in out
        assert "Open with expertise" in out
        assert "Show reasoning" in out

    def test_no_rules_means_no_block(self):
        from cyrenza.pipeline.prompt import build_system_prompt

        out = build_system_prompt(_minimal_spec())
        assert "## COLLABORATION RULES" not in out


class TestOrderingInvariants:
    def test_preamble_before_persona_before_system_prompt(self):
        from cyrenza.pipeline.prompt import build_system_prompt

        spec = _minimal_spec(
            persona={"title": "Senior Analyst", "years_experience": 15},
            system_prompt="UNIQUE_SYSTEM_TOKEN",
        )
        out = build_system_prompt(spec)
        i_preamble = out.index("OPERATING PRINCIPLES")
        i_persona = out.index("## ROLE & CREDENTIALS")
        i_prompt = out.index("UNIQUE_SYSTEM_TOKEN")
        assert i_preamble < i_persona < i_prompt

    def test_narration_after_tool_usage(self):
        from cyrenza.pipeline.prompt import build_system_prompt

        spec = _minimal_spec(
            tools=["vault_search"],
            tool_usage_guidance="UNIQUE_TUG_TOKEN",
            narration_templates={"vault_search": "Let me pull…"},
        )
        out = build_system_prompt(spec)
        assert out.index("UNIQUE_TUG_TOKEN") < out.index("## TOOL PROGRESS CHIPS")
