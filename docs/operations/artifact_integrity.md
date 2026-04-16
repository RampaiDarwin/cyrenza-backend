# Artifact Integrity — Runbook

How to diagnose "the agent announced an artifact and nothing surfaced"
post-Tranche-6.

## What changed

Pre-Tranche-6, the path looked like:

```
Agent emits "Producing the X report..." (text block)
  ↓
create_artifact called
  ↓
Synthesis raises SynthesisEngineError
  ↓
Caught + logged warning + falls through to legacy renderer
  ↓
Legacy renderer produces empty file (no findings, no sections)
  ↓
ToolResult.success({"artifact_id": "x", "size_bytes": 200, ...})
  ↓
Stream layer emits artifact_block_start
  ↓
FE shows artifact tile pointing at an empty file
```

Post-Tranche-6, three layers ensure the agent either gets a real
artifact or a clear error:

1. **Synthesis errors are surfaced** — `except SynthesisEngineError`
   returns `ToolResult.error(synthesis_failed)` unless the caller
   passed hand-authored `sections`/`content`.
2. **Post-render integrity gate** — after `_create_docx` /
   `_create_pdf` / etc., `verify_artifact_produced()` checks bytes ≥
   500 (binary formats only) AND synthesis word count ≥ 100. Below
   either threshold → `ToolResult.error(integrity_*)`.
3. **Stream-layer defensive emission** — if `result.is_error=False`
   but the data dict is missing required fields (`artifact_id`,
   `title`, `format`, `size_bytes`, `download_url`, `filename`), we
   log `artifact_event_skipped_incomplete_result` AND emit a safety
   warning SSE so the FE shows a clear failure.

## Diagnostic queries

### "Was an artifact attempt made for this conversation?"

```sql
SELECT created_at, agent_id, outcome, error,
       input_summary->>'artifact_type' AS type,
       input_summary->>'synthesis_used' AS used_synthesis,
       input_summary->>'final_bytes' AS bytes,
       input_summary->>'word_count' AS words
FROM tool_invocation_audit
WHERE conversation_id = '<convo-id>'
  AND tool_name = 'create_artifact'
ORDER BY created_at;
```

### "Show me every integrity-gate failure in the last hour"

```sql
SELECT created_at, agent_id, error,
       input_summary->>'artifact_type' AS type
FROM tool_invocation_audit
WHERE tool_name = 'create_artifact'
  AND outcome = 'soft_fail'
  AND error LIKE 'integrity_%' OR error LIKE 'Artifact%empty%'
  AND created_at > now() - interval '1 hour';
```

### "Per-agent integrity-gate fire rate"

```sql
SELECT agent_id,
       COUNT(*) AS attempts,
       COUNT(*) FILTER (WHERE outcome != 'ok') AS failures,
       ROUND(100.0 * COUNT(*) FILTER (WHERE outcome != 'ok') / NULLIF(COUNT(*), 0), 1) AS fail_pct
FROM tool_invocation_audit
WHERE tool_name = 'create_artifact'
  AND created_at > now() - interval '24 hours'
GROUP BY agent_id
ORDER BY fail_pct DESC;
```

## Prometheus alerts

```promql
# Spike in integrity-gate triggers
sum by (reason) (rate(cyrenza_artifact_integrity_gate_triggered_total[5m]))

# Per-agent artifact failure rate
sum by (tenant_id) (rate(cyrenza_tool_invocations_total{tool_name="create_artifact",outcome!="ok"}[5m]))
  /
sum by (tenant_id) (rate(cyrenza_tool_invocations_total{tool_name="create_artifact"}[5m]))
```

Suggested alert threshold: integrity-gate fires > 5/min per tenant
indicates a model regression (synthesis quality dropped) or a tenant
prompt is producing thin findings.

## Common causes by `reason` label

| `reason` | What happened | Likely fix |
|---|---|---|
| `empty_output` | Rendered file < 500 bytes (binary format) | Synthesis failed AND no legacy fallback. Check the agent prompt — does it pass `findings`? |
| `empty_synthesis_output` | Synthesis returned but produced < 100 words | Quality gate miss / model refusal. Check the per-tenant template overrides + house style. |
| `missing_fields` | Tool returned success but artifact_id/download_url/etc. missing | Bug in a custom artifact synthesis path. Check `create_artifact._execute_impl` for early returns that bypass storage. |
| `synthesis_failed` | `SynthesisEngineError` raised, no legacy path | Investigate via `cyrenza/tools/artifact_synthesis/engine.py` logs. Check Anthropic outage. |

## Reproducing in dev

```bash
# Force the synthesis engine to fail and verify the agent gets a clear error
.venv/bin/python -c "
from cyrenza.tools.artifact_integrity import verify_artifact_produced
print(verify_artifact_produced(file_bytes=b'x'*100, synthesis_used=True,
                                synthesis_word_count=20, format='docx'))
"

# Should print:
# IntegrityCheck(ok=False, reason='empty_output', detail='...', ...)
```

## Manual workaround

If a tenant is hitting integrity gate fires consistently and the
team needs to ship a deliverable now:

* Have the agent pass hand-authored `sections` (legacy renderer
  bypasses synthesis).
* Or call `create_artifact` directly via the API with
  `synthesis: false` + populated `content`.

Both paths still pass through the integrity gate's bytes check (so
zero-content still errors), but skip the synthesis word-count gate.
