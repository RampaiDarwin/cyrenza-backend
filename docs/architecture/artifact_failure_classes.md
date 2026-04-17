# Artifact Synthesis — Failure Classification Contract

## Status
Adopted. Authored as Phase 2a of the artifact + web_search remediation
plan; Phase 2b's unified-engine refactor implements the recovery
matrix defined here. No behaviour change from this document alone —
it exists to be disagreed-with BEFORE code lands.

## Why this exists
Today the synthesis pipeline has two independent retry loops
(`engine.synthesize_artifact`'s quality-gate retry + `create_artifact`'s
reviewer retry). They classify failures differently, they don't share
a tier-escalation policy, and their failure paths are only attributable
in the logs by reading several files at once.

Phase 2b unifies them behind a single engine entrypoint. That entry
point must know which failures retry, which fail open, and which
escalate — without implicitly ranking "synthesis" above "reviewer"
just because synthesis is tried first. This document is the contract.

## The three classes

Every failure the unified engine can observe maps to exactly one of
three classes. The class drives the recovery path; no path is
ambiguous.

### `synthesis_failed`
The LLM call that produces the artifact body did not return a usable
result. Sub-kinds:

- **provider_outage** — HTTP 5xx, network timeout, connection reset,
  provider-specific transient (rate limit without retry budget).
- **parse_error** — provider returned text but `synthesizer._to_sections`
  could not extract sections (JSON malformed, required fields
  missing).
- **tool_infra** — stream never produced any text deltas (should be
  impossible in practice; safeguard).

**Recovery path:** retry up to 1 time at the escalated tier. Tier
escalation is unconditional (the escalation flag is removed in Phase
2b, see D8 / B9). If the retry also fails, raise
`SynthesisEngineError` — caller (create_artifact) decides whether
to surface a user-visible error or degrade.

**Counters:** `cyrenza_artifact_synthesis_retries_total{artifact_type}`
(existing) for the retry count. `cyrenza_provider_errors_total`
(existing) for provider attribution.

### `quality_gate_failed`
The LLM returned a parseable result, but `quality_gate.evaluate` marked
the result as not shippable. Sub-kinds:

- **missing_sections** — a required template heading is absent.
- **below_word_floor** — total words < audience minimum.
- **insufficient_depth_vs_narrative** — artifact is ≤ 3× the narrative
  length (anti copy-paste).
- **provenance_coverage_low** — numeric claims citation ratio below
  the configured floor (default 80%).
- **empty_sections** — a section with `word_count() < 20`.
- **gate_internal_error** — the gate itself could not evaluate (A5
  typed `QualityGateError` — raised from Phase 1). Not the same as
  the content failing; the gate has no verdict. Treated as a
  synthesis_failed-style infra error for recovery purposes.

**Recovery path:** retry up to 1 time at the escalated tier with a
`build_retry_messages` prompt that lists the failure reasons. If the
retry also fails the gate, ship the artifact with `review_status
='failed'` and the issues visible in the banner — the content is
still better than a refusal, and the reviewer may mark it major.

**Counters:** `cyrenza_artifact_provenance_coverage_gated_total`
(existing) for the single most common sub-kind;
`cyrenza_artifact_provenance_gate_exception_total{stage}` (Phase 0)
for gate-internal errors.

### `reviewer_failed`
The editorial reviewer (`system-reviewer` / industry-specialist) could
not produce a verdict. **Never blocks delivery.** Sub-kinds:

- **outage** — reviewer LLM call raised (timeout, provider 5xx, any
  exception other than ReviewerSetupError).
- **parse_failed** — reviewer returned text but `_parse_reviewer_output`
  could not decode a JSON verdict.
- **yaml_missing** — generic `system-reviewer` YAML not in registry
  (deploy bug; A6 raises `ReviewerSetupError`).
- **industry_specialist_missing** — industry-specific YAML not
  registered; engine fell through to the generic reviewer (not a
  failure per se, but attributed for dashboards).
- **contradiction** — verdict's `passed` bool disagrees with severity
  distribution. Phase 1 flips to pass silently with a counter tick;
  Phase 2b promotes `passed=false` with no blocking/major to a typed
  `ReviewerContractError` inside the `reviewer_failed` class.

**Recovery path:**
- On `outage` / `parse_failed` / `yaml_missing` / `contradiction`:
  artifact ships immediately with `review_status='not_reviewed'` and
  a sub-reason recorded on `ArtifactRow.review_issues`. The reviewer
  loop does NOT trigger a synthesis retry — the reviewer had no
  opinion.
- On `industry_specialist_missing`: not a recovery event; the generic
  reviewer has already produced a verdict and is processed normally.
- On a successful verdict with blocking/major issues: one synthesis
  retry with the reviewer's patch instructions in a dedicated
  `REVIEWER_FEEDBACK` prompt block (not the `spec.narrative` addendum
  hack). The retry goes through the engine's tier-escalation path.
  If the retry passes both quality gate and reviewer, ship the new
  content; if it fails the quality gate, ship the retry content with
  `review_status='failed'` and the issue banner.

**Counters:** `cyrenza_artifact_reviewer_failure_class_total{class}`
(Phase 0) for all sub-kinds. `cyrenza_artifact_reviewer_passed_total`
(existing) for verdict distribution. `cyrenza_artifact_reviewer_retries_total`
(existing) for synthesis retries triggered by the reviewer.

## Recovery-path matrix

`attempt` = which synthesis attempt we're on (1 = first pass, 2 =
retry). `action` = what the engine does next.

| # | attempt | class                   | action                                                                                                                          |
|---|---------|-------------------------|---------------------------------------------------------------------------------------------------------------------------------|
| 1 | 1       | synthesis_failed        | retry at escalated tier → attempt 2                                                                                             |
| 2 | 1       | quality_gate_failed     | retry at escalated tier with failure reasons in the prompt → attempt 2                                                          |
| 3 | 1       | reviewer_failed (bad verdict) | retry at escalated tier with `REVIEWER_FEEDBACK` block in the prompt → attempt 2                                          |
| 4 | 1       | reviewer_failed (outage / parse / yaml_missing / contradiction) | ship attempt-1 content with `review_status='not_reviewed'` + sub-reason                       |
| 5 | 2       | synthesis_failed        | raise `SynthesisEngineError` to the caller; no more retries                                                                     |
| 6 | 2       | quality_gate_failed     | ship attempt-2 content with `review_status='failed'` + issue banner                                                             |
| 7 | 2       | reviewer_failed (any)   | ship attempt-2 content with `review_status='failed'` if reviewer produced a verdict, else `review_status='not_reviewed'`        |

Properties this matrix enforces (each is a unit test in Phase 2b):

1. **Bounded LLM spend** — rows 1+5 guarantee ≤ 2 synthesis LLM
   calls. Rows 3+7 guarantee ≤ 2 reviewer LLM calls. Total ≤ 4.
2. **Reviewer never blocks delivery** — every row leaves the path
   ending in an artifact delivery unless the synthesis attempts
   themselves could not produce content at all (row 5).
3. **Tier escalation is uniform** — rows 1, 2, 3 all call the same
   `escalate_tier` path. There is no flag that disables escalation
   in some paths but not others (D8 resolves the
   `artifact_synthesis_escalation_enabled` flag).
4. **Reviewer retry is orthogonal to synthesis retry** — row 3 is
   NOT counted as a synthesis retry; it is its own counter
   (`artifact_reviewer_retries_total`). Dashboards can always
   separate "we retried because the content was bad" from "we
   retried because the reviewer flagged something".

## The REVIEWER_FEEDBACK prompt block

Phase 2b replaces the current `spec.narrative += addendum` pattern
with an explicit user-prompt section:

```
REVIEWER FEEDBACK — apply these patches:

1. [BLOCKING] Section 4, paragraph 2
   Problem: The basket is stated as $50K but the source says $25K.
   Fix: Replace "$50K basket" with "$25K deductible".

2. [MAJOR] Section 7
   Problem: No citation on the comparable-transaction multiple range.
   Fix: Add [PROV:c2:comps_2024:1] after the range.
```

This block lives between the narrative context and the findings, so
the model never treats it as tone guidance. The block is built by
`reviewer.build_retry_addendum` (already exists today) — Phase 2b
only changes where it is inserted in the retry prompt.

## Exception-type mapping

| Exception                    | Raised at                                          | Class caller attributes to |
|------------------------------|----------------------------------------------------|----------------------------|
| `SynthesizerError` (existing)| `synthesizer.synthesize`                           | `synthesis_failed`         |
| `QualityGateError` (Phase 1) | `quality_gate.evaluate` PROV branch                | `quality_gate_failed` (sub: gate_internal_error) |
| `ReviewerSetupError` (Phase 1)| `reviewer._call_reviewer` when YAML missing       | `reviewer_failed` (sub: yaml_missing) |
| `ReviewerContractError` (Phase 2b)| `reviewer._parse_reviewer_output` on contradiction | `reviewer_failed` (sub: contradiction) |
| Any other exception from the reviewer LLM call | `reviewer._call_reviewer` | `reviewer_failed` (sub: outage) |

## What Phase 2b MUST deliver to satisfy this contract

1. A single async entry point on the engine:
   ```python
   async def synthesize_and_review(spec: ArtifactSpec) -> EngineResult
   ```
   returning an `EngineResult` carrying `SynthesisResult`, the final
   `ReviewerVerdict` (or `None` if `review_status='not_reviewed'`),
   and the `review_status` string.
2. The `_firm_knowledge_ingest_safe`, PROV-resolution, and artifact-
   persistence call sites in `create_artifact.py` are UNCHANGED; only
   the inline reviewer-retry block (lines 756-826 as of
   `11071ca`) is deleted.
3. The `artifact_synthesis_aggressive_retry` dormant flag
   (`config.py:174`) and `artifact_synthesis_escalation_enabled`
   (`config.py:170`) are both removed; their dormant-flag allowlist
   entries are removed from `scripts/check_no_dormant_flags.py`.
4. Seven rows of the recovery-path matrix each correspond to at least
   one test in `tests/test_artifact_reviewer_unified.py`. Tests run
   against mocked provider streams so the whole matrix exercises in
   ≤ 10 seconds.
5. The pre-refactor call site in `create_artifact.py` is kept
   present-but-unwired for two weeks after merge (revert-friendly
   window).

## Open questions (to resolve inside Phase 2b, NOT here)

- Does `EngineResult` carry the **first** reviewer verdict or the
  **final** one when a reviewer retry occurred? (Lean: final, but the
  first's issues go onto the `ArtifactRow.review_issues` field as an
  audit record.)
- Should `synthesize_and_review` accept an optional callback hook for
  the firm-knowledge ingest enqueue (Phase 6 interaction)? (Lean: no;
  `create_artifact` orchestrates the external I/O side-effects.
  Engine stays pure.)
