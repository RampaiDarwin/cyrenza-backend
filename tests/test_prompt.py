"""
Prompt assembly tests — build_system_prompt and build_few_shot_messages.
"""

from __future__ import annotations

import pytest

from cyrenza.pipeline.prompt import build_system_prompt, build_few_shot_messages


def _make_agent_spec(**overrides) -> dict:
    base = {
        "agent_id": "test-agent",
        "name": "Test Agent",
        "system_prompt": "You are a test agent for contract review.",
    }
    base.update(overrides)
    return base


class TestBuildSystemPrompt:
    def test_includes_agent_system_prompt(self):
        spec = _make_agent_spec()
        prompt = build_system_prompt(spec)
        assert "You are a test agent for contract review." in prompt

    def test_includes_mission_section(self):
        spec = _make_agent_spec(mission="Provide thorough risk analysis")
        prompt = build_system_prompt(spec)
        assert "## MISSION" in prompt
        assert "Provide thorough risk analysis" in prompt

    def test_no_mission_section_when_absent(self):
        spec = _make_agent_spec()
        prompt = build_system_prompt(spec)
        assert "## MISSION" not in prompt

    def test_includes_tool_usage_guidance(self):
        spec = _make_agent_spec(
            tool_usage_guidance="Use vault_search before vault_fetch."
        )
        prompt = build_system_prompt(spec)
        assert "## TOOL USAGE" in prompt
        assert "Use vault_search before vault_fetch." in prompt

    def test_always_includes_tool_call_sequencing(self):
        spec = _make_agent_spec()
        prompt = build_system_prompt(spec)
        assert "## TOOL CALL SEQUENCING" in prompt
        assert "finish your current sentence" in prompt

    def test_includes_vault_file_listing(self):
        spec = _make_agent_spec()
        files = [
            {
                "filename": "report.pdf",
                "file_id": "f-001",
                "document_type": "pdf",
                "size_bytes": 102400,
            },
            {
                "filename": "data.csv",
                "file_id": "f-002",
                "document_type": "csv",
                "size_bytes": 2048,
            },
        ]
        prompt = build_system_prompt(spec, vault_files=files)
        assert "## AVAILABLE VAULT FILES" in prompt
        assert "report.pdf" in prompt
        assert "f-001" in prompt
        assert "data.csv" in prompt
        assert "f-002" in prompt

    def test_no_vault_section_when_no_files(self):
        spec = _make_agent_spec()
        prompt = build_system_prompt(spec, vault_files=None)
        assert "## AVAILABLE VAULT FILES" not in prompt

    def test_includes_artifact_creation_mandate(self):
        spec = _make_agent_spec()
        prompt = build_system_prompt(spec)
        assert "ARTIFACT CREATION" in prompt
        assert "create_artifact" in prompt

    def test_includes_workspace_context(self):
        spec = _make_agent_spec()
        ws = {"name": "Legal Team", "industry": "legal"}
        prompt = build_system_prompt(spec, workspace_context=ws)
        assert "## WORKSPACE CONTEXT" in prompt
        assert "Legal Team" in prompt
        assert "legal" in prompt

    def test_empty_system_prompt_still_works(self):
        spec = _make_agent_spec(system_prompt="")
        prompt = build_system_prompt(spec)
        assert "## OUTPUT FORMAT" in prompt


class TestBuildFewShotMessages:
    def test_v4_format_user_response(self):
        spec = _make_agent_spec(few_shot_examples=[
            {"user": "Review this NDA", "response": "I'll analyze the NDA across 9 dimensions."},
        ])
        msgs = build_few_shot_messages(spec)
        assert len(msgs) == 2
        assert msgs[0] == {"role": "user", "content": "Review this NDA"}
        assert msgs[1] == {"role": "assistant", "content": "I'll analyze the NDA across 9 dimensions."}

    def test_v3_format_input_output(self):
        spec = _make_agent_spec(few_shot_examples=[
            {"input": "What is the D/E ratio?", "output": "The D/E ratio is 0.5x."},
        ])
        msgs = build_few_shot_messages(spec)
        assert len(msgs) == 2
        assert msgs[0]["role"] == "user"
        assert msgs[0]["content"] == "What is the D/E ratio?"
        assert msgs[1]["role"] == "assistant"
        assert msgs[1]["content"] == "The D/E ratio is 0.5x."

    def test_empty_examples(self):
        spec = _make_agent_spec(few_shot_examples=[])
        assert build_few_shot_messages(spec) == []

    def test_no_examples_key(self):
        spec = _make_agent_spec()
        assert build_few_shot_messages(spec) == []

    def test_mixed_format_examples(self):
        spec = _make_agent_spec(few_shot_examples=[
            {"user": "Question A", "response": "Answer A"},
            {"input": "Question B", "output": "Answer B"},
        ])
        msgs = build_few_shot_messages(spec)
        assert len(msgs) == 4
        assert msgs[0]["content"] == "Question A"
        assert msgs[1]["content"] == "Answer A"
        assert msgs[2]["content"] == "Question B"
        assert msgs[3]["content"] == "Answer B"

    def test_strips_whitespace(self):
        spec = _make_agent_spec(few_shot_examples=[
            {"user": "  padded question  ", "response": "  padded answer  "},
        ])
        msgs = build_few_shot_messages(spec)
        assert msgs[0]["content"] == "padded question"
        assert msgs[1]["content"] == "padded answer"

    def test_skips_incomplete_examples(self):
        spec = _make_agent_spec(few_shot_examples=[
            {"user": "Only a question"},
            {"response": "Only an answer"},
            {"user": "Valid Q", "response": "Valid A"},
        ])
        msgs = build_few_shot_messages(spec)
        assert len(msgs) == 2
        assert msgs[0]["content"] == "Valid Q"
