"""The voice contract is small, professional and free of UI decoration."""

from cyrenza.pipeline.prompt import VOICE_BLOCK, build_system_prompt


def test_voice_is_conclusion_first_and_undecorated() -> None:
    assert "Lead with the conclusion" in VOICE_BLOCK
    assert "precise, calm and economical" in VOICE_BLOCK
    assert "NEVER emit markup, badges, scores or status tags" in VOICE_BLOCK
    assert "Name the exact uncertainty or evidence gap" in VOICE_BLOCK
    assert "Do not add a mandatory Flags line" in VOICE_BLOCK
    assert "only when it affects the requested work" in VOICE_BLOCK


def test_voice_contract_is_always_present_without_plan_modes() -> None:
    prompt = build_system_prompt({"agent_id": "cre", "system_prompt": "Do CRE work."})
    assert VOICE_BLOCK.strip() in prompt
    assert "plan mode" not in prompt.lower()
