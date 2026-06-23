# Agent Consultations Runbook — Agent Network Effects

**TL;DR:** The `delegate_to_agent` tool is the structured-consultation
primitive. Caller passes a focused `sub_question`; receiver returns
`AgentConsultation{answer, confidence, sources, caveats}`. Every
consultation writes an `AgentConsultationRow`, and a
`[CONSULT:consultation_id:from_agent:to_agent]` marker the caller
embeds in its answer renders through the full provenance pipeline as
the fourth citation format alongside `[PROV:...]` / `[WEB:...]` /
`[FACT:...]`.

## Marker format

```
[CONSULT:<consultation_id>:<from_agent>:<to_agent>]
```

* `consultation_id` — 12 hex chars. Deterministic SHA-256 prefix over
  `tenant_id|from_agent|to_agent|sub_question|created_at` so the same
  consultation call cannot collide with another. Matches
  `AgentConsultationRow.id` for FK-free joins.
* `from_agent` — caller's `agent_id` slug (e.g. `cre-investment-memo`).
* `to_agent` — receiver's `agent_id` slug (e.g. `credit-risk`).

Renderers turn markers into `[C1]` / `[C2]` / ... superscripts, with
HTML emitting `<sup class="consult-ref">` + an accessible drawer;
markdown emits `[^c1]` footnotes; DOCX/PDF/XLSX use the compact
`[C1]` format via `_provenance_text.apply_provenance_text_pass`. PPTX
emits a dedicated **Consulted Specialists** slide at the end of the
deck, mirroring the Key Facts slide pattern.

## Appendix format

Every renderer appends a **Consulted Specialists** section listing
each consultation with:

```
[C1] <to_agent> (requested by <from_agent>): "<sub_question excerpt>"
     — <duration_ms>ms, confidence <0.XX>, <N> caveat(s)
```

The receiver's own `[PROV:...]` / `[WEB:...]` / `[FACT:...]` markers
surface **transitively** in the caller's vault / web / fact
appendices — the consultation layer adds attribution without hiding
the underlying evidence chain. The linkage lives in
`ArtifactProvenanceRow.provenance_detail.receiver_sources` for the FE
to render on hover.

## Memory scope `consultation`

Every consultation writes two rows:

1. **`AgentConsultationRow`** (migration 055) — full structured
   record: `sub_question`, `context_summary`, `answer_text`,
   `confidence`, `caveats_json`, `sources_json`, `tokens_used`,
   `duration_ms`, `status`. Pair-keyed index
   `ix_agent_consultations_tenant_pair` makes
   `build_consultation_context()` cheap.
2. **`MemoryRow` with `scope='consultation'`** — semantic summary of
   the exchange, keyed on `consultation_pair_key = "from:to"` for the
   partial index `ix_memories_tenant_consultation`. Exempt from
   dedup (`_is_near_duplicate` short-circuits `False` on scope=
   consultation — repetition is the point) and from nightly
   consolidation (`run_tenant_consolidation` filters
   `scope != 'consultation'`).

## Recall cadence — how the network effect compounds

When agent A delegates to B in tenant T, `build_consultation_context`
runs three queries scoped to `tenant_id=T, from_agent=A, to_agent=B`:

1. Top-5 `AgentConsultationRow` rows, ordered by `created_at DESC`.
2. Top-5 semantic matches from `scope='consultation'` `MemoryRow` by
   vector similarity to `sub_question`.
3. Dedup by `consultation_id`; format into a `## PRIOR
   CONSULTATIONS` block that prepends the receiver's user message.

First consultation → empty block. Second consultation → receiver
sees the distilled first exchange. By the tenth, B has accumulated
shared context about A's projects, recurring sub-questions, and past
verdicts — that's the network effect.

## Privacy — consultations never cross tenants

Every `AgentConsultationRow` carries `tenant_id`; the table's RLS
policy `tenant_id = current_setting('app.current_tenant_id')::text`
enforces isolation at the Postgres level. `recall_consultation_history`
and the pair-key index are both tenant-scoped. A consultation written
by one tenant can never surface in another tenant's context window.

## Deadline semantics

The caller supplies `deadline_seconds` (default
`settings.consultation_default_deadline_s = 45`). The tool wraps the
receiver's mini-agentic loop in `asyncio.wait_for(deadline_seconds)`.
Timeout → partial answer captured with `status='timeout'`, the row
is still persisted, and the caller gets a graceful
`ToolResult.error`. The CONSULT marker is still emitted so the
artifact renderer can show the attempted consultation even when the
receiver didn't complete.

## Structured-return fallback

Receivers are prompted to emit a tail JSON object:

```json
{"answer": "...", "confidence": 0.85, "sources": ["PROV:abc", "WEB:xyz"], "caveats": ["..."]}
```

Malformed JSON → fallback to `AgentConsultation(answer=full_text,
confidence=0.5, sources=[], caveats=["structured_return_unavailable"])`
and a tick on `cyrenza_consultation_structured_return_failed_total`.
The consultation still writes + the caller still gets the answer; the
confidence defaults to 0.5 so downstream decision-makers know to
treat it cautiously.

## Tool-result threading

Rich consultation data threads into `ctx.tool_results_this_turn`
under **two keys** serving two purposes:

| Key | Content | Consumer |
|---|---|---|
| `"agent_consultation"` | Full payload — sub_question, answer_summary, confidence, caveats, receiver_sources, duration_ms, tokens_used, status | Persistence (`_build_consultation_detail`) + renderers (`_build_consultation_metadata`) |
| `"delegate_to_agent"` | Compact projection — consultation_id, from_agent, to_agent, confidence, sources_count, status | Turn-log scanning (stays under 400-byte envelope) |

The split keeps the turn log cheap to scan while the full record
remains available to the persistence + render path via the rich
surface.

## Orphan handling

An inline `[CONSULT:missing_id:...]` marker that has no matching
`consultation_id` in `ProvenanceMap` renders as the visible `[?]`
sentinel (shared `ORPHAN_SENTINEL` across all marker types) and
ticks `cyrenza_artifact_prov_marker_orphan_total{marker_type="consultation"}`.
The reviewer's `scan_orphan_sentinels` pass promotes this to a
`major` review issue with code `prov_marker_orphan_rendered` and
flips `review_status='failed'`. A hallucinated CONSULT marker
therefore surfaces loudly — it never vanishes silently.

## Default-on rollout

Shipped default-on per Core Principle #6. No feature flag gates
consultation writes, marker parsing, renderer appendix, or
persistence. The original plan's `consultation_default_deadline_s`
and `consultation_history_max_items` live in `cyrenza/config.py` as
tunables, not flags.

## Diagnostic queries

Count recent consultations by pair in tenant T:

```sql
SELECT from_agent, to_agent, COUNT(*) AS n, AVG(confidence) AS avg_conf
FROM agent_consultations
WHERE tenant_id = :tid AND created_at > NOW() - INTERVAL '30 days'
GROUP BY 1, 2 ORDER BY n DESC LIMIT 20;
```

Find consultations that timed out:

```sql
SELECT id, from_agent, to_agent, duration_ms, created_at
FROM agent_consultations
WHERE tenant_id = :tid AND status = 'timeout'
ORDER BY created_at DESC LIMIT 50;
```

Audit transitive citation propagation for an artifact:

```sql
SELECT marker_id, source_type,
       provenance_detail->>'consultation_id' AS cid,
       provenance_detail->'receiver_sources' AS receiver_sources
FROM artifact_provenance
WHERE artifact_id = :aid AND source_type = 'consultation';
```

## Tests

* `tests/test_agent_consultation_storage.py` — storage-layer
  contract (CRUD, pair-index, dedup exemption, consolidation
  exemption, RLS tenant isolation). Marker `@pytest.mark.real_db`.
* `tests/test_delegate_agent_v2.py` — tool layer: input schema,
  structured-return parse + fallback, deadline timeout,
  `PRIOR CONSULTATIONS` block assembly, depth-cap regression,
  cross-tenant isolation.
* `tests/test_consult_marker.py` — marker + provenance + renderer
  appendix end-to-end (22 scenarios, unit-mock level).
