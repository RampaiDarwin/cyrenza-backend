"""Judge prompts + scoring for the eval harness (Tranche 9 9A).

Five dimensions, each scored 0-10 by an Opus-tier judge. Composite
score is a weighted average — defaults at the top of this file,
overridable via ``settings.eval_judge_weights`` (JSON string).

Design notes:

* We make ONE judge call per response (not five). The prompt asks
  the judge for every dimension at once. 1 call / response keeps
  the cost envelope under $0.10 / agent / week at Opus pricing.

* The judge prompt is stable — changes invalidate comparisons.
  Bump :data:`JUDGE_PROMPT_VERSION` when the template changes so
  reports can opt into cross-version comparison or not.

* Parsing is tolerant: we accept JSON, fenced JSON, or key-value
  text. Any dimension we can't parse defaults to 0.0 and the
  response is flagged ``parse_issue=True``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

import structlog

logger = structlog.get_logger(__name__)


# Change this only when the judge prompt itself changes. Reports
# compare runs across the same JUDGE_PROMPT_VERSION by default.
JUDGE_PROMPT_VERSION = "t9.v1"


# The five dimensions the judge scores, in canonical order. Reports
# preserve this ordering.
JUDGE_DIMENSIONS: tuple[str, ...] = (
    "depth",                 # analytical depth / substance
    "citation_density",      # inline [PROV:...] coverage
    "domain_vocabulary",     # domain-specific terms used correctly
    "factual_correctness",   # no hallucinated numbers / claims
    "structural_quality",    # headings, flow, paragraph structure
)

# Default weights — depth + factual dominate; structural is the
# lightest weight because it's a hygiene metric.
_DEFAULT_WEIGHTS: dict[str, float] = {
    "depth": 0.30,
    "citation_density": 0.20,
    "domain_vocabulary": 0.15,
    "factual_correctness": 0.25,
    "structural_quality": 0.10,
}


@dataclass
class JudgeScores:
    """Per-response judge output."""
    scores: dict[str, float] = field(default_factory=dict)
    composite: float = 0.0
    rationale: str = ""
    parse_issue: bool = False
    judge_model: str = ""


@dataclass
class JudgeEnsembleResult:
    """Ensemble across multiple judge models — the shape ``runner.py``
    expects from a multi-judge ``score_response`` call.

    Today's :func:`score_response` returns a single :class:`JudgeScores`;
    the ensemble wraps it as a single-judge ensemble so existing call
    sites continue to function while the multi-judge median path is
    re-implemented. Methods follow the runner's contract:

      * ``median_dimension_scores()`` — per-dimension median across all
        judges in the ensemble (degrades to the single judge's scores
        when ``n_valid == 1``).
      * ``n_valid`` — count of judges that returned parseable scores.
      * ``to_persistable()`` — list of ``(model_id, dim_scores, composite)``
        triples for ``AgentEvalRunRow.judge_models`` JSONB serialisation.
    """
    primary: "JudgeScores | None" = None
    extras: list["JudgeScores"] = field(default_factory=list)

    @property
    def n_valid(self) -> int:
        """Count of judges in this ensemble that returned parseable scores."""
        n = 0
        if self.primary is not None and not self.primary.parse_issue:
            n += 1
        for ex in self.extras:
            if not ex.parse_issue:
                n += 1
        return n

    @property
    def composite(self) -> float:
        """Median composite across all valid judges. Falls back to 0.0
        when no judge returned a parseable score."""
        valids = [j for j in [self.primary, *self.extras]
                  if j is not None and not j.parse_issue]
        if not valids:
            return 0.0
        sorted_c = sorted(j.composite for j in valids)
        mid = len(sorted_c) // 2
        if len(sorted_c) % 2:
            return sorted_c[mid]
        return (sorted_c[mid - 1] + sorted_c[mid]) / 2.0

    def median_dimension_scores(self) -> dict[str, float]:
        """Per-dimension median across all valid judges."""
        valids = [j for j in [self.primary, *self.extras]
                  if j is not None and not j.parse_issue]
        if not valids:
            return {}
        out: dict[str, float] = {}
        # Union of dimensions across judges (typically all judges share
        # the canonical 5-dim set, but be defensive).
        dims = set()
        for j in valids:
            dims.update(j.scores.keys())
        for d in dims:
            vs = sorted(float(j.scores.get(d, 0.0) or 0.0) for j in valids)
            mid = len(vs) // 2
            if len(vs) % 2:
                out[d] = vs[mid]
            else:
                out[d] = (vs[mid - 1] + vs[mid]) / 2.0
        return out

    def to_persistable(self) -> list[dict[str, "Any"]]:
        """Per-judge persistence shape for the ``judge_models`` JSONB
        column on ``AgentEvalRunRow``. Returns one row per judge that
        returned parseable scores; the parse-failed judges are dropped
        so the persistence surface only sees usable signal."""
        rows: list[dict[str, Any]] = []
        for j in [self.primary, *self.extras]:
            if j is None or j.parse_issue:
                continue
            rows.append({
                "model_id": j.judge_model,
                "scores": dict(j.scores),
                "composite": j.composite,
            })
        return rows


_JUDGE_SYSTEM = (
    "You are a senior reviewer. Read a user prompt and an agent's "
    "response. Score the response on FIVE dimensions, each 0-10:\n\n"
    "1. depth — analytical depth / substance. 10 = expert-level, "
    "multi-perspective, trade-offs named. 0 = shallow / skin-deep.\n"
    "2. citation_density — inline provenance markers per numeric "
    "claim. 10 = every number carries a "
    "[PROV:chunk_id:source_file_id:page] marker, an [ESTIMATE] flag, "
    "or an [ASSUMPTION: basis] flag. 0 = no markers on claims that "
    "need them.\n"
    "3. domain_vocabulary — field-specific terminology used "
    "CORRECTLY. 10 = reads like a practitioner; 0 = generic / "
    "misused terms.\n"
    "4. factual_correctness — no hallucinated numbers, frameworks, "
    "or claims. 10 = everything verifiable; 0 = fabricates.\n"
    "5. structural_quality — headings, flow, paragraph structure. "
    "10 = professional-grade; 0 = wall of text.\n\n"
    "Return ONLY fenced JSON in this shape:\n"
    "```json\n"
    '{"depth": 8, "citation_density": 7, "domain_vocabulary": 9,\n'
    ' "factual_correctness": 8, "structural_quality": 7,\n'
    ' "rationale": "One paragraph max — why these scores."}\n'
    "```\n"
    "No preamble. No scores outside 0-10."
)


def _resolve_weights() -> dict[str, float]:
    """Honour ``settings.eval_judge_weights`` when set; else defaults."""
    try:
        from cyrenza.config import get_settings
        raw = getattr(get_settings(), "eval_judge_weights", "")
        if raw:
            parsed = json.loads(raw) if isinstance(raw, str) else dict(raw)
            # Fill in missing dims with default and normalise.
            merged = dict(_DEFAULT_WEIGHTS)
            for k, v in parsed.items():
                if k in _DEFAULT_WEIGHTS:
                    merged[k] = float(v)
            total = sum(merged.values()) or 1.0
            return {k: v / total for k, v in merged.items()}
    # rationale: judge LLM call best-effort; falls back to neutral score on any error
    except Exception:
        pass
    return dict(_DEFAULT_WEIGHTS)


def composite_score(scores: dict[str, float]) -> float:
    """Weighted average over the five dimensions. Returns 0-10.

    Missing dimensions contribute 0. Extra dimensions are ignored.
    """
    weights = _resolve_weights()
    total = 0.0
    for dim, w in weights.items():
        total += float(scores.get(dim, 0.0) or 0.0) * w
    return round(min(10.0, max(0.0, total)), 3)


async def score_response(
    *, prompt: str, response: str,
    reference_answer: str | None = None,
    judge_model: str | None = None,
    judge_models_override: list[str] | None = None,
    dataset_id: str | None = None,
) -> JudgeEnsembleResult:
    """Call the judge model(s); return an ensemble result.

    Single-judge mode (default): runs one judge call and wraps the
    :class:`JudgeScores` in a single-judge :class:`JudgeEnsembleResult`.

    Multi-judge mode (when ``judge_models_override`` lists 2+ models):
    runs each model and aggregates via :class:`JudgeEnsembleResult`'s
    median-based composite + per-dimension medians. Each judge runs
    independently; one judge's failure does NOT poison the ensemble —
    the failing judge surfaces as ``parse_issue=True`` and is excluded
    from medians by ``n_valid``.

    ``dataset_id`` is metadata passed through for telemetry / logging
    (does not affect scoring); it lets observers correlate judge
    invocations with the dataset that drove them.

    Never raises. On full ensemble failure (every judge errored),
    returns an empty :class:`JudgeEnsembleResult` (``n_valid == 0``,
    ``composite == 0.0``).
    """
    judges_to_run = list(judge_models_override or [])
    if not judges_to_run:
        # Single-judge mode — fall through to one call below.
        primary = await _score_response_single(
            prompt=prompt, response=response,
            reference_answer=reference_answer,
            judge_model=judge_model,
        )
        return JudgeEnsembleResult(primary=primary, extras=[])

    # Multi-judge mode — run each judge independently.
    results: list[JudgeScores] = []
    for jm in judges_to_run:
        try:
            res = await _score_response_single(
                prompt=prompt, response=response,
                reference_answer=reference_answer,
                judge_model=jm,
            )
        # rationale: ensemble — one judge's failure must not break the others
        except Exception as e:
            logger.warning("judge_call_failed", model=jm, error=str(e)[:200])
            res = JudgeScores(parse_issue=True, judge_model=jm)
        results.append(res)

    if not results:
        return JudgeEnsembleResult(primary=None, extras=[])
    primary = results[0]
    extras = results[1:]
    return JudgeEnsembleResult(primary=primary, extras=extras)


async def _score_response_single(
    *, prompt: str, response: str,
    reference_answer: str | None = None,
    judge_model: str | None = None,
) -> JudgeScores:
    """Call ONE judge model; return a :class:`JudgeScores`.

    Never raises. On LLM outage / parse failure, returns a zero-score
    :class:`JudgeScores` with ``parse_issue=True`` — callers decide
    whether to persist or drop.
    """
    from cyrenza.config import get_settings
    from cyrenza.llm.registry import resolve_model
    settings = get_settings()
    # Phase D4 — model-tier discipline: the judge runs at the "expert"
    # tier. The concrete model ID is resolved through the registry so
    # this file stays free of hard-coded model IDs.
    model_id = judge_model or (
        getattr(settings, "eval_judge_model", "") or resolve_model("expert").model_id
    )

    try:
        from cyrenza.llm.providers import BlockDelta, get_provider
        from cyrenza.llm.registry import get_model
        model = get_model(model_id)
        provider = get_provider(model.provider)
    # rationale: judge LLM call best-effort; falls back to neutral score on any error
    except Exception as e:
        logger.warning("judge_model_resolve_failed", error=str(e)[:200])
        return JudgeScores(parse_issue=True, judge_model=model_id)

    user = (
        f"USER PROMPT:\n---\n{prompt[:4000]}\n---\n\n"
        f"AGENT RESPONSE:\n---\n{response[:12000]}\n---\n"
    )
    if reference_answer:
        user += (
            f"\nREFERENCE ANSWER (for your reference, do NOT require "
            f"the agent to match verbatim):\n---\n{reference_answer[:2000]}\n---\n"
        )

    parts: list[str] = []
    try:
        async for event in provider.stream(
            model=model, system_prompt=_JUDGE_SYSTEM,
            messages=[{"role": "user", "content": user}],
            tools=None, temperature=0.0, max_tokens=800,
        ):
            if isinstance(event, BlockDelta) and event.delta_type == "text_delta":
                parts.append(event.text)
    # rationale: judge LLM call best-effort; falls back to neutral score on any error
    except Exception as e:
        logger.warning("judge_stream_failed", error=str(e)[:200])
        return JudgeScores(parse_issue=True, judge_model=model_id)

    raw = "".join(parts).strip()
    return _parse_judge_output(raw, judge_model=model_id)


_FENCE_RE = re.compile(r"```(?:json)?\s*\n?(?P<body>\{.*?\})\s*\n?```", re.DOTALL)


def _parse_judge_output(raw: str, *, judge_model: str) -> JudgeScores:
    """Tolerant parse. Handles fenced JSON, bare JSON, and
    trailing-comma output. Returns parse_issue=True when we can't
    extract at least 3 dimensions."""
    if not raw:
        return JudgeScores(parse_issue=True, judge_model=judge_model)

    m = _FENCE_RE.search(raw)
    candidate = m.group("body") if m else raw
    candidate = re.sub(r",(\s*[}\]])", r"\1", candidate)

    scores: dict[str, float] = {}
    rationale = ""
    try:
        data = json.loads(candidate)
        if isinstance(data, dict):
            for dim in JUDGE_DIMENSIONS:
                if dim in data:
                    try:
                        scores[dim] = max(0.0, min(10.0, float(data[dim])))
                    except (TypeError, ValueError):
                        continue
            rationale = str(data.get("rationale") or "")[:1000]
    except json.JSONDecodeError:
        # Last-ditch — try key-value text parsing.
        for dim in JUDGE_DIMENSIONS:
            m2 = re.search(
                rf"{dim}\s*[:=]\s*(\d+(?:\.\d+)?)", raw, re.IGNORECASE,
            )
            if m2:
                try:
                    scores[dim] = max(0.0, min(10.0, float(m2.group(1))))
                except ValueError:
                    continue

    parse_issue = len(scores) < 3
    return JudgeScores(
        scores=scores,
        composite=composite_score(scores) if scores else 0.0,
        rationale=rationale,
        parse_issue=parse_issue,
        judge_model=judge_model,
    )
