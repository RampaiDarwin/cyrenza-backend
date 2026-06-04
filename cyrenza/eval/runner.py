"""Eval harness runner (Tranche 9 9A).

Executes one agent against its dataset, scores each response with
the judge, and persists an :class:`AgentEvalRunRow` per prompt.

Entry points:

* :func:`load_dataset` — read ``cyrenza/eval/datasets/<agent_id>.yaml``.
* :func:`run_one_prompt` — fire one prompt → agent → judge → row.
* :func:`run_dataset_for_agent` — walk every prompt in the dataset;
  used by the weekly scheduler.

Regression detection is computed here but only attached to the
persisted row — the reports module aggregates + surfaces.
"""

from __future__ import annotations

import hashlib
import statistics
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import structlog
import yaml
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from cyrenza.eval.judges import (
    JudgeEnsembleResult,
    score_response,
)
from cyrenza.models import AgentEvalRunRow

logger = structlog.get_logger(__name__)


DATASETS_DIR = Path(__file__).parent / "datasets"
# The runner guards against loading uncurated datasets — every file
# must declare a version.
DATASET_SCHEMA_VERSION = "t9.v1"


@dataclass
class EvalDatasetPrompt:
    """One curated prompt from a dataset YAML."""
    prompt: str
    expected_elements: list[str] = field(default_factory=list)
    rubric: str = ""
    reference_answer: str = ""
    tags: list[str] = field(default_factory=list)

    @property
    def prompt_hash(self) -> str:
        return hashlib.sha256(self.prompt.encode("utf-8")).hexdigest()[:32]


@dataclass
class EvalDataset:
    """Loaded dataset for one agent."""
    agent_id: str
    version: str
    prompts: list[EvalDatasetPrompt]
    # R9 — optional per-dataset judge override. When the YAML declares
    # ``judges: [model_id, ...]`` that list is forwarded to
    # :func:`score_response` and takes precedence over
    # ``settings.eval_judge_models``. When absent, the runner falls
    # through to the harness-wide ensemble. Mature agents can pin a
    # single cheaper judge; dev/staging agents can skip the ensemble
    # entirely.
    judges: list[str] = field(default_factory=list)


@dataclass
class EvalRunResult:
    """Outcome of one :func:`run_one_prompt` call."""
    agent_id: str
    prompt_hash: str
    scores: dict[str, float]
    composite: float
    judge_model: str
    agent_model: str
    response_chars: int
    duration_ms: int
    parse_issue: bool
    regression_flag: bool = False
    regression_delta: float | None = None
    row_id: str | None = None
    # Plan-3 Item #5 — cross-family ensemble breakdown.
    # ``judge_models`` matches the JSONB column shape (one entry per
    # judge in the ensemble); ``n_valid_judges`` is the count that did
    # NOT have ``parse_issue`` and contributed to the median composite.
    judge_models: list[dict[str, Any]] = field(default_factory=list)
    n_valid_judges: int = 0
    # T-AE Phase 0 P0.6 — which A/B branch produced this result.
    # None for non-A/B runs; True/False for the two branches of an
    # A/B pair.
    use_delegation: bool | None = None


@dataclass
class DelegationABResult:
    """Paired output of :func:`run_prompt_pair_for_ab`.

    Captures both branches (delegation on/off) plus the composite-score
    delta (``with_delegation.composite - without_delegation.composite``).
    Positive delta = delegation helped; negative = delegation hurt.
    The :mod:`cyrenza.eval.reports` module aggregates per-agent medians
    of this delta; the 5% kill-criterion lives there.
    """
    agent_id: str
    prompt_hash: str
    with_delegation: EvalRunResult
    without_delegation: EvalRunResult

    @property
    def composite_delta(self) -> float:
        return float(
            self.with_delegation.composite - self.without_delegation.composite
        )

    @property
    def delegation_helped(self) -> bool:
        """True iff the delta is strictly positive."""
        return self.composite_delta > 0.0


# ---------------------------------------------------------------------------
# Dataset loading
# ---------------------------------------------------------------------------


def load_dataset(agent_id: str) -> EvalDataset | None:
    """Read the dataset YAML for ``agent_id``. Returns None when the
    file is missing — the weekly job treats that as "no eval for this
    agent", not an error."""
    path = DATASETS_DIR / f"{agent_id}.yaml"
    if not path.is_file():
        logger.debug("eval_dataset_missing", agent_id=agent_id)
        return None

    try:
        raw = yaml.safe_load(path.read_text())
    except yaml.YAMLError as e:
        logger.warning("eval_dataset_yaml_error", agent_id=agent_id, error=str(e)[:200])
        return None

    if not isinstance(raw, dict):
        return None

    version = str(raw.get("version") or "").strip()
    if version != DATASET_SCHEMA_VERSION:
        logger.warning(
            "eval_dataset_version_mismatch",
            agent_id=agent_id, found=version,
            expected=DATASET_SCHEMA_VERSION,
        )
        return None

    prompts_raw = raw.get("prompts") or []
    if not isinstance(prompts_raw, list):
        return None

    prompts: list[EvalDatasetPrompt] = []
    for p in prompts_raw:
        if not isinstance(p, dict):
            continue
        text = str(p.get("prompt") or "").strip()
        if not text:
            continue
        prompts.append(EvalDatasetPrompt(
            prompt=text,
            expected_elements=list(p.get("expected_elements") or []),
            rubric=str(p.get("rubric") or ""),
            reference_answer=str(p.get("reference_answer") or ""),
            tags=list(p.get("tags") or []),
        ))

    judges_raw = raw.get("judges") or []
    judges: list[str] = []
    if isinstance(judges_raw, list):
        judges = [str(j).strip() for j in judges_raw if str(j).strip()]
    elif judges_raw:
        logger.warning(
            "eval_dataset_judges_field_ignored",
            agent_id=agent_id, found=type(judges_raw).__name__,
        )

    return EvalDataset(
        agent_id=agent_id, version=version, prompts=prompts,
        judges=judges,
    )


# ---------------------------------------------------------------------------
# Agent invocation — decoupled from the streaming pipeline
# ---------------------------------------------------------------------------


async def _invoke_agent(
    agent, prompt: EvalDatasetPrompt, *, model_id: str | None = None,
) -> tuple[str, str]:
    """Fire ``prompt.prompt`` against the agent, return (text, model_used).

    The eval harness must NOT go through the full chat pipeline (that
    would require conversations, DB writes, SSE, memory recall, etc.).
    Instead we build a minimal system prompt and make one LLM call
    with the agent's tools DISABLED — the eval measures response
    quality, not tool orchestration.
    """
    from cyrenza.llm.providers import BlockDelta, get_provider
    from cyrenza.llm.registry import get_model, resolve_model
    from cyrenza.pipeline.prompt import build_system_prompt

    system_prompt = build_system_prompt(agent.spec, [], {})
    model = get_model(model_id) if model_id else resolve_model("advanced")
    provider = get_provider(model.provider)
    text_parts: list[str] = []
    async for event in provider.stream(
        model=model, system_prompt=system_prompt,
        messages=[{"role": "user", "content": prompt.prompt}],
        tools=None,
        temperature=float(agent.spec.get("model", {}).get("temperature", 0.3)),
        max_tokens=4000,
    ):
        if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
            text_parts.append(event.text)
    return "".join(text_parts), model.model_id


# ---------------------------------------------------------------------------
# Regression detection
# ---------------------------------------------------------------------------


async def _compute_regression(
    *, agent_id: str, prompt_hash: str, new_composite: float,
    db: AsyncSession, tenant_id: str | None = None,
) -> tuple[bool, float | None]:
    """Compare new_composite against the rolling 8-week baseline for
    the same (agent, prompt). Returns ``(flag, delta)``.

    * Baseline = mean of up to 8 prior composite scores for this
      (agent, prompt).
    * Stdev floor = max(prior stdev, 0.3). Protects against tiny
      stdev when baseline is uniform.
    * Regression when new < baseline - stdev_floor * k where
      k = ``settings.eval_regression_stdev`` (default 1.5).

    PR5.F2 — when ``tenant_id`` is supplied, the baseline is restricted
    to rows of the same tenant (or rows where ``tenant_id IS NULL``,
    which represents the global suite). Without this, one tenant's
    eval improvement could flatten another tenant's regression
    baseline. Caller passes None to keep the historical
    cross-tenant aggregate behaviour for the global suite.
    """
    from cyrenza.config import get_settings
    settings = get_settings()
    k = float(getattr(settings, "eval_regression_stdev", 1.5) or 1.5)

    cutoff = datetime.now(timezone.utc) - timedelta(days=56)  # ~8 weeks
    where_clauses = [
        AgentEvalRunRow.agent_id == agent_id,
        AgentEvalRunRow.prompt_hash == prompt_hash,
        AgentEvalRunRow.run_at >= cutoff,
    ]
    if tenant_id is not None:
        # Tenant-scoped run: baseline must include same-tenant rows
        # plus the global suite (NULL tenant_id) so newly-onboarded
        # tenants still get a baseline before they accumulate eight
        # of their own runs.
        where_clauses.append(or_(
            AgentEvalRunRow.tenant_id == tenant_id,
            AgentEvalRunRow.tenant_id.is_(None),
        ))
    stmt = (
        select(AgentEvalRunRow.composite_score)
        .where(and_(*where_clauses))
        .order_by(AgentEvalRunRow.run_at.desc())
        .limit(8)
    )
    prior = [float(r[0]) for r in (await db.execute(stmt)).all() if r[0] is not None]
    if len(prior) < 2:
        return False, None

    baseline = statistics.mean(prior)
    stdev = statistics.stdev(prior) if len(prior) >= 2 else 0.0
    floor = max(stdev, 0.3)
    delta = round(new_composite - baseline, 3)
    flag = new_composite < (baseline - floor * k)
    return flag, delta


# ---------------------------------------------------------------------------
# Single-prompt runner
# ---------------------------------------------------------------------------


async def run_one_prompt(
    *,
    agent,
    prompt: EvalDatasetPrompt,
    dataset_version: str,
    db: AsyncSession,
    tenant_id: str | None = None,
    agent_model_id: str | None = None,
    judge_model_id: str | None = None,
    judge_models_override: list[str] | None = None,
    persist: bool = True,
    use_delegation: bool | None = None,
) -> EvalRunResult:
    """Invoke the agent, score the response, optionally persist the row.

    Returns :class:`EvalRunResult` regardless of persistence so tests
    can drive the runner without a DB.

    Parameters
    ----------
    use_delegation
        T-AE Phase 0 P0.6 — controls whether the ``delegate_agent``
        tool can fire during this run. ``True`` is production default
        (delegation enabled). ``False`` disables delegation via a
        ContextVar kill-switch for the duration of the invocation.
        ``None`` (default) means "don't change the current state" and
        leaves ``use_delegation`` NULL on the persisted row so
        back-compat runs aren't pulled into the A/B aggregation.
        :func:`run_prompt_pair_for_ab` is the canonical caller for
        non-None values.
    """
    started = time.monotonic()
    try:
        # Scope the ContextVar only when the caller wants a specific
        # branch — None preserves whatever is currently set (usually
        # True) so production and non-A/B eval paths don't change.
        from cyrenza.tools.delegate_agent import (
            delegation_disabled as _delegation_disabled,
        )
        from cyrenza.tools.delegate_agent import (
            delegation_enabled as _delegation_enabled,
        )
        if use_delegation is False:
            with _delegation_disabled():
                response, agent_model = await _invoke_agent(
                    agent, prompt, model_id=agent_model_id,
                )
        elif use_delegation is True:
            with _delegation_enabled():
                response, agent_model = await _invoke_agent(
                    agent, prompt, model_id=agent_model_id,
                )
        else:
            response, agent_model = await _invoke_agent(
                agent, prompt, model_id=agent_model_id,
            )
    # rationale: eval runner best-effort; per-prompt failure recorded in the report, not crashes the suite
    except Exception as e:
        logger.warning(
            "eval_agent_invocation_failed",
            agent_id=agent.agent_id, error=str(e)[:200],
        )
        response = ""
        agent_model = agent_model_id or "unknown"

    ensemble: JudgeEnsembleResult = await score_response(
        prompt=prompt.prompt, response=response,
        reference_answer=prompt.reference_answer or None,
        judge_model=judge_model_id,
        judge_models_override=judge_models_override,
        dataset_id=agent.agent_id,
    )
    # Plan-3 Item #5 — per-dimension medians across the trio so the
    # leaderboard's dimension means reflect the ensemble. The
    # composite is also already a median across the per-judge composites.
    median_scores = ensemble.median_dimension_scores()
    parse_issue = ensemble.n_valid == 0
    persistable_judge_models = ensemble.to_persistable()

    regression_flag = False
    regression_delta: float | None = None
    if persist and not parse_issue:
        regression_flag, regression_delta = await _compute_regression(
            agent_id=agent.agent_id, prompt_hash=prompt.prompt_hash,
            new_composite=ensemble.composite, db=db,
            tenant_id=tenant_id,
        )

    duration_ms = int((time.monotonic() - started) * 1000)
    row_id: str | None = None

    if persist:
        row = AgentEvalRunRow(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            agent_id=agent.agent_id,
            dataset_version=dataset_version,
            prompt_hash=prompt.prompt_hash,
            prompt_tags=list(prompt.tags),
            response_text_hash=(
                hashlib.sha256((response or "").encode("utf-8")).hexdigest()[:32]
            ),
            response_chars=len(response or ""),
            scores=dict(median_scores),
            composite_score=float(ensemble.composite),
            judge_model=ensemble.primary_judge_model,
            judge_models=persistable_judge_models,
            agent_model=agent_model,
            regression_flag=regression_flag,
            regression_delta=regression_delta,
            # T-AE Phase 0 P0.6 — record which A/B branch produced this
            # row. NULL when the caller didn't pass use_delegation, so
            # back-compat runs aren't pulled into the aggregation.
            use_delegation=use_delegation,
            duration_ms=duration_ms,
        )
        db.add(row)
        await db.flush()
        row_id = row.id

        # Metrics — one observation per dimension + regression counter.
        try:
            from cyrenza.observability.metrics import (
                record_agent_eval_regression,
                record_agent_eval_score,
            )
            for dim, val in median_scores.items():
                record_agent_eval_score(
                    agent_id=agent.agent_id, dimension=dim, score=float(val),
                )
            if regression_flag:
                record_agent_eval_regression(agent_id=agent.agent_id)
        # rationale: eval runner best-effort; per-prompt failure recorded in the report, not crashes the suite
        except Exception:
            pass

    return EvalRunResult(
        agent_id=agent.agent_id,
        prompt_hash=prompt.prompt_hash,
        scores=dict(median_scores),
        composite=ensemble.composite,
        judge_model=ensemble.primary_judge_model,
        agent_model=agent_model,
        response_chars=len(response or ""),
        duration_ms=duration_ms,
        parse_issue=parse_issue,
        regression_flag=regression_flag,
        regression_delta=regression_delta,
        row_id=row_id,
        judge_models=persistable_judge_models,
        n_valid_judges=ensemble.n_valid,
        use_delegation=use_delegation,
    )


# ---------------------------------------------------------------------------
# Whole-dataset runner (used by the weekly scheduler)
# ---------------------------------------------------------------------------


async def run_dataset_for_agent(
    *, agent, db: AsyncSession, tenant_id: str | None = None,
    max_prompts: int | None = None,
) -> list[EvalRunResult]:
    """Walk the agent's dataset YAML and evaluate every prompt.

    Returns the list of per-prompt :class:`EvalRunResult`. The caller
    commits — the runner only adds rows + flushes.
    """
    dataset = load_dataset(agent.agent_id)
    if dataset is None:
        return []

    prompts = dataset.prompts
    if max_prompts is not None:
        prompts = prompts[: int(max_prompts)]

    judges_override = dataset.judges or None

    results: list[EvalRunResult] = []
    for prompt in prompts:
        try:
            res = await run_one_prompt(
                agent=agent, prompt=prompt,
                dataset_version=dataset.version,
                db=db, tenant_id=tenant_id,
                judge_models_override=judges_override,
            )
        # rationale: eval runner best-effort; per-prompt failure recorded in the report, not crashes the suite
        except Exception as e:
            logger.warning(
                "eval_run_one_prompt_failed",
                agent_id=agent.agent_id,
                prompt_hash=prompt.prompt_hash,
                error=str(e)[:200],
            )
            continue
        results.append(res)
    return results


# ---------------------------------------------------------------------------
# A/B runner (T-AE Phase 0 P0.6 — delegate_agent validation)
# ---------------------------------------------------------------------------


async def run_prompt_pair_for_ab(
    *,
    agent,
    prompt: EvalDatasetPrompt,
    dataset_version: str,
    db: AsyncSession,
    tenant_id: str | None = None,
    agent_model_id: str | None = None,
    judge_models_override: list[str] | None = None,
    persist: bool = True,
) -> "DelegationABResult":
    """Run one prompt twice — once with delegation on, once with it off —
    and return both results as a :class:`DelegationABResult` including
    the composite-score delta.

    This is the primary driver for the delegation-validation programme:
    the weekly scheduler walks every eval dataset in A/B mode for a
    configurable window, and :func:`cyrenza.eval.reports.compute_delegation_ab_delta`
    aggregates the persisted rows per-agent to produce the verdict that
    drives the per-vertical kill-criterion.

    Both branches persist (unless ``persist=False``) so the A/B report
    can compute the delta from the DB alone — no in-memory pairing
    required.
    """
    from cyrenza.eval.runner import run_one_prompt  # self-import for mocking

    # Order deliberately: run WITHOUT first so the primed caches / RAG
    # index hits the SAME state on both branches. (Reversing the order
    # would let the with-delegation branch benefit from any warm-cache
    # side-effect the without-delegation branch leaves behind.)
    without = await run_one_prompt(
        agent=agent, prompt=prompt,
        dataset_version=dataset_version,
        db=db, tenant_id=tenant_id,
        agent_model_id=agent_model_id,
        judge_models_override=judge_models_override,
        persist=persist,
        use_delegation=False,
    )
    with_ = await run_one_prompt(
        agent=agent, prompt=prompt,
        dataset_version=dataset_version,
        db=db, tenant_id=tenant_id,
        agent_model_id=agent_model_id,
        judge_models_override=judge_models_override,
        persist=persist,
        use_delegation=True,
    )
    return DelegationABResult(
        agent_id=agent.agent_id,
        prompt_hash=prompt.prompt_hash,
        with_delegation=with_,
        without_delegation=without,
    )
