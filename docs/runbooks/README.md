# Runbooks

Operational playbooks for the four most likely production incidents on Cyrenza Backend v4. Each runbook is structured as: **Symptoms → Signals → Immediate Triage (5 min) → Containment (15 min) → Recovery → Postmortem Checklist**.

These exist because Cyrenza operates a professional-production system — when
something goes wrong at 2am, an engineer should not be reverse-engineering the
codebase to figure out what to do.

## Index

| Incident | Runbook | First Indicator |
|---|---|---|
| Local engineering gates | [`local_ci.md`](./local_ci.md) | A local or pull-request gate fails |
| Reviewer outage / drift | [`reviewer-outage.md`](./reviewer-outage.md) | `cyrenza_artifact_reviewer_failure_class_total` rate spikes; `review_status='not_reviewed'` rate climbs |
| Embedding service outage | [`embedding-outage.md`](./embedding-outage.md) | `cyrenza_embedding_call_total{outcome=error}` rate spikes; pending-ingestion queue depth climbs; vault search hit rate drops |
| Routing fallback storm | [`routing-fallback-storm.md`](./routing-fallback-storm.md) | `cyrenza_routing_decision_total{source=fallback}` rate spikes; customer complaints about wrong agent |

## How to use

1. **Identify the incident class** by signal. The metrics above are dashboard-pinned — check Grafana first.
2. **Open the runbook**. Follow it step-by-step. Don't improvise on triage if a written playbook exists.
3. **Document deviations**. If a runbook step doesn't apply or produces a surprising result, capture that in the post-incident review so the runbook gets updated.

## Updating runbooks

Every incident teaches something. After the post-incident review, the runbook for that class **must** be updated with: (a) a new symptom or signal that proved diagnostic, (b) a triage step that worked or failed, (c) a recovery procedure that wasn't documented. The PR adding the post-mortem doc must also touch the relevant runbook — CI doesn't enforce this today but reviewer should.

## Out of scope

These runbooks cover the highest-signal production incidents. Lower-probability incidents have response procedures embedded in the relevant module docstrings. If you're hitting one of those, start in the module's source.
