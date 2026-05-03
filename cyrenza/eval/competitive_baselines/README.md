# Competitive Baseline Datasets

Curated prompts for Phase 8 verification gate #3 — blind judge-score
eval against named single-vertical competitors.

## Format

Each YAML file:

```yaml
dataset_id: competitive_legal_5prompt
vertical: legal
cyrenza_agent_id: legal-ma-due-diligence    # which Cyrenza agent runs
prompts:
  - id: legal-001
    prompt: |
      Realistic, vertical-specific prompt that an anchor customer
      would issue to either Cyrenza or a competitor (Harvey, Legora).
    reference: |
      Optional reference answer for the judge to anchor against.
      If omitted, judge scores blind.
```

## Conventions

- **5-prompt sets**: `competitive_{vertical}_5prompt.yaml` — fast smoke,
  appropriate for CI + per-PR sanity checks.
- **50-prompt sets**: `competitive_{vertical}_50prompt.yaml` — the
  full plan-target monthly baseline (Q4 2026 target per plan).
- **Per-archetype sets**: `competitive_{vertical}_{archetype}_50prompt.yaml`
  — when a vertical has distinct sub-practices to benchmark separately.

## Building a 50-prompt set

1. Sample 50 prompts representing the highest-leverage workflows the
   anchor customer would issue (e.g., M&A due diligence + securities
   advisory + tax advisory + restructuring for Legal).
2. For each prompt, optionally provide a reference answer (boosts
   judge calibration; not required).
3. Run `competitive_eval.run_competitive_baseline(...)` to generate
   per-prompt + per-competitor scores.
4. Persist results via `store_competitive_baseline(...)` for
   month-over-month tracking.

## Running a baseline

```python
from cyrenza.eval.competitive_eval import run_competitive_baseline

summary = await run_competitive_baseline(
    vertical="legal",
    dataset_id="competitive_legal_5prompt",
    competitors=["harvey", "legora", "frontier_baseline"],
)
print(summary.to_dict())
```

## Competitors

Profiles live in `cyrenza.eval.competitive_eval.COMPETITOR_PROFILES`.
Today (May 2026) every competitor is invoked via proxy mode (frontier
model + competitor-style system prompt). When direct API access is
available for a competitor, swap `proxy_system_prompt` for `api_endpoint`
in the profile.
