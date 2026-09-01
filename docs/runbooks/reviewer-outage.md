# Artifact-reviewer outage or unreliable verdicts

**Owns:** `cyrenza/tools/artifact_synthesis/reviewer.py`, the reviewer stage of
document production, and the review evidence preserved with produced outputs.

**Impact:** high for output quality, but not a data-loss event. Production may
continue only under the explicit fail-open contract: the exact output remains
available as `not_reviewed`; it must never be relabelled `passed`, silently
accepted, or used to imply that professional review occurred.

## Confirm the failure

1. Inspect `cyrenza_artifact_reviewer_failure_class_total` by failure class.
2. Compare the rate of `not_reviewed`, `failed`, and `passed` output versions.
3. Inspect one affected output's immutable version, provenance report, and
   reviewer findings. Do not diagnose from the rendered file alone.
4. Determine whether the failure is provider availability, malformed reviewer
   output, a verdict contradiction, or a deterministic tie-out failure.
5. Confirm the synthesis result and its source evidence remain durable.

## Contain

- Preserve every affected output as `not_reviewed` or `failed` exactly as
  recorded. Never edit the status directly.
- Do not promote affected output versions into accepted Deal deliverables.
- Do not disable deterministic provenance, calculation, or tie-out checks to
  make the reviewer appear healthy.
- If the reviewer is returning contradictory or structurally invalid verdicts,
  stop automatic reviewer retries before they amplify provider traffic.
- Tell affected users that automated output review is unavailable and that the
  draft requires their review; do not call the draft approved.

## Recover

1. Correct the provider, configuration, parser, or prompt-contract failure.
2. Exercise the focused reviewer and contradiction tests.
3. Produce a new version from a controlled, source-connected fixture and prove
   that its reviewer report, provenance, and tie-out state agree.
4. Re-review affected outputs by creating a new governed output version. Do not
   overwrite the historical version or its original status.
5. Resume normal production gradually while monitoring failure classes and
   the `not_reviewed` rate.

## Post-incident checks

- No unavailable reviewer was represented as a successful review.
- No failed or `not_reviewed` output was silently accepted.
- Historical output versions and reviewer evidence remain immutable.
- Deterministic provenance and tie-out gates remained active.
- The failure class, affected versions, recovery proof, and user communication
  are retained in the incident record.
