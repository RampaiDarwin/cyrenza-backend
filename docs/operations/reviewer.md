# Editorial Reviewer Runbook

**TL;DR:** Every synthesised artifact passes through the
`system-reviewer` agent before storage — unconditionally. A
fail-with-major triggers ONE synthesis retry; persistent failures
ship with an issues banner visible to the user.

## How it fires

There is no feature flag. Every call to `create_artifact` that
produces non-empty content runs the reviewer between the integrity
gate and storage (`cyrenza/tools/create_artifact.py` ↓
`cyrenza/tools/artifact_synthesis/reviewer.py::review_artifact`).

The reviewer short-circuits only when the artifact text is empty /
whitespace-only (nothing to review) or on an LLM outage (fail-open
to avoid blocking delivery).

## Cost envelope

* Per-artifact: 1 Opus call, ~500-800 output tokens. ~$0.04 / artifact.
* On retry: an additional synthesis call (Opus tier per tier
  escalation) + a second reviewer call. ~$0.10 / retried artifact.

A tenant producing 100 artifacts/day with a 10% retry rate adds
~$5/day in reviewer + retry cost. Dashboard the volume via:

```sql
SELECT DATE_TRUNC('day', created_at) AS day, COUNT(*)
FROM artifacts
WHERE tenant_id = '<tenant>'
  AND created_at > NOW() - INTERVAL '14 days'
GROUP BY 1;
```

## Reading the metrics

```promql
# Pass rate
sum(rate(cyrenza_artifact_reviewer_passed_total{passed="true"}[24h]))
/
sum(rate(cyrenza_artifact_reviewer_passed_total[24h]))

# Issue distribution
sum by (severity) (
  rate(cyrenza_artifact_reviewer_issues_by_severity_total[24h])
)

# Retry rate (should be << 50%; persistent high retry rate
# indicates the reviewer is too strict OR synthesis quality dropped)
rate(cyrenza_artifact_reviewer_retries_total[24h])
```

## Troubleshooting

### "Reviewer is blocking too many artifacts"

1. Check the issue distribution. If `blocking` is rare and most
   blocks come from `major`, consider whether the reviewer prompt
   needs a tone tweak.
2. Pull a sample of failed artifacts:

   ```sql
   SELECT id, artifact_type, audience, review_issues
   FROM artifacts
   WHERE review_status = 'failed'
     AND created_at > NOW() - INTERVAL '7 days'
   LIMIT 20;
   ```

3. The reviewer prompt lives at
   `cyrenza/agents/definitions/_system/reviewer.yaml`. Edit the
   severity definitions there if the calibration is off.

### "Reviewer parse failures spiking"

```sql
SELECT COUNT(*)
FROM artifacts
WHERE review_status = 'not_reviewed'
  AND reviewed_at IS NOT NULL
  AND created_at > NOW() - INTERVAL '24 hours';
```

`reviewed_at IS NOT NULL` with `review_status = 'not_reviewed'`
means the reviewer ran but its output couldn't be parsed (logged
`reviewer_parse_failed`). Check the `_call_reviewer` logs for
recent reviewer model output — a model update may have changed
the verdict format.

### "I want to see what the reviewer flagged on this artifact"

`GET /v1/artifacts/{artifact_id}/provenance` returns
`review_issues` alongside the provenance map. Or query directly:

```sql
SELECT review_issues
FROM artifacts
WHERE id = '<artifact_id>';
```

## Rollback

The reviewer is not gated by a flag, so "rollback" means reverting
the synthesis pipeline code that calls it. The reviewer module
itself (`cyrenza/tools/artifact_synthesis/reviewer.py`) fails open
on outage — it never blocks artifact delivery.

For a single artifact stuck in failed-with-banner: there is no
endpoint to override — the reviewer's verdict is the truth. The
user re-generates the artifact to ship without the banner.

## Cross-refs

* [`docs/frontend/tranche-10-update.md`](../frontend/tranche-10-update.md) — FE contract.
* [`cyrenza/agents/definitions/_system/reviewer.yaml`](../../cyrenza/agents/definitions/_system/reviewer.yaml) — reviewer prompt.
* [`cyrenza/tools/artifact_synthesis/reviewer.py`](../../cyrenza/tools/artifact_synthesis/reviewer.py) — module.
