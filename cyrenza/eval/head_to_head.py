"""Capability 2 — head-to-head eval mode.

Pits a Cyrenza agent against a rival raw LLM on the same prompt and
scores both through the existing 5-dimension judge. Returns a structured
comparison (winner + per-dimension deltas) so the product team can
publish "Cyrenza Finance beats GPT-5 on factual accuracy" numbers with
real evidence.

Key distinction from :func:`cyrenza.eval.runner.run_one_prompt`:

  * The Cyrenza side goes through :func:`_invoke_agent` — it picks up
    the industry-specific system_prompt, tool_usage_guidance, etc.
    (tools themselves are disabled at eval time so quality is
    measured, not orchestration.)
  * The rival side bypasses the agent framework entirely and fires
    the prompt through the raw provider with a neutral system prompt
    — simulating what a Cyrenza-less user would see from the same
    model.

Both responses feed into the same ``score_response`` ensemble so the
comparison is apples-to-apples.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

import structlog

from cyrenza.eval.judges import (
    JUDGE_DIMENSIONS,
    JudgeEnsembleResult,
    score_response,
)

logger = structlog.get_logger(__name__)


# Neutral system prompt for the rival — matches what a user would type
# into ChatGPT / Claude.ai directly without specialist scaffolding.
_RIVAL_NEUTRAL_SYSTEM_PROMPT = (
    "You are a helpful assistant. Produce a thorough, professional "
    "response to the user's request. Cite any external sources you "
    "reference with inline URLs or bracketed citations."
)


@dataclass(frozen=True)
class HeadToHeadOutcome:
    """One prompt's head-to-head comparison."""

    prompt: str
    cyrenza_response: str
    cyrenza_model: str
    cyrenza_composite: float
    cyrenza_dimensions: dict[str, float]
    rival_response: str
    rival_provider: str
    rival_model: str
    rival_composite: float
    rival_dimensions: dict[str, float]

    @property
    def cyrenza_wins(self) -> bool:
        return self.cyrenza_composite > self.rival_composite

    @property
    def delta_composite(self) -> float:
        return self.cyrenza_composite - self.rival_composite

    def delta_dimensions(self) -> dict[str, float]:
        return {
            dim: self.cyrenza_dimensions.get(dim, 0.0) - self.rival_dimensions.get(dim, 0.0) for dim in JUDGE_DIMENSIONS
        }


@dataclass(frozen=True)
class HeadToHeadSummary:
    """Aggregate of N prompt-level outcomes into one comparison row."""

    agent_id: str
    rival_provider: str
    rival_model: str
    total_prompts: int
    cyrenza_wins: int
    rival_wins: int
    ties: int
    cyrenza_mean_composite: float
    rival_mean_composite: float
    mean_dimension_deltas: dict[str, float]
    outcomes: list[HeadToHeadOutcome] = field(default_factory=list)

    @property
    def win_rate(self) -> float:
        return self.cyrenza_wins / self.total_prompts if self.total_prompts > 0 else 0.0


async def _invoke_rival(
    prompt: str,
    *,
    rival_provider: str,
    rival_model: str,
) -> tuple[str, str]:
    """Fire the prompt through a raw provider — no agent scaffolding.

    ``rival_provider`` is one of the provider keys registered with
    :func:`cyrenza.llm.providers.get_provider` (``anthropic``,
    ``openai``, ``google``). Returns ``(response_text, model_id)``.
    """
    from cyrenza.llm.providers import BlockDelta, get_provider
    from cyrenza.llm.registry import get_model

    model = get_model(rival_model)
    provider = get_provider(rival_provider)
    parts: list[str] = []
    async for event in provider.stream(
        model=model,
        system_prompt=_RIVAL_NEUTRAL_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": prompt}],
        tools=None,
        temperature=0.3,
        max_tokens=4000,
    ):
        if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
            parts.append(event.text)
    return "".join(parts), model.model_id


async def run_head_to_head(
    *,
    agent,
    prompts: Iterable[str],
    rival_provider: str,
    rival_model: str,
    reference_answers: Mapping[str, str] | None = None,
) -> HeadToHeadSummary:
    """Run every prompt through the Cyrenza agent AND the rival model,
    score both with the same judge ensemble, and return a summary.

    Parameters
    ----------
    agent
        A loaded Cyrenza agent (``AgentRegistry.get(agent_id)``).
    prompts
        Iterable of prompt strings. Typically a curated benchmark set
        (e.g. 100 credit-memo prompts).
    rival_provider
        ``"anthropic" | "openai" | "google"`` — the raw provider to
        compare against.
    rival_model
        Model id registered with the LLM registry (e.g.
        ``claude-sonnet-4-6``, ``gpt-5-4``, ``gemini-2-5-pro``).
    reference_answers
        Optional prompt → reference string mapping for the judge.

    Returns
    -------
    HeadToHeadSummary
    """
    from cyrenza.eval.runner import EvalDatasetPrompt, _invoke_agent

    prompts_list = list(prompts)
    outcomes: list[HeadToHeadOutcome] = []
    cyrenza_wins = 0
    rival_wins = 0
    ties = 0
    cyrenza_composites: list[float] = []
    rival_composites: list[float] = []
    dim_deltas: dict[str, list[float]] = {dim: [] for dim in JUDGE_DIMENSIONS}

    for p in prompts_list:
        prompt_obj = EvalDatasetPrompt(
            prompt=p,
            reference_answer=(reference_answers or {}).get(p, ""),
        )
        # 1. Cyrenza side — full agent scaffolding.
        try:
            cyrenza_text, cyrenza_model = await _invoke_agent(
                agent,
                prompt_obj,
            )
        # rationale: head-to-head best-effort per prompt; one failure records zero score + continues
        except Exception as e:
            logger.warning(
                "head_to_head_cyrenza_failed",
                agent_id=agent.agent_id,
                error=str(e)[:200],
            )
            cyrenza_text, cyrenza_model = "", "unknown"

        # 2. Rival side — raw provider, neutral system prompt.
        try:
            rival_text, rival_model_id = await _invoke_rival(
                p,
                rival_provider=rival_provider,
                rival_model=rival_model,
            )
        # rationale: head-to-head best-effort per prompt; rival failure records zero score + continues
        except Exception as e:
            logger.warning(
                "head_to_head_rival_failed",
                rival_model=rival_model,
                error=str(e)[:200],
            )
            rival_text, rival_model_id = "", rival_model

        # 3. Score both through the same ensemble.
        cyrenza_ensemble: JudgeEnsembleResult = await score_response(
            prompt=p,
            response=cyrenza_text,
            reference_answer=prompt_obj.reference_answer or None,
            dataset_id=agent.agent_id,
        )
        rival_ensemble: JudgeEnsembleResult = await score_response(
            prompt=p,
            response=rival_text,
            reference_answer=prompt_obj.reference_answer or None,
            dataset_id=agent.agent_id,
        )

        cyrenza_dims = cyrenza_ensemble.median_dimension_scores()
        rival_dims = rival_ensemble.median_dimension_scores()

        outcome = HeadToHeadOutcome(
            prompt=p,
            cyrenza_response=cyrenza_text,
            cyrenza_model=cyrenza_model,
            cyrenza_composite=cyrenza_ensemble.composite,
            cyrenza_dimensions=cyrenza_dims,
            rival_response=rival_text,
            rival_provider=rival_provider,
            rival_model=rival_model_id,
            rival_composite=rival_ensemble.composite,
            rival_dimensions=rival_dims,
        )
        outcomes.append(outcome)
        cyrenza_composites.append(outcome.cyrenza_composite)
        rival_composites.append(outcome.rival_composite)
        for dim in JUDGE_DIMENSIONS:
            dim_deltas[dim].append(cyrenza_dims.get(dim, 0.0) - rival_dims.get(dim, 0.0))

        if outcome.cyrenza_composite > outcome.rival_composite:
            cyrenza_wins += 1
        elif outcome.rival_composite > outcome.cyrenza_composite:
            rival_wins += 1
        else:
            ties += 1

    def _mean(xs: list[float]) -> float:
        return sum(xs) / len(xs) if xs else 0.0

    return HeadToHeadSummary(
        agent_id=agent.agent_id,
        rival_provider=rival_provider,
        rival_model=rival_model,
        total_prompts=len(prompts_list),
        cyrenza_wins=cyrenza_wins,
        rival_wins=rival_wins,
        ties=ties,
        cyrenza_mean_composite=_mean(cyrenza_composites),
        rival_mean_composite=_mean(rival_composites),
        mean_dimension_deltas={dim: _mean(dim_deltas[dim]) for dim in JUDGE_DIMENSIONS},
        outcomes=outcomes,
    )
