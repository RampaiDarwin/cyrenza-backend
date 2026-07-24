# Artifact Synthesis Failure Contract

`cyrenza.tools.artifact_synthesis.engine.synthesize_and_review` is the single
entry point for artifact synthesis, quality review, retry, and tier escalation.

## Failure Classes

### `synthesis_failed`

The provider did not return usable artifact content because of an outage,
timeout, malformed response, or empty stream.

Retry once at the escalated model tier. If the second attempt cannot produce
content, raise `SynthesisEngineError`.

### `quality_gate_failed`

The artifact is parseable but misses required sections, depth, completeness, or
provenance coverage.

Retry once at the escalated tier with the gate findings. If the retry remains
below the quality threshold, deliver it with `review_status="failed"` and make
the issues visible.

### `reviewer_failed`

The reviewer could not produce a usable verdict because of an outage, malformed
response, missing reviewer definition, or contradictory result.

Reviewer infrastructure failures never block delivery. Deliver the artifact
with `review_status="not_reviewed"` and persist the reason. A valid reviewer
verdict containing blocking or major issues triggers one escalated synthesis
retry using explicit reviewer feedback.

## Recovery Matrix

| Attempt | Result | Action |
|---|---|---|
| First | Synthesis failure | Retry at escalated tier |
| First | Quality failure | Retry with findings at escalated tier |
| First | Valid blocking reviewer verdict | Retry with reviewer feedback at escalated tier |
| First | Reviewer infrastructure failure | Deliver as not reviewed |
| Second | Synthesis failure | Raise `SynthesisEngineError` |
| Second | Quality failure | Deliver with failed status and issues |
| Second | Reviewer failure | Deliver with failed or not-reviewed status |

## Invariants

- At most two synthesis calls and two reviewer calls are made.
- Tier escalation is unconditional and shared by all retry paths.
- Reviewer infrastructure never blocks delivery.
- Provenance resolution, persistence, and Firm Intelligence ingestion occur
  after the engine returns.
- Metrics distinguish synthesis, quality, and reviewer outcomes.
