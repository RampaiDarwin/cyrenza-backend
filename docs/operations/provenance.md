# Citation Traceability Runbook — Tranche 10 10B

**TL;DR:** The synthesizer emits
`[PROV:chunk_id:source_file_id:page]` markers on numeric claims and
direct quotes — unconditionally, as the only citation format rule #2
of `tools/artifact_synthesis/prompts.py::SYSTEM_PROMPT`. Renderers
turn them into per-format clickable references. The quality gate
fails synthesis when fewer than 80% of numeric claims carry a marker.

## Marker format

```
[PROV:<chunk_id>:<source_file_id>:<page>]
```

* `chunk_id` — the Weaviate chunk UUID the claim came from.
* `source_file_id` — the vault file the chunk belongs to.
* `page` — page number from the source (use `0` when not applicable).

Stable short `marker_id` is computed via SHA256 of the inner triple
(first 12 chars). Renderers use the ordinal (1-indexed) for
human-readable references; the `marker_id` is for the FE drawer's
deep-linking.

## Presence gate

```
ARTIFACT_PROVENANCE_COVERAGE_MIN=0.80
```

Set to 0.0 to disable enforcement entirely (markers are still
emitted; the gate just doesn't fail synthesis on low coverage).

## Resolution gate (Phase A4)

Separately from the presence gate, every marker in a finalised
artifact is validated against Weaviate:

* Does the `chunk_id` actually exist in the tenant's corpus?
* Does the chunk's recorded `source_id` match the marker's
  `source_file_id`?

Either check failing means a **fabricated citation** — the worst trust
failure in an enterprise tool. Failures are converted into `major`
review issues on the artifact (so the FE banner fires and
`review_status` flips to `failed`) and recorded on each marker's
``artifact_provenance.resolution_status`` column for post-hoc audit.

Column values:

| value | meaning |
|---|---|
| `resolved` | chunk found, source_id matches. |
| `chunk_not_found` | chunk_id not in Weaviate for this tenant — fabricated. |
| `source_mismatch` | chunk exists but source_id diverges — mismatched. |
| `validation_skipped` | Weaviate down or unreachable — validation not performed. |

The validator **fails open on infrastructure outage**: a Weaviate blip
never blocks artifact delivery. Skipped validations are logged via
`structlog` event `prov_resolution_skipped` and marked as
`validation_skipped` on the row so operators can spot patterns.

### Metrics

```promql
# Fabricated-citation rate per tenant
rate(cyrenza_artifact_prov_resolution_failed_total[24h])

# Breakdown by reason (chunk_not_found vs source_mismatch)
sum by (reason) (
  rate(cyrenza_artifact_prov_resolution_failed_total[24h])
)
```

A non-zero rate is a live signal that an agent / prompt / retrieval
combination is emitting citations that don't exist. Investigate by
pulling the artifact and running its row against
`GET /v1/admin/debug/trace/by-message/{message_id}` to inspect the
synthesis model + source fetches in the same turn.

## Reading the metrics

```promql
# Provenance density (records per artifact)
rate(cyrenza_artifact_provenance_records_total[24h])
/
rate(cyrenza_artifact_reviewer_passed_total[24h])

# Gate-block rate
rate(cyrenza_artifact_provenance_coverage_gated_total[24h])
```

## Endpoint

```
GET /v1/artifacts/{artifact_id}/provenance
```

Returns the artifact's provenance records + reviewer verdict in one
payload (the FE composes the sources drawer + reviewer banner from a
single fetch).

## Per-format renderer behaviour

| Format | What you see |
|---|---|
| Markdown | `[^p1]` footnote refs + `## Sources` block at end |
| HTML | `<sup class="prov-ref"><a href="#prov-1">[1]</a></sup>` + `<aside id="provenance-drawer">` |
| DOCX | `[1]` text superscripts + `## Sources` block at end |
| PDF | `[1]` text superscripts + `## Sources` block at end |

DOCX/PDF use a text pre-pass for T10 (visible inline citations + a
sources list). Native Word footnote primitives + clickable PDF
anchors land in T11 — the underlying `parse_provenance` /
`replace_markers` API will not change.

## Troubleshooting

### "Synthesis keeps failing the gate"

1. Check the prompt addendum is present in the synthesizer logs.
2. Verify the model is following the format. Pull a recent failed
   gate result from `tool_invocation_audit`:

   ```sql
   SELECT input_summary, error
   FROM tool_invocation_audit
   WHERE tool_name = 'create_artifact'
     AND error LIKE '%provenance_coverage_low%'
     AND created_at > NOW() - INTERVAL '6 hours';
   ```

3. Common cause: the agent didn't supply chunk_id / source_file_id
   in the synthesis findings. Check that vault search results
   include `chunk_id` + `source_id` in the structured findings the
   agent passes to `create_artifact`.

### "Provenance endpoint returns empty"

1. Verify the artifact was created when markers were ON.
2. Older artifacts (pre-T10 or with markers disabled) have no rows
   in `artifact_provenance`. They still appear with
   `review_status='not_reviewed'` and an empty `provenance` array.

### "Marker rendering looks wrong in the document"

1. Check the rendered output via `GET /v1/artifacts/{id}/view` —
   raw text should be marker-free with `[N]` superscripts.
2. If `[PROV:...]` appears literally in the output, the renderer
   couldn't parse the marker. Check the marker uses straight
   colons (not Unicode lookalikes) and the chunk_id /
   source_file_id only contain `[A-Za-z0-9._-]`.

## Rollback

PROV is the only citation format. To soften gating without removing
markers, set `artifact_provenance_coverage_min=0.0` — synthesis keeps
emitting markers, but low coverage no longer triggers retries.

For true emergency rollback, revert the synthesis pipeline code. The
`artifact_provenance` rows for prior artifacts remain; the endpoint
still returns them.

## Cross-refs

* [`docs/frontend/tranche-10-update.md`](../frontend/tranche-10-update.md) — FE contract.
* [`cyrenza/tools/artifact_synthesis/provenance.py`](../../cyrenza/tools/artifact_synthesis/provenance.py) — module.
* [Migration 028](../../alembic/versions/028_pro_deliverables.py) — schema.
