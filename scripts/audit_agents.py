"""Agent professionalism audit — scores each of the 80 agents on 5 dimensions.

Dimensions (each 0-5):
  1. persona_clarity       — completeness of the Phase 2 persona block
  2. few_shot_quality      — count AND depth of few-shot examples
  3. tool_narration        — coverage of declared tools by narration templates
  4. framework_methodology — named frameworks / methodologies in the system_prompt
  5. objectives_quality    — v3 objective/outcome clarity: declared deliverables
                             (`produces`) + scope boundaries in the system_prompt
                             (legacy `objectives:` lists still scored when present)

Outputs:
  * `agent_health_report.md` — ranked table per industry + flagged failures
  * exit code 0 when every agent scores ≥ 3.0 on every dimension, else 1

Run
---
    python scripts/audit_agents.py             # writes report, exits 0/1
    python scripts/audit_agents.py --ci        # same, suitable for CI
    python scripts/audit_agents.py --json      # emit a JSON summary to stdout
    python scripts/audit_agents.py --threshold 3.5  # stricter gate
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:
    print("PyYAML is required", file=sys.stderr)
    sys.exit(2)


# ---------------------------------------------------------------------------
# Dictionaries
# ---------------------------------------------------------------------------

# Widely-used named frameworks / methodologies. Presence in the system_prompt
# signals domain authority. Regex-matched case-insensitively.
FRAMEWORKS = [
    # General strategy / consulting
    r"\bVRIO\b", r"\bSWOT\b", r"\bMECE\b", r"\bPyramid Principle\b",
    r"\bPorter'?s Five Forces\b", r"\b7S\b|\bMcKinsey 7S\b", r"\bBCG Matrix\b",
    r"\bAnsoff\b", r"\bBalanced Scorecard\b", r"\bValue Chain\b",
    r"\bPESTLE?\b", r"\bGap Analysis\b",
    # Ops / Lean
    r"\bTIMWOODS\b|\bDOWNTIME\b", r"\b5-?Why\b|\bFive ?Whys?\b", r"\bKaizen\b",
    r"\bSix Sigma\b|\bDMAIC\b", r"\bKanban\b", r"\bLean\b", r"\bRACI\b",
    r"\bCOPQ\b", r"\bOKR\b", r"\bKPI\b", r"\bSLA\b",
    # Finance / valuation
    r"\bDCF\b", r"\bWACC\b", r"\bBrinson\b", r"\bIRR\b", r"\bMOIC\b",
    r"\bTVPI\b", r"\bDPI\b", r"\bEBITDA\b", r"\bCAPM\b", r"\bDuPont\b",
    r"\bFCF\b", r"\bEV\b", r"\bNPV\b", r"\bCAPEX\b", r"\bOPEX\b",
    r"\bJ[- ]curve\b", r"\bwaterfall\b",
    # Credit / risk
    r"\bProbability[- ]of[- ]Default\b|\bPD\b", r"\bLoss ?Given ?Default\b|\bLGD\b",
    r"\bEAD\b", r"\bVaR\b", r"\bCVaR\b", r"\bstress test(?:ing)?\b",
    # Legal
    r"\bUSPAP\b", r"\bIRAC\b", r"\bUCC\b", r"\bGAAP\b", r"\bIFRS\b",
    r"\bSEC\b", r"\bHIPAA\b", r"\bGDPR\b", r"\bSOX\b",
    r"\bBluebook\b", r"\bFRCP\b", r"\bFRE\b", r"\bDaubert\b",
    r"\bstare decisis\b", r"\bBates\b", r"\bprivilege log\b",
    r"\bspoliation\b", r"\bjudicial notice\b", r"\bburden of proof\b",
    # Real estate
    r"\bCap Rate\b", r"\bNOI\b", r"\bDSCR\b", r"\bLTV\b", r"\bWALT\b",
    r"\bCMA\b", r"\bMAI\b", r"\bCCIM\b", r"\bARV\b", r"\bBOV\b",
    r"\brent ?roll\b", r"\babsorption\b",
    # Insurance
    r"\bTCOR\b", r"\bCPCU\b", r"\bloss ratio\b", r"\bcombined ratio\b",
    r"\bGWP\b|\bNWP\b", r"\bactuarial\b", r"\bunderwriting\b",
    r"\bsub-?limits?\b", r"\baggregat(?:e|ion)\b",
    # Marketing / brand / growth
    r"\bKapferer\b", r"\bAida\b|\bAIDA\b", r"\bJobs[- ]to[- ]be[- ]Done\b|\bJTBD\b",
    r"\b4Ps\b|\bFour P'?s\b", r"\bSTP\b", r"\bNPS\b", r"\bCAC\b", r"\bLTV:?CAC\b",
    r"\bCPM\b", r"\bCPA\b", r"\bROAS\b", r"\bchurn\b",
    r"\bunit economics\b", r"\bfunnel\b", r"\bcohort\b",
    # HR / Change
    r"\bKotter\b", r"\bADKAR\b", r"\bPrince ?2\b", r"\bPMI\b",
    # Research / analysis
    r"\bhypothesi[sz](?:es|is)\b", r"\btriangulat(?:e|ion)\b",
    r"\bbenchmark(?:ing)?\b", r"\bcompetitive analysis\b",
    r"\bscenario (?:analysis|planning)\b", r"\bsensitivit(?:y|ies)\b",
    r"\battribution\b", r"\bregression\b", r"\bclassification\b",
    # Consulting deliverable / proposal vocabulary
    r"\bissue tree\b", r"\bengagement letter\b", r"\bproposal\b",
    r"\bscope of work\b|\bSoW\b", r"\bwin theme\b", r"\bdiscriminator\b",
]

# Defensive-language anti-patterns that reduce the framework score slightly
# (not zeroed out — they may legitimately appear as boundary statements).
DEFENSIVE_OPENERS = [
    re.compile(r"^you are NOT\b", re.IGNORECASE | re.MULTILINE),
    re.compile(r"\bI cannot\b", re.IGNORECASE),
    re.compile(r"\bI'm not able to\b", re.IGNORECASE),
]

# Vague success-criteria phrases — penalize objectives that use them.
VAGUE_CRITERIA = [
    re.compile(r"\bhigh accuracy\b", re.IGNORECASE),
    re.compile(r"\bhigh quality\b", re.IGNORECASE),
    re.compile(r"\bgood (?:results|output)\b", re.IGNORECASE),
    re.compile(r"\bappropriate(?:ly)?\b", re.IGNORECASE),
    re.compile(r"\bas needed\b", re.IGNORECASE),
]


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------

DIMENSIONS = [
    "persona_clarity",
    "few_shot_quality",
    "tool_narration",
    "framework_methodology",
    "objectives_quality",
]


@dataclass
class AgentScore:
    agent_id: str
    industry: str
    archetype: str
    path: str
    scores: dict[str, float] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    @property
    def min_score(self) -> float:
        return min(self.scores.values()) if self.scores else 0.0

    @property
    def avg_score(self) -> float:
        return (sum(self.scores.values()) / len(self.scores)) if self.scores else 0.0


def score_persona(spec: dict[str, Any], notes: list[str]) -> float:
    p = spec.get("persona") or {}
    if not isinstance(p, dict):
        notes.append("persona is not a dict")
        return 0.0
    score = 0.0
    if (p.get("title") or "").strip():
        score += 1.5
    else:
        notes.append("persona.title missing")
    years = p.get("years_experience")
    if isinstance(years, int) and years >= 5:
        score += 1.5
    else:
        notes.append("persona.years_experience missing or <5")
    if (p.get("voice") or "").strip():
        score += 1.0
    else:
        notes.append("persona.voice missing")
    creds = p.get("credentials") or []
    if isinstance(creds, list) and len(creds) >= 1:
        score += 1.0
    return min(5.0, score)


def _fs_text_len(val: Any) -> int:
    """Approximate the length of a few-shot field. Strings use .split length;
    dicts/lists use the JSON length as a proxy for content richness."""
    if val is None:
        return 0
    if isinstance(val, str):
        return len(val.split())
    if isinstance(val, (dict, list)):
        return len(json.dumps(val, default=str).split())
    return 1


def score_few_shot(spec: dict[str, Any], notes: list[str]) -> float:
    examples = spec.get("few_shot_examples") or []
    if not isinstance(examples, list):
        return 0.0

    usable = []
    for ex in examples:
        if not isinstance(ex, dict):
            continue
        user = ex.get("user") or ex.get("input") or ""
        asst = ex.get("response") or ex.get("output") or ""
        ul = _fs_text_len(user)
        al = _fs_text_len(asst)
        if ul > 0 and al > 0:
            usable.append((ul, al))

    if len(usable) < 2:
        notes.append(f"few-shot count={len(usable)} (<2)")
        return 1.0

    score = 2.0  # base: we have >=2 usable examples
    if len(usable) >= 3:
        score += 1.0
    if len(usable) >= 5:
        score += 0.5
    # Depth bonus: average assistant length >= 80 words (or tokens-ish).
    avg_al = sum(al for _, al in usable) / len(usable)
    if avg_al >= 80:
        score += 1.0
    elif avg_al >= 40:
        score += 0.5
    else:
        notes.append(f"few-shot avg assistant length={avg_al:.0f} words (shallow)")
    # Cap
    return min(5.0, score)


def score_narration(spec: dict[str, Any], notes: list[str]) -> float:
    nt = spec.get("narration_templates") or {}
    if not isinstance(nt, dict) or not nt:
        notes.append("narration_templates missing/empty")
        return 0.0

    # Declared tool ids
    tools = spec.get("tools") or []
    tool_ids: list[str] = []
    for t in tools:
        if isinstance(t, str):
            tool_ids.append(t)
        elif isinstance(t, dict):
            tid = t.get("tool_id") or t.get("id")
            if tid:
                tool_ids.append(tid)
    if not tool_ids:
        # No tools declared — templates rendered as generic guidance. Give
        # modest credit just for having them.
        return 3.0 if nt else 1.0

    matched = [tid for tid in tool_ids if tid in nt]
    coverage = len(matched) / len(tool_ids)

    if coverage >= 0.9:
        score = 4.5
    elif coverage >= 0.7:
        score = 4.0
    elif coverage >= 0.5:
        score = 3.0
    elif coverage >= 0.3:
        score = 2.0
    else:
        notes.append(f"narration coverage={coverage:.0%} of declared tools")
        score = 1.0

    # Bonus: any templates use placeholders (signals nuance).
    if any("{" in t and "}" in t for t in nt.values()):
        score = min(5.0, score + 0.5)
    return score


def score_frameworks(spec: dict[str, Any], notes: list[str]) -> float:
    sp = spec.get("system_prompt") or ""
    if not isinstance(sp, str) or not sp:
        notes.append("system_prompt missing/empty")
        return 0.0

    matches = 0
    for pat in FRAMEWORKS:
        if re.search(pat, sp, re.IGNORECASE):
            matches += 1

    if matches >= 4:
        score = 5.0
    elif matches >= 2:
        score = 4.0
    elif matches >= 1:
        score = 3.0
    else:
        notes.append("no named framework/methodology found in system_prompt")
        score = 1.5

    # Small penalty for defensive openers.
    defensive_hits = sum(1 for pat in DEFENSIVE_OPENERS if pat.search(sp))
    if defensive_hits >= 3:
        score = max(0.0, score - 1.0)
        notes.append(f"defensive language occurrences={defensive_hits}")
    elif defensive_hits >= 1:
        score = max(0.0, score - 0.3)

    return score


def _score_legacy_objectives(spec: dict[str, Any], notes: list[str]) -> float:
    """Score objective blocks for specificity. Accepts three schema shapes:
      * list of strings (shortest form)
      * list of dicts with `success_criteria: [str, ...]` (plan schema)
      * list of dicts with `success_metrics: [{metric, target, measurement}, ...]`
        (v3 schema used across this repo)
    A solid objective contributes ~1 point; a vague one less; cap at 5.
    """
    obj = spec.get("objectives") or []
    if not isinstance(obj, list) or not obj:
        notes.append("objectives missing/empty")
        return 0.0

    total = 0.0
    all_text_for_vague: list[str] = []

    for entry in obj:
        # Bare string objective — partial credit only.
        if isinstance(entry, str) and entry.strip():
            total += 0.3
            all_text_for_vague.append(entry)
            continue
        if not isinstance(entry, dict):
            continue

        # Aggregate BOTH `success_criteria` and `success_metrics` — v3 YAMLs
        # mix the two. Each can hold strings OR dicts.
        raw = list(entry.get("success_criteria") or [])
        raw += list(entry.get("success_metrics") or [])

        criteria_items = [
            c for c in raw if isinstance(c, str) and c.strip()
        ]
        # v3 metric dicts come in several shapes:
        #   {"metric": "x", "target": ">95%"}         — prescribed form
        #   {"sizing_accuracy": ">85% within actual"} — metric name AS key
        #   {"name": "x", "target": "…"}              — alternative
        # Any non-empty dict qualifies.
        metric_items = [
            m for m in raw if isinstance(m, dict) and m
        ]

        # Credit per-objective. v3 metric dicts count slightly higher than
        # prose criteria because they carry explicit metric+target structure.
        if len(metric_items) >= 3:
            total += 1.0
        elif len(metric_items) >= 2:
            total += 0.8
        elif len(metric_items) >= 1:
            total += 0.5
        elif len(criteria_items) >= 3:
            total += 1.0
        elif len(criteria_items) >= 2:
            total += 0.7
        elif len(criteria_items) >= 1:
            total += 0.4
        elif (entry.get("description") or "").strip():
            # At least a prose objective — minor credit.
            total += 0.2

        all_text_for_vague.extend(criteria_items)
        # Include v3 metric strings for vague-phrase scanning too.
        for m in metric_items:
            for key in ("metric", "target", "measurement"):
                v = m.get(key)
                if isinstance(v, str):
                    all_text_for_vague.append(v)

    # Penalize vague phrasing across all criteria/metrics.
    vague_hits = sum(
        1 for c in all_text_for_vague for pat in VAGUE_CRITERIA if pat.search(c)
    )
    if vague_hits:
        total -= 0.15 * vague_hits

    score = max(0.0, min(5.0, total))
    if score < 2.0:
        notes.append(f"objectives score={score:.1f} (vague or too few)")
    return score


def score_objectives(spec: dict[str, Any], notes: list[str]) -> float:
    """Objective / outcome clarity — v3-schema aware.

    v3 ``AgentSpec`` has no ``objectives`` field: the agent's boundaries and
    non-objectives live in the ``system_prompt`` and its target deliverables in
    ``produces``. Score how clearly the agent declares (a) its deliverables and
    (b) its scope/boundaries. Pre-v3 specs that still carry an ``objectives:``
    list are scored the legacy way via :func:`_score_legacy_objectives`.
    """
    legacy = spec.get("objectives")
    if isinstance(legacy, list) and legacy:
        return _score_legacy_objectives(spec, notes)

    score = 0.0
    produces = spec.get("produces") or []
    sp = spec.get("system_prompt") or ""
    sp_l = sp.lower()
    mission = (spec.get("mission") or "").strip()

    # 1. Declared deliverables — v3 ``produces`` states what the agent's work
    #    yields (the concrete objective of a turn).
    if isinstance(produces, list) and len(produces) >= 3:
        score += 2.0
    elif isinstance(produces, list) and produces:
        score += 1.3
    else:
        notes.append("produces missing/empty")

    # 2. Scope / non-objective boundaries — v3 folds these into the system_prompt.
    if any(
        t in sp_l
        for t in (
            "non-objective", "out of scope", "out-of-scope",
            "boundaries", "do not", "must not", "never ",
        )
    ):
        score += 2.0
    elif len(sp) >= 1500:
        score += 1.0  # deep prompt — boundaries implied but not signposted
    else:
        notes.append("no explicit scope/boundary signposting in system_prompt")

    # 3. Stated mission — bonus; not universal in v3.
    if mission and len(mission.split()) >= 8:
        score += 1.0
    elif mission:
        score += 0.5

    score = min(5.0, score)
    if score < 3.0:
        notes.append(
            f"objective-clarity score={score:.1f} (weak deliverables/boundaries)"
        )
    return score


def audit_one(path: Path) -> AgentScore | None:
    with open(path) as f:
        spec = yaml.safe_load(f) or {}
    if not isinstance(spec, dict) or not spec.get("agent_id"):
        return None
    result = AgentScore(
        agent_id=spec["agent_id"],
        industry=spec.get("industry", "unknown"),
        archetype=spec.get("archetype", "unknown"),
        path=str(path),
    )
    notes: list[str] = []
    result.scores = {
        "persona_clarity": score_persona(spec, notes),
        "few_shot_quality": score_few_shot(spec, notes),
        "tool_narration": score_narration(spec, notes),
        "framework_methodology": score_frameworks(spec, notes),
        "objectives_quality": score_objectives(spec, notes),
    }
    result.notes = notes
    return result


# ---------------------------------------------------------------------------
# Report rendering
# ---------------------------------------------------------------------------


def render_markdown_report(scores: list[AgentScore], threshold: float) -> str:
    lines: list[str] = []
    lines.append("# Agent Health Report\n")
    lines.append(f"Threshold (min per dimension): **{threshold:.1f}**\n")
    lines.append(f"Total agents: **{len(scores)}**\n")

    # Summary
    failures = [s for s in scores if s.min_score < threshold]
    lines.append(
        f"Passing: **{len(scores) - len(failures)}** "
        f"| Failing: **{len(failures)}**\n"
    )

    # Per-industry table
    by_industry: dict[str, list[AgentScore]] = {}
    for s in scores:
        by_industry.setdefault(s.industry, []).append(s)

    lines.append("## Per-industry rankings\n")
    for industry in sorted(by_industry.keys()):
        agents = sorted(by_industry[industry], key=lambda s: -s.avg_score)
        lines.append(f"### {industry}\n")
        lines.append(
            "| Agent | Persona | Few-shot | Narration | Framework | Objectives | Avg |"
        )
        lines.append(
            "|---|---:|---:|---:|---:|---:|---:|"
        )
        for s in agents:
            row = (
                f"| `{s.agent_id}` "
                f"| {s.scores['persona_clarity']:.1f} "
                f"| {s.scores['few_shot_quality']:.1f} "
                f"| {s.scores['tool_narration']:.1f} "
                f"| {s.scores['framework_methodology']:.1f} "
                f"| {s.scores['objectives_quality']:.1f} "
                f"| **{s.avg_score:.2f}** |"
            )
            lines.append(row)
        lines.append("")

    # Failure details
    if failures:
        lines.append("## Agents below threshold\n")
        for s in sorted(failures, key=lambda x: x.min_score):
            lines.append(f"### `{s.agent_id}` ({s.industry}/{s.archetype})\n")
            lines.append(f"- **min score:** {s.min_score:.2f}  **avg:** {s.avg_score:.2f}")
            for k, v in s.scores.items():
                if v < threshold:
                    lines.append(f"- `{k}` = **{v:.2f}** (below {threshold})")
            for n in s.notes:
                lines.append(f"  - note: {n}")
            lines.append("")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default="cyrenza/agents/definitions")
    parser.add_argument(
        "--report",
        default="agent_health_report.md",
        help="Where to write the markdown report",
    )
    parser.add_argument("--ci", action="store_true", help="Silent unless failing; suitable for CI")
    parser.add_argument("--json", action="store_true", help="Emit a JSON summary to stdout")
    parser.add_argument(
        "--threshold",
        type=float,
        default=3.0,
        help="Minimum per-dimension score required",
    )
    args = parser.parse_args()

    # Tranche 10: skip ``_system/*`` (internal agents like
    # ``system-reviewer`` don't share the customer-facing audit
    # checklist — no narration_templates, no persona, no few-shot
    # health expectations). 2026-06-12: also mirror the registry
    # loader's SKIP_DIRS — pre-fix the gate audited ``_archived/``
    # (the 7 shelved verticals) plus the non-agent
    # ``_archetype_references`` and ``_defaults`` trees, failing
    # 245 YAMLs the product never loads.
    _SKIP_PARTS = {
        "_system",
        "_archetype_references",
        "_archive_history",
        "_archived",
        "_defaults",
    }
    files = sorted(
        p for p in Path(args.root).rglob("*.yaml")
        if not _SKIP_PARTS.intersection(p.parts)
    )
    scores: list[AgentScore] = []
    for f in files:
        try:
            s = audit_one(f)
            if s:
                scores.append(s)
        except Exception as e:
            print(f"ERROR auditing {f}: {e}", file=sys.stderr)

    failures = [s for s in scores if s.min_score < args.threshold]

    if args.json:
        payload = {
            "total": len(scores),
            "passing": len(scores) - len(failures),
            "failing": len(failures),
            "threshold": args.threshold,
            "failures": [
                {
                    "agent_id": s.agent_id,
                    "industry": s.industry,
                    "min_score": s.min_score,
                    "avg_score": s.avg_score,
                    "scores": s.scores,
                    "notes": s.notes,
                }
                for s in failures
            ],
        }
        print(json.dumps(payload, indent=2))

    report = render_markdown_report(scores, args.threshold)
    with open(args.report, "w") as f:
        f.write(report)

    if not args.ci:
        print(f"\nAudit complete: {len(scores)} agents scored. "
              f"Report: {args.report}")
        print(f"Passing: {len(scores) - len(failures)} | Failing: {len(failures)}")

    if failures:
        if args.ci:
            print(f"AUDIT GATE FAILED: {len(failures)} agents below {args.threshold}. "
                  f"See {args.report}", file=sys.stderr)
            for s in failures[:10]:
                print(f"  - {s.agent_id}: min={s.min_score:.2f}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
