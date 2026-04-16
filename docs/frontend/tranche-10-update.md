# Tranche 10 — Frontend-Facing Update

## Summary

Tranche 10 ships **Professional-Grade Deliverables** — every artifact
goes through a reviewer pass before delivery, and every numeric claim
or direct quote can carry a clickable citation.

* **10A — Reviewer Agent.** A system-level `system-reviewer` agent
  scores every synthesised artifact for reconciliation, citation,
  audience tone, and contradiction issues. Failed reviews trigger ONE
  synthesis retry with patch instructions; persistent failures ship
  with a visible issues banner.
* **10B — Citation Traceability.** Synthesizer emits inline
  `[PROV:chunk_id:source_file_id:page]` markers on numeric claims +
  direct quotes. Renderers convert markers to per-format clickable
  references (Markdown footnotes, HTML anchor sup, DOCX/PDF text
  superscript with Sources section). New `GET /v1/artifacts/{id}/provenance`
  endpoint returns the full provenance map for the FE drawer.

Both run unconditionally on every artifact. No existing endpoints change.

## New endpoint

```
GET /v1/artifacts/{artifact_id}/provenance
```

Returns:

```json
{
  "artifact_id": "...",
  "review_status": "passed",
  "reviewed_by": "claude-opus-4-6",
  "review_issues": [],
  "provenance": [
    {
      "marker_id": "546795ab3012",
      "ordinal": 0,
      "short_ref": "1",
      "chunk_id": "abc123",
      "source_file_id": "f-9",
      "source_type": null,
      "page": 7,
      "line_range": null,
      "quoted_text": null
    }
  ]
}
```

## Reviewer surface

`create_artifact` tool's success response now includes a `review`
block:

```json
{
  "artifact_id": "...",
  "title": "...",
  "review": {
    "status": "passed",
    "reviewed_by": "claude-opus-4-6",
    "issues": [],
    "retry_count": 0
  }
}
```

`status` ∈ `{not_reviewed, passed, failed}`. When `failed`, render
a "Review Issues" banner over the artifact viewer; the `issues` array
contains:

```json
{
  "severity": "major",
  "location": "Section 4 — Indemnification",
  "description": "Artifact states basket is $50K but source says $25K.",
  "suggested_fix": "Replace '$50K basket' with '$25K deductible'."
}
```

`severity` ∈ `{minor, major, blocking}`. UI suggestion: red badge for
blocking, amber for major, gray for minor. Each issue card shows the
location prominently so the user can scroll to the right section.

## Per-format provenance rendering

| Format | Inline marker form | Footer | Notes |
|---|---|---|---|
| markdown | `[^p1]` | `## Sources` with `[^p1]: source_file_id=...` | Standard markdown footnote syntax |
| html | `<sup class="prov-ref"><a href="#prov-1" data-marker-id="...">[1]</a></sup>` | `<aside id="provenance-drawer">` with `<ol>` of `<li id="prov-N">` | FE can style `.prov-ref` and toggle `#provenance-drawer` |
| docx | `[1]` text superscript | `## Sources` block at end | Native Word footnote primitives ship in a follow-up |
| pdf | `[1]` text superscript | `## Sources` block at end | Clickable PDF anchors ship in a follow-up |
| pptx | (passthrough) | (none) | PPTX provenance ships in a follow-up |
| xlsx/csv/json/txt | (passthrough) | (none) | Provenance not meaningful for tabular formats |

## Behavioural changes

### Reviewer

Every artifact that reaches storage has been reviewed.

* `review_status='passed'` is the steady state.
* `review_status='failed'` arrives with `review_issues` populated;
  the UI MUST render the banner — silently shipping these would
  hide the synthesis quality from the user.
* `review_retry_count=1` indicates a retry happened. The artifact
  in storage is the OUTPUT of the retry.

### Provenance markers

PROV markers are the only citation format the synthesiser emits.

* Synthesised artifacts contain `[PROV:...]` markers inline.
* Renderers swap them for per-format clickable refs + a Sources
  section. Users see numbered citations inline + a sources list.
* The synthesis quality gate fails when fewer than 80% of numeric
  claims carry a marker (controlled by
  `artifact_provenance_coverage_min`). Failed gate triggers a
  synthesis retry.

## Metrics

Five new Prometheus series:

* `cyrenza_artifact_reviewer_passed_total{passed, parse_failed}` — counter
* `cyrenza_artifact_reviewer_issues_by_severity_total{severity}` — counter
* `cyrenza_artifact_reviewer_retries_total` — counter
* `cyrenza_artifact_provenance_records_total{tenant_id}` — counter
* `cyrenza_artifact_provenance_coverage_gated_total` — counter

## Settings (global)

* `artifact_provenance_coverage_min` — default 0.80. Min fraction
  of numeric claims that must carry a `[PROV:...]` marker. Set to
  0.0 to disable gating (markers still emitted).

> The `artifact_reviewer_enabled` and `artifact_provenance_markers_enabled`
> flags referenced in earlier revisions of this doc were deleted in
> the April 2026 dormant-flag purge. The reviewer runs unconditionally
> on every synthesised artifact; PROV is the only citation format
> the synthesiser emits.

## What didn't change

* Chat endpoint contract.
* Tool call format (no new tools — all internal).
* Existing artifact endpoints (download, view, preview).
* Workflows API.

## Deferred to T11+

* Native Word footnote / clickable PDF anchor primitives (T10 ships
  text-superscript pre-pass instead — visible inline citations + a
  Sources section).
* PPTX provenance.
* Reviewer fine-tuning: per-industry checklist additions.

## Cross-refs

* [`docs/product/phases.md`](../product/phases.md) — flag inventory.
* [`docs/operations/reviewer.md`](../operations/reviewer.md) — reviewer ops runbook.
* [`docs/operations/provenance.md`](../operations/provenance.md) — provenance ops runbook.
