# Building a 50-prompt-set per vertical

The 5-prompt smoke sets (`competitive_legal_5prompt.yaml` +
`competitive_finance_5prompt.yaml`) are the wiring test. The plan
target is **50 prompts per vertical, monthly cadence**, published
per-vertical, per-prompt — that's what evidences Phase 8 verification
gate #3 ("top-quartile vs Harvey/Hebbia/Legora").

## The build recipe

For each vertical, sample 50 prompts that span the highest-leverage
workflows the anchor customer would actually issue. The mix:

### Legal (50 prompts targeting AmLaw 100 anchor)

Distribution by sub-practice (matching the agent breakdown):

| Sub-practice | # prompts | Example workflow |
|---|---|---|
| M&A transactional | 12 | Diligence + indemnity drafting + change-of-control review + reps & warranties package + R&W binder + earn-out economics + closing checklist |
| Securities + regulatory | 10 | S-1 risk-factors + 10-K disclosure + Reg FD analysis + Wells response + insider-trading framework |
| Litigation | 10 | Motion to dismiss + summary judgment + class certification + discovery dispute + appellate brief |
| Tax + restructuring | 8 | 338(h)(10) election + Section 382 NOL + restructuring counsel + bankruptcy filing + Chapter 11 prepackaged plan |
| IP + technology | 6 | Patent prosecution + trademark + IP licensing + privacy compliance |
| Employment + labor | 4 | RIF / WARN + ADEA waiver + ADA accommodation + non-compete |

**Each prompt MUST attach 1-3 source documents** (real-pattern but
synthetic). Pattern: provide the contract clause / disclosure /
schedule / financial table that an associate would attach when
asking the partner the question.

### Finance (50 prompts targeting boutique-IB or mid-market-PE anchor)

Distribution by sub-practice:

| Sub-practice | # prompts | Example workflow |
|---|---|---|
| Pitchbook / sell-side | 10 | Executive summary + valuation bracket + comps build + transaction overview + buyer landscape |
| LBO / PE | 10 | Sources & uses + debt structure + LBO model narrative + IRR sensitivity + exit modeling |
| M&A advisory | 8 | Fairness opinion + DCF + comparable transactions + accretion/dilution |
| Credit / private credit | 8 | Credit memo + covenant package + DSCR analysis + intercreditor + workout |
| ECM / DCM | 6 | S-1 sections + bond prospectus + convertible terms + roadshow Q&A |
| Restructuring | 4 | Cash-runway + Ch 11 path + DIP financing + 363 sale |
| Equity research | 4 | Initiation report + earnings preview + thesis update |

**Each prompt MUST attach realistic financial data** (10-Q tables,
LBO model output, comp set, factbook excerpts, capital structure,
cash-flow projections).

## The build checklist per prompt

For every prompt added to a 50-prompt set:

- [ ] **Narrow scope.** "Review THIS clause and assess X" not
  "outline the framework for X." Real anchor work is narrow.
- [ ] **At least one attached source document.** This is what
  drives `citation_density` from 3.9 → 7+.
- [ ] **Realistic + specific.** Use real-pattern data with named
  parties, actual dollar figures, specific dates, real statute
  citations.
- [ ] **Decision-required.** End with "Identify (1) X, (2) Y, (3) Z"
  format that demands a specific recommendation, not just
  description.
- [ ] **Cite-anchored ask.** Include "Cite specific [section / row /
  data point] in your reasoning" so factual_correctness has
  something to score against.
- [ ] **Reference answer optional but recommended.** When a
  reference answer is included, the judge ensemble can score against
  it directly (boosts factual_correctness signal). Omit when blind
  scoring suffices.

## Authoring cadence

To go from 5-prompt smoke to 50-prompt set:

- **Week 1**: Author 25 prompts (5 sub-practices × 5 prompts each).
  Each prompt + source documents takes ~30-60 min.
- **Week 2**: Author the remaining 25 prompts + add reference
  answers where high-signal.
- **Week 3**: Practitioner advisor review (Legal advisor for legal,
  Finance advisor for finance). Catch unrealistic data, edge-case
  framing errors, scope drift.
- **Week 4**: First full 50-prompt run; publish baseline.

Total cost: ~40-80 advisor-hours per vertical. Within the Phase 8
advisor budget envelope.

## Cost considerations for the 50-prompt × competitor matrix

Per-baseline LLM cost = N_prompts × (1 Cyrenza + N_competitors) ×
~$0.20 per call (frontier-tier judge-included).

| Set size | Competitors | LLM calls | Approx. cost |
|---|---|---|---|
| 5-prompt smoke | 1 (frontier) | ~20 | ~$4 |
| 50-prompt full | 1 (frontier) | ~200 | ~$40 |
| 50-prompt full | 4 (incl. Harvey + Legora + Hebbia + Glean) | ~500 | ~$100 |
| Monthly cadence × 8 verticals | 4 each | ~4,000 | ~$800/mo |

Inside Phase 8 inference budget; monthly publish cadence sustainable.

## Naming convention

```
competitive_{vertical}_{n}prompt.yaml          # smoke (5)
competitive_{vertical}_{n}prompt_grounded.yaml # smoke with vault docs
competitive_{vertical}_50prompt.yaml           # full set
competitive_{vertical}_{archetype}_50prompt.yaml  # per-archetype subset
```

## Running the full set

```bash
PYTHONPATH=. .venv/bin/python scripts/run_competitive_baseline.py \
  legal competitive_legal_50prompt \
  --competitors frontier_baseline harvey legora glean
```

Per-prompt + per-competitor scores land in
`docs/architecture/competitive_baselines/{vertical}_{dataset}_{ISO_timestamp}.json`.
The schema is `CompetitiveBaselineSummary.to_dict()` — always
auto-versioned, never overwrites prior runs.

## Trend reading

To compare month-over-month:

```bash
ls docs/architecture/competitive_baselines/legal_competitive_legal_50prompt_*.json | sort
```

Each ISO timestamp is sortable. A simple Python script can plot per-
dimension means + win rate trend per competitor over time.

## When direct competitor APIs become available

Today every competitor profile uses **proxy mode** (frontier model +
competitor-style system prompt mirroring documented marketing
positioning). When direct API access becomes available for any
competitor:

1. Update `cyrenza/eval/competitive_eval.py
   COMPETITOR_PROFILES[competitor_id]` to set `api_endpoint` to
   the API URL.
2. Implement direct-API call in `_invoke_competitor` (currently
   raises `NotImplementedError` for that branch).
3. Re-run the baseline. Downstream judging is unchanged because
   only the response source changes, not the contract.

The transition is plug-and-play.
