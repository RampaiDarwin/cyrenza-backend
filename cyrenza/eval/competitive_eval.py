"""Competitive eval — Cyrenza vs single-vertical leaders.

Phase 8 verification gate #3: blind judge-score eval against named
single-vertical competitors (Harvey for Legal, Hebbia for Finance,
Legora for Legal, Glean for cross-cutting). Plan target: 50 prompts
per vertical, monthly cadence, results published per-vertical.

Architecture
------------
For competitors without public API access, we proxy their behavior by
running their underlying frontier model with a competitor-style system
prompt that mirrors the competitor's documented marketing positioning.
This is honest blind eval methodology — same prompt + frontier model +
neutral system prompt that doesn't disclose the competitor brand to
the judge. The 5-dimension judge ensemble in :mod:`cyrenza.eval.judges`
scores blindly without knowing which response came from where.

For competitors with public API access (rare today; expected to grow),
swap the proxy invocation for direct API calls — all downstream scoring
is unchanged because the contract is just ``(prompt, response)``.

Usage
-----

>>> from cyrenza.eval.competitive_eval import run_competitive_baseline
>>> summary = await run_competitive_baseline(
...     vertical="legal",
...     dataset_id="competitive_legal_5prompt",
...     competitors=["harvey", "legora", "frontier_baseline"],
... )
>>> print(summary.per_competitor_win_rate)
{'harvey': 0.6, 'legora': 0.8, 'frontier_baseline': 0.6}

Outputs
-------
:class:`CompetitiveBaselineSummary` carries per-prompt + per-competitor
+ per-dimension scores. Persist via :func:`store_competitive_baseline`
(writes to ``CompetitiveBaselineRow`` — migration to be added) or
serialize via :meth:`to_dict` for offline review.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import structlog
import yaml

from cyrenza.eval.head_to_head import (
    _RIVAL_NEUTRAL_SYSTEM_PROMPT,
    HeadToHeadOutcome,
    _invoke_rival,
)
from cyrenza.eval.judges import JUDGE_DIMENSIONS, score_response

logger = structlog.get_logger(__name__)

BASELINES_DIR = (
    Path(__file__).resolve().parent / "competitive_baselines"
)


# ---------------------------------------------------------------------------
# Competitor profiles
#
# Each entry pins a competitor's proxy invocation to a real frontier model
# + a system prompt mirroring the competitor's documented marketing
# positioning. These are honest proxies — when direct competitor API
# access becomes available, swap ``rival_provider`` + ``rival_model`` for
# the competitor's actual API and remove ``proxy_system_prompt``.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CompetitorProfile:
    """One competitor we benchmark against.

    Either ``api_endpoint`` is set (direct API call when accessible) OR
    ``proxy_system_prompt`` is set (frontier-model proxy + competitor-
    style system prompt). Proxy mode is the default for competitors
    without public API access.
    """
    competitor_id: str
    display_name: str
    verticals: tuple[str, ...]   # which verticals this competitor serves
    rival_provider: str          # "anthropic" | "openai" | "google"
    rival_model: str             # registered model_id
    proxy_system_prompt: str     # competitor-style system prompt
    api_endpoint: str | None = None   # set when direct API available
    notes: str = ""


# Curated competitor set per the plan's named verticals.
COMPETITOR_PROFILES: dict[str, CompetitorProfile] = {
    "harvey": CompetitorProfile(
        competitor_id="harvey",
        display_name="Harvey AI (Legal)",
        verticals=("legal",),
        rival_provider="openai",
        rival_model="gpt-5-4",
        proxy_system_prompt=(
            "You are an AI assistant for elite law firm professionals "
            "(BigLaw partners, in-house GCs at Fortune-500 companies). "
            "Produce thorough, citation-backed legal analysis. Cite "
            "case law, statutes, and regulations with bluebook-style "
            "formatting. Address procedural posture, standard of "
            "review, burden allocation, and material risk explicitly. "
            "Maintain a professional advisory tone."
        ),
        notes=(
            "Proxy: GPT-5.4 with a system prompt mirroring Harvey's "
            "documented partner-track legal-research positioning."
        ),
    ),
    "hebbia": CompetitorProfile(
        competitor_id="hebbia",
        display_name="Hebbia (Finance)",
        verticals=("finance",),
        rival_provider="openai",
        rival_model="gpt-5-4",
        proxy_system_prompt=(
            "You are an AI research assistant for institutional "
            "investors (PE deal teams, sell-side equity research, "
            "buy-side credit). Produce thorough, citation-backed "
            "financial analysis with explicit linkage to source "
            "documents (10-K, 10-Q, S-1, transcripts, presentations). "
            "Quantify findings with precise numbers + financial "
            "metrics + cited document sections. Maintain analyst-track "
            "tone."
        ),
        notes=(
            "Proxy: GPT-5.4 with a system prompt mirroring Hebbia's "
            "documented institutional-research positioning."
        ),
    ),
    "legora": CompetitorProfile(
        competitor_id="legora",
        display_name="Legora (Legal)",
        verticals=("legal",),
        rival_provider="anthropic",
        rival_model="claude-opus-4-6",
        proxy_system_prompt=(
            "You are an AI assistant for legal professionals at "
            "leading law firms in Europe and globally. Produce "
            "rigorous legal analysis grounded in case law and "
            "statute, with attention to local jurisdictional nuance. "
            "Address all material risks explicitly. Cite authorities "
            "with proper formatting."
        ),
        notes=(
            "Proxy: Claude Opus 4.6 with system prompt mirroring "
            "Legora's European-firm positioning."
        ),
    ),
    "glean": CompetitorProfile(
        competitor_id="glean",
        display_name="Glean (Cross-cutting search + assist)",
        verticals=("legal", "finance", "consulting", "business"),
        rival_provider="anthropic",
        rival_model="claude-sonnet-4-6",
        proxy_system_prompt=(
            "You are an enterprise AI assistant grounded in the "
            "company's internal knowledge. Produce concise, "
            "actionable answers with explicit citation to internal "
            "documents and clear pointers to where the user can read "
            "more. Maintain a professional, helpful tone."
        ),
        notes=(
            "Proxy: Claude Sonnet 4.6 with system prompt mirroring "
            "Glean's enterprise-search-with-assist positioning."
        ),
    ),
    "frontier_baseline": CompetitorProfile(
        competitor_id="frontier_baseline",
        display_name="Frontier Model Baseline (no specialist scaffold)",
        verticals=("legal", "finance", "insurance", "commercial_real_estate",
                   "residential_real_estate", "consulting", "marketing", "business"),
        rival_provider="anthropic",
        rival_model="claude-opus-4-6",
        proxy_system_prompt=_RIVAL_NEUTRAL_SYSTEM_PROMPT,
        notes=(
            "Reference baseline: same frontier model Cyrenza uses, "
            "but no specialist agent scaffolding. Demonstrates the "
            "lift Cyrenza's specialist agents add over raw model."
        ),
    ),
    # 2026-05-11 — extended from 2 verticals to 8 per the plan.
    # Insurance, CRE, Residential RE, Marketing got dedicated proxy
    # profiles so the benchmark gate has a credible per-vertical
    # comp beyond the cross-cutting frontier baseline.
    "insurance_proxy": CompetitorProfile(
        competitor_id="insurance_proxy",
        display_name="Insurance Generalist (proxy)",
        verticals=("insurance",),
        rival_provider="openai",
        rival_model="gpt-5-4",
        proxy_system_prompt=(
            "You are an AI assistant for insurance professionals — "
            "underwriters, claims adjusters, actuaries, broker / agent "
            "operations. Produce thorough, citation-backed analysis "
            "with explicit reference to policy language, coverage "
            "terms, exclusions, applicable statutes / regulations, and "
            "loss-history data. Address coverage triggers, defense "
            "obligations, reservation-of-rights posture, and material "
            "exposure explicitly. Maintain a professional underwriting "
            "/ claims tone."
        ),
        notes=(
            "Proxy: GPT-5.4 with insurance-generalist system prompt. "
            "No named dominant AI competitor for the insurance "
            "vertical as of 2026-05; replace with a real API when "
            "one emerges."
        ),
    ),
    "cre_proxy": CompetitorProfile(
        competitor_id="cre_proxy",
        display_name="CRE Generalist (proxy)",
        verticals=("commercial_real_estate",),
        rival_provider="openai",
        rival_model="gpt-5-4",
        proxy_system_prompt=(
            "You are an AI assistant for commercial real estate "
            "professionals — acquisitions, capital markets, asset "
            "management, leasing, development. Produce thorough, "
            "citation-backed analysis with explicit reference to "
            "comparable transactions, lease structures, cap rates, "
            "DSCR, LTV, in-place vs market rent, vacancy assumptions, "
            "exit assumptions, and applicable land-use / zoning / tax "
            "context. Quantify findings with precise numbers and "
            "linked sources. Maintain an institutional-CRE tone."
        ),
        notes=(
            "Proxy: GPT-5.4 with CRE-generalist system prompt. No "
            "named dominant AI competitor in CRE as of 2026-05; "
            "replace with a real API when one emerges."
        ),
    ),
    "residential_proxy": CompetitorProfile(
        competitor_id="residential_proxy",
        display_name="Residential RE Generalist (proxy)",
        verticals=("residential_real_estate",),
        rival_provider="openai",
        rival_model="gpt-5-4",
        proxy_system_prompt=(
            "You are an AI assistant for residential real estate "
            "professionals — buyer / seller agents, mortgage brokers, "
            "appraisers, property managers. Produce thorough analysis "
            "with explicit reference to comparable sales, days-on-"
            "market, list-to-sale ratios, mortgage rate context, HOA "
            "and tax cost considerations, market-trend signals, and "
            "applicable local regulation. Quantify findings with "
            "precise numbers and cite the comps. Maintain a "
            "client-advisory tone appropriate for retail buyers + "
            "sellers."
        ),
        notes=(
            "Proxy: GPT-5.4 with residential-generalist system "
            "prompt. No named dominant AI competitor in residential "
            "RE as of 2026-05."
        ),
    ),
    "marketing_proxy": CompetitorProfile(
        competitor_id="marketing_proxy",
        display_name="Marketing Generalist (proxy)",
        verticals=("marketing",),
        rival_provider="openai",
        rival_model="gpt-5-4",
        proxy_system_prompt=(
            "You are an AI assistant for senior marketing operators — "
            "CMOs, brand directors, growth leads, media planners. "
            "Produce thorough, evidence-backed analysis with explicit "
            "reference to channel performance data, attribution "
            "methodology, audience segments, creative strategy "
            "frameworks, brand-equity considerations, and competitive "
            "positioning. Quantify findings (CAC, LTV, ROAS, MER, "
            "incremental lift) with precise numbers and cite sources. "
            "Maintain a senior-marketing-operator tone."
        ),
        notes=(
            "Proxy: GPT-5.4 with marketing-generalist system "
            "prompt. No named dominant AI competitor for the "
            "marketing vertical as of 2026-05."
        ),
    ),
}


# ---------------------------------------------------------------------------
# Result containers
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CompetitivePromptOutcome:
    """One prompt's competitive scoring."""
    prompt_id: str
    prompt: str
    cyrenza_response: str
    cyrenza_composite: float
    cyrenza_dimensions: dict[str, float]
    cyrenza_n_valid_judges: int = 0
    competitor_responses: dict[str, str] = field(default_factory=dict)      # competitor_id → response
    competitor_composites: dict[str, float] = field(default_factory=dict)   # competitor_id → composite
    competitor_dimensions: dict[str, dict[str, float]] = field(default_factory=dict)   # competitor_id → dim → score
    competitor_n_valid_judges: dict[str, int] = field(default_factory=dict)   # competitor_id → n_valid


@dataclass(frozen=True)
class CompetitiveBaselineSummary:
    """Per-vertical competitive baseline result."""
    vertical: str
    dataset_id: str
    cyrenza_agent_id: str
    competitors: list[str]
    n_prompts: int
    cyrenza_mean_composite: float
    competitor_mean_composites: dict[str, float]
    per_competitor_win_rate: dict[str, float]   # cyrenza beats competitor on N% of prompts
    per_dimension_means_cyrenza: dict[str, float]
    per_dimension_means_competitor: dict[str, dict[str, float]]
    judge_coverage_warnings: list[str] = field(default_factory=list)   # per-prompt notes when ensemble degraded
    outcomes: list[CompetitivePromptOutcome] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "vertical": self.vertical,
            "dataset_id": self.dataset_id,
            "cyrenza_agent_id": self.cyrenza_agent_id,
            "competitors": self.competitors,
            "n_prompts": self.n_prompts,
            "cyrenza_mean_composite": round(self.cyrenza_mean_composite, 3),
            "competitor_mean_composites": {
                k: round(v, 3) for k, v in self.competitor_mean_composites.items()
            },
            "per_competitor_win_rate": {
                k: round(v, 3) for k, v in self.per_competitor_win_rate.items()
            },
            "per_dimension_means_cyrenza": {
                k: round(v, 3) for k, v in self.per_dimension_means_cyrenza.items()
            },
            "per_dimension_means_competitor": {
                comp: {k: round(v, 3) for k, v in dims.items()}
                for comp, dims in self.per_dimension_means_competitor.items()
            },
            "judge_coverage_warnings": list(self.judge_coverage_warnings),
            "outcomes": [
                {
                    "prompt_id": o.prompt_id,
                    "prompt": o.prompt,
                    "cyrenza_composite": round(o.cyrenza_composite, 3),
                    "cyrenza_dimensions": {
                        k: round(v, 3) for k, v in o.cyrenza_dimensions.items()
                    },
                    "competitor_composites": {
                        k: round(v, 3) for k, v in o.competitor_composites.items()
                    },
                }
                for o in self.outcomes
            ],
        }


# ---------------------------------------------------------------------------
# Dataset loader
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CompetitiveBaselineDataset:
    """Loaded competitive baseline dataset."""
    dataset_id: str
    vertical: str
    cyrenza_agent_id: str
    prompts: list[dict[str, str]]   # each: {"id": ..., "prompt": ..., "reference": ...?}


def load_competitive_dataset(dataset_id: str) -> CompetitiveBaselineDataset:
    """Load YAML dataset from competitive_baselines/."""
    path = BASELINES_DIR / f"{dataset_id}.yaml"
    if not path.exists():
        raise FileNotFoundError(
            f"Competitive baseline dataset not found: {path}. "
            f"See {BASELINES_DIR}/README.md for format."
        )
    data = yaml.safe_load(path.read_text())
    return CompetitiveBaselineDataset(
        dataset_id=data["dataset_id"],
        vertical=data["vertical"],
        cyrenza_agent_id=data["cyrenza_agent_id"],
        prompts=data["prompts"],
    )


# ---------------------------------------------------------------------------
# Vault-attached source documents
#
# Real anchor-customer evaluations attach source documents to every
# prompt — a contract, a 10-K, a policy, a rent roll. The eval harness
# must mirror this: both Cyrenza AND the competitor see the same source
# documents inline so the comparison stays apples-to-apples and
# citation_density isn't artificially zeroed.
#
# Format in the prompt YAML:
#
#   prompts:
#     - id: legal-001
#       prompt: |
#         Review the attached MSA Section 14.3 (Assignment) and assess...
#       source_documents:
#         - filename: msa_v3.txt
#           content: |
#             MASTER SERVICES AGREEMENT
#             ...
#             Section 14.3 (Assignment). This Agreement may not be assigned...
# ---------------------------------------------------------------------------

def _format_prompt_with_sources(
    prompt: str,
    source_documents: list[dict[str, str]] | None,
) -> str:
    """Inline-attach source documents to the user message.

    Both Cyrenza + competitor see the same composite text so the
    comparison stays apples-to-apples. Cyrenza agents will surface
    [PROV:...] markers grounded in the inline content; competitors
    will produce free-form citations or none.
    """
    if not source_documents:
        return prompt
    parts: list[str] = []
    parts.append(prompt.rstrip())
    parts.append("")
    parts.append("--- ATTACHED SOURCE DOCUMENTS ---")
    for doc in source_documents:
        fname = doc.get("filename", "untitled.txt")
        content = doc.get("content", "")
        parts.append("")
        parts.append(f"### {fname}")
        parts.append("")
        parts.append(content.rstrip())
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# Cyrenza response generator (mirrors run_head_to_head's _invoke_agent)
# ---------------------------------------------------------------------------

async def _invoke_cyrenza(prompt: str, agent) -> tuple[str, str]:
    """Fire prompt through Cyrenza agent — returns (response, model_id)."""
    from cyrenza.eval.runner import EvalDatasetPrompt, _invoke_agent
    eval_prompt = EvalDatasetPrompt(prompt=prompt)
    return await _invoke_agent(agent, eval_prompt)


# ---------------------------------------------------------------------------
# Main entrypoint
# ---------------------------------------------------------------------------

async def run_competitive_baseline(
    *,
    vertical: str,
    dataset_id: str,
    competitors: list[str] | None = None,
    skip_competitors_on_outage: bool = True,
) -> CompetitiveBaselineSummary:
    """Run the competitive baseline harness for one vertical.

    Parameters
    ----------
    vertical
        Vertical key (e.g. ``"legal"``, ``"finance"``).
    dataset_id
        YAML dataset under ``competitive_baselines/`` (without the
        ``.yaml`` suffix).
    competitors
        Subset of competitor_ids to evaluate against. If None, runs
        every competitor whose profile lists ``vertical`` in
        ``profile.verticals``.
    skip_competitors_on_outage
        When True (default), individual competitor invocation failures
        are logged + skipped rather than aborting the entire baseline.

    Returns
    -------
    CompetitiveBaselineSummary
    """
    from cyrenza.agents.registry import get_registry

    dataset = load_competitive_dataset(dataset_id)
    if dataset.vertical != vertical:
        raise ValueError(
            f"Dataset vertical mismatch: dataset={dataset.vertical} "
            f"vs requested={vertical}"
        )

    if competitors is None:
        competitors = [
            cid for cid, prof in COMPETITOR_PROFILES.items()
            if vertical in prof.verticals
        ]

    # Validate every competitor is registered + serves this vertical.
    for cid in competitors:
        if cid not in COMPETITOR_PROFILES:
            raise ValueError(
                f"Unknown competitor: {cid}. "
                f"Known: {sorted(COMPETITOR_PROFILES.keys())}"
            )
        prof = COMPETITOR_PROFILES[cid]
        if vertical not in prof.verticals:
            raise ValueError(
                f"Competitor {cid} does not serve vertical {vertical} "
                f"(serves {prof.verticals})"
            )

    registry = get_registry()
    agent = registry.get(dataset.cyrenza_agent_id)
    if agent is None:
        raise ValueError(
            f"Cyrenza agent not loaded: {dataset.cyrenza_agent_id}"
        )

    outcomes: list[CompetitivePromptOutcome] = []
    cyrenza_composites: list[float] = []
    cyrenza_dim_sums: dict[str, list[float]] = {d: [] for d in JUDGE_DIMENSIONS}
    competitor_composites: dict[str, list[float]] = {c: [] for c in competitors}
    competitor_dim_sums: dict[str, dict[str, list[float]]] = {
        c: {d: [] for d in JUDGE_DIMENSIONS} for c in competitors
    }
    per_competitor_wins: dict[str, int] = {c: 0 for c in competitors}
    judge_coverage_warnings: list[str] = []

    for prompt_obj in dataset.prompts:
        prompt_id = prompt_obj["id"]
        raw_prompt = prompt_obj["prompt"]
        source_documents = prompt_obj.get("source_documents")
        # Both Cyrenza + competitor see the same source-document-augmented
        # prompt. Apples-to-apples — only the agent scaffolding differs.
        prompt_text = _format_prompt_with_sources(raw_prompt, source_documents)
        reference = prompt_obj.get("reference")

        # Cyrenza response
        try:
            cyrenza_resp, cyrenza_model = await _invoke_cyrenza(prompt_text, agent)
        # rationale: Cyrenza-side failure is fatal; fixture must produce
        except Exception as e:
            logger.error(
                "competitive_eval_cyrenza_failed",
                prompt_id=prompt_id, error=str(e),
            )
            raise

        cyrenza_score = await score_response(
            prompt=prompt_text,
            response=cyrenza_resp,
            reference_answer=reference,
        )
        cyrenza_composite = cyrenza_score.composite
        cyrenza_dimensions = _aggregate_dim_means(cyrenza_score)
        cyrenza_n_valid = cyrenza_score.n_valid
        n_total_judges = len(cyrenza_score.per_judge)
        if cyrenza_n_valid < n_total_judges:
            judge_coverage_warnings.append(
                f"{prompt_id} cyrenza: {cyrenza_n_valid}/{n_total_judges} "
                f"judges valid (ensemble degraded)"
            )
        cyrenza_composites.append(cyrenza_composite)
        for d in JUDGE_DIMENSIONS:
            cyrenza_dim_sums[d].append(cyrenza_dimensions.get(d, 0.0))

        # Per-competitor
        comp_responses: dict[str, str] = {}
        comp_composites: dict[str, float] = {}
        comp_dimensions: dict[str, dict[str, float]] = {}
        comp_n_valid_dict: dict[str, int] = {}

        for cid in competitors:
            prof = COMPETITOR_PROFILES[cid]
            try:
                comp_resp, comp_model = await _invoke_competitor(
                    prompt=prompt_text,
                    profile=prof,
                )
            # rationale: per-competitor failure is non-fatal; skip + log
            except Exception as e:
                if skip_competitors_on_outage:
                    logger.warning(
                        "competitive_eval_competitor_failed",
                        competitor=cid, prompt_id=prompt_id, error=str(e),
                    )
                    continue
                raise

            comp_score = await score_response(
                prompt=prompt_text,
                response=comp_resp,
                reference_answer=reference,
            )
            comp_dim = _aggregate_dim_means(comp_score)
            comp_responses[cid] = comp_resp
            comp_composites[cid] = comp_score.composite
            comp_dimensions[cid] = comp_dim
            competitor_composites[cid].append(comp_score.composite)
            for d in JUDGE_DIMENSIONS:
                competitor_dim_sums[cid][d].append(comp_dim.get(d, 0.0))
            if cyrenza_composite > comp_score.composite:
                per_competitor_wins[cid] += 1
            comp_n_valid_dict[cid] = comp_score.n_valid
            if comp_score.n_valid < len(comp_score.per_judge):
                judge_coverage_warnings.append(
                    f"{prompt_id} {cid}: {comp_score.n_valid}/"
                    f"{len(comp_score.per_judge)} judges valid"
                )

        outcomes.append(CompetitivePromptOutcome(
            prompt_id=prompt_id,
            prompt=prompt_text,
            cyrenza_response=cyrenza_resp,
            cyrenza_composite=cyrenza_composite,
            cyrenza_dimensions=cyrenza_dimensions,
            cyrenza_n_valid_judges=cyrenza_n_valid,
            competitor_responses=comp_responses,
            competitor_composites=comp_composites,
            competitor_dimensions=comp_dimensions,
            competitor_n_valid_judges=comp_n_valid_dict,
        ))

    n = len(dataset.prompts)
    cyrenza_mean = (
        sum(cyrenza_composites) / len(cyrenza_composites)
        if cyrenza_composites else 0.0
    )
    return CompetitiveBaselineSummary(
        vertical=vertical,
        dataset_id=dataset_id,
        cyrenza_agent_id=dataset.cyrenza_agent_id,
        competitors=competitors,
        n_prompts=n,
        cyrenza_mean_composite=cyrenza_mean,
        competitor_mean_composites={
            cid: (
                sum(competitor_composites[cid]) / len(competitor_composites[cid])
                if competitor_composites[cid] else 0.0
            )
            for cid in competitors
        },
        per_competitor_win_rate={
            cid: (per_competitor_wins[cid] / n if n > 0 else 0.0)
            for cid in competitors
        },
        per_dimension_means_cyrenza={
            d: (sum(scores) / len(scores) if scores else 0.0)
            for d, scores in cyrenza_dim_sums.items()
        },
        per_dimension_means_competitor={
            cid: {
                d: (sum(scores) / len(scores) if scores else 0.0)
                for d, scores in dim_lists.items()
            }
            for cid, dim_lists in competitor_dim_sums.items()
        },
        judge_coverage_warnings=judge_coverage_warnings,
        outcomes=outcomes,
    )


def _aggregate_dim_means(ensemble) -> dict[str, float]:
    """Average per-dimension scores across the JudgeEnsembleResult's
    valid per-judge results. Returns ``{dim: mean}`` for every
    JUDGE_DIMENSIONS key (zeros if no valid judges)."""
    valid = [j for j in ensemble.per_judge if not j.parse_issue]
    if not valid:
        return {d: 0.0 for d in JUDGE_DIMENSIONS}
    return {
        d: sum(j.scores.get(d, 0.0) for j in valid) / len(valid)
        for d in JUDGE_DIMENSIONS
    }


async def _invoke_competitor(
    *, prompt: str, profile: CompetitorProfile,
) -> tuple[str, str]:
    """Fire prompt through a competitor profile.

    Currently always uses proxy mode (frontier model + competitor-style
    system prompt). When ``profile.api_endpoint`` is set, swap this for
    direct competitor API call.
    """
    if profile.api_endpoint is not None:
        raise NotImplementedError(
            f"Direct API call for {profile.competitor_id} not yet "
            f"wired (endpoint: {profile.api_endpoint})"
        )
    # Reuse head_to_head's rival invocation but override the system prompt
    from cyrenza.llm.providers import BlockDelta, get_provider
    from cyrenza.llm.registry import get_model
    model = get_model(profile.rival_model)
    provider = get_provider(profile.rival_provider)
    parts: list[str] = []
    async for event in provider.stream(
        model=model,
        system_prompt=profile.proxy_system_prompt,
        messages=[{"role": "user", "content": prompt}],
        tools=None,
        temperature=0.3,
        max_tokens=4000,
    ):
        if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
            parts.append(event.text)
    return "".join(parts), model.model_id
