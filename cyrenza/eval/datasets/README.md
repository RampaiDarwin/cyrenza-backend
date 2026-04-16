# Eval Datasets

One YAML file per agent. Filename must match `<agent_id>.yaml` —
the runner loads by that exact path.

Schema (version `t9.v1`):

```yaml
version: t9.v1
prompts:
  - prompt: "The user-facing prompt text."
    expected_elements: ["concept_one", "concept_two"]  # for post-hoc review
    rubric: "What a great answer looks like — one paragraph."
    reference_answer: "A verbatim reference the judge sees for context."
    tags: ["scenario_type", "difficulty"]
```

Rules:

1. Every dataset must declare `version: t9.v1`. The runner skips
   older versions so cross-version comparisons never happen
   silently. Bump the version when the dataset changes.
2. 50 prompts per agent is the target. Smaller datasets load and
   run fine; they just produce a less robust baseline.
3. Prompts should be REAL work, not toy scenarios. The judge scores
   against professional output quality.
4. `reference_answer` is optional — include one when the correct
   answer is objective (a valuation multiple, a statutory cite).
   Leave empty when quality is subjective.

Committed datasets live here. Tenant-specific datasets can be
layered later (Tranche 11 will add per-tenant overrides).
