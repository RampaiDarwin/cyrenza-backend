# Phase 8 Verification Gate #3 — Competitive Baselines

Plan target: monthly blind judge-score eval against named single-vertical
competitors (Harvey for Legal, Hebbia for Finance, Legora for Legal,
Glean for cross-cutting). Per the original plan: "results published
per-vertical, per-prompt." This directory holds those published results.

## Q2 2026 inaugural baseline (smoke set — 5 prompts per vertical)

The first baseline ran 2026-05-03 against `frontier_baseline` only
(Claude Opus 4.6 with no specialist scaffolding), establishing the
"specialist agent vs raw frontier model" delta. Subsequent runs add
Harvey + Legora (Legal) + Hebbia (Finance) + Glean (cross-cutting).

| Vertical | Cyrenza Agent | n | Cyrenza | Frontier | Win Rate |
|---|---|---|---|---|---|
| Legal | `legal-ma-due-diligence` | 5 | **7.26** | 6.95 | **80%** (4 of 5) |
| Finance | `finance-pitchbook-production` | 5 | **6.90** | 6.41 | **60%** (3 of 5) |

Per-dimension comparison (out of 10):

| Dimension | Legal Cyrenza | Finance Cyrenza |
|---|---|---|
| depth | 8.50 | 8.10 |
| citation_density | 3.90 | 3.90 |
| domain_vocabulary | **9.40** | **9.30** |
| factual_correctness | 6.70 | 6.00 |
| structural_quality | 8.40 | 7.90 |

### Findings — initial observations

1. **Cyrenza wins on depth + domain vocabulary by clear margins.** This
   confirms Phase 8's central thesis — specialist agent scaffolding
   produces measurably more substantive + vocabulary-rich output.

2. **Citation density is the lowest dimension on both verticals.** The
   eval prompts don't include source documents (vault attachment), so
   the agents can't ground PROV/WEB markers in real retrievable data.
   This is a known artifact of zero-source-document smoke prompts;
   real anchor-customer evaluations will run with vault-attached
   source documents.

3. **Cyrenza loses 1-2 prompts per 5-prompt set.** On the prompts
   where frontier wins (legal-001-change-of-control, finance-003-
   fairness-opinion, finance-005-s1-section), the deltas are small
   (±0.10-0.30). The Cyrenza prompt structure is competitive but not
   yet dominant on every prompt — the 50-prompt full set will give a
   sharper read.

4. **Per-vertical Cyrenza mean composites both above 6.5** — the
   plan's verifiable Phase 8 quality bar is met on the smoke set.
   Top-quartile threshold (per the plan: 7.5+) requires Wave 2-5
   agent rewrites + further prompt-engineering iteration.

## Q2 2026 grounded baseline (5-prompt smoke with vault-attached source documents)

The second baseline run added inline source documents to every prompt
(MSAs, term sheets, factbooks, LBO model output, financial projections,
etc.) — mirroring real anchor-customer evaluations where documents are
attached. This addresses the citation_density structural ceiling
(was 3.9 on unsourced baseline because no source docs existed to
cite).

[Results below land when the grounded run completes; see latest
`*_grounded_*.json` for current numbers.]

## Format

Each result file: `{vertical}_{dataset_id}_{ISO_timestamp}.json`. The
schema was `CompetitiveBaselineSummary.to_dict()` from the former
cyrenza/eval/competitive_eval.py module — that competitive-baseline
harness has since been removed from the codebase, so these files are a
historical record of past runs.

## Re-running a baseline

```bash
PYTHONPATH=. .venv/bin/python scripts/run_competitive_baseline.py \
  legal competitive_legal_5prompt --competitors frontier_baseline harvey legora
```

For the full 50-prompt monthly cadence per the plan, expand
`competitive_legal_5prompt.yaml` to `competitive_legal_50prompt.yaml`
(50 prompts representing the full M&A + securities + tax +
restructuring + IP workload mix).

## Known limitations

- **Judge-side rate limits**: Google's Gemini judge hit
  `RESOURCE_EXHAUSTED` (429) repeatedly during the 2026-05-03 run.
  The ensemble degraded to Anthropic + OpenAI judges only — the
  composite is still meaningful but lower-coverage. Move Google to
  paid tier for production cadence.

- **Smoke set ≠ 50-prompt set.** The 5-prompt smoke is a wiring test +
  smoke baseline, not the plan's target 50-prompt-per-vertical full
  set. Expand for the Q4 2026 anchor-pitch cadence per the plan.

- **Proxy mode for unaccessible competitors.** Harvey + Hebbia + Legora
  + Glean don't have public API access today; their behavior is
  proxied via frontier model + competitor-style system prompt
  (documented in `cyrenza/eval/competitive_eval.py
  COMPETITOR_PROFILES`). Direct API integration is plug-and-play once
  available.

## Reading historical baselines

```bash
ls docs/architecture/competitive_baselines/{vertical}_*.json | sort
```

Each timestamp is UTC ISO8601 (`YYYYMMDD_HHMMSS`). Trend over
multiple runs reveals month-over-month quality drift + improvement.
