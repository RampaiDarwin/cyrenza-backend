"""Internal corrections influence work without becoming visible memory UI."""

from cyrenza.pipeline.prompt import VOICE_BLOCK, build_system_prompt


def _spec() -> dict:
    return {"system_prompt": "Complete CRE work.", "tools": ["deal_state"]}


def test_recalled_context_is_conditional_and_woven_naturally() -> None:
    empty = build_system_prompt(_spec())
    prompt = build_system_prompt(
        _spec(), memory_context="- Occupancy was corrected to 89.2%.",
    )
    assert "## RELEVANT CORRECTIONS AND CONTEXT" not in empty
    assert "## RELEVANT CORRECTIONS AND CONTEXT" in prompt
    assert "Use only what is relevant and current" in prompt
    assert "do not announce a memory layer" in prompt
    assert "picking up from where we left off" in prompt
    assert "as we discussed" in prompt
    assert VOICE_BLOCK in prompt


def test_blank_context_adds_no_prompt_weight() -> None:
    assert "## RELEVANT CORRECTIONS" not in build_system_prompt(
        _spec(), memory_context="   ",
    )
