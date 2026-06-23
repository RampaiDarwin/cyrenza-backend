# Vault Tools v2 — Tranche 6 contract

Four tools, one routing matrix. Every endpoint description below is
the contract the OpenAPI spec emits to FE codegen.

## Tool routing decision matrix

| User intent | Right tool |
|---|---|
| "Find information about X" / "What do we know about Y" | **vault_search** (semantic; returns passages) |
| "Find the file named X" / "Locate CV_007" | **vault_search** (filename + content hybrid; snippets) |
| "Read file_id abc" / "Extract all clauses from this contract" | **vault_fetch(file_id=…)** (single file, full content) |
| "Summarise this file about Y" / large PDF | **vault_fetch(file_id=…, query=…)** (top-K chunks) |
| "What's the EBITDA in row 14?" / csv/xlsx | **vault_fetch(file_id=…)** (auto-tabular) |
| "Quick overview of this folder" | **vault_fetch(folder_id=…)** (fan-out, snippets only) |
| "Analyse 10+ files" / "Cross-document deliverable" | **vault_analyze_folder** OR **batch_process** |

**Hard rule**: never loop `vault_fetch` over many files. The system
enforces this with three guardrails (Phase C):
* Folder fan-out > 100 files → `vault_fetch` refuses with a redirect.
* 5+ single-file fetches in one turn → system nudge appears in next round.
* 11+ single-file fetches → 11th call errors.

---

## `vault_search`

Hybrid filename + semantic search. Returns up to `limit` files with
snippets so the agent can decide which to read.

### Input

```json
{
  "query": "string (>= 3 chars, required)",
  "document_type": "pdf | docx | xlsx | csv | txt | markdown | html | json | image (optional)",
  "scope_folder_id": "UUID (optional — restricts to folder + descendants)",
  "semantic": "boolean (optional, default false — true skips the filename leg)",
  "semantic_min_score": "0.0–1.0 (optional, default 0.3)",
  "limit": "int (optional, default 20, max 50)"
}
```

### Output

```json
{
  "query": "...",
  "results": [
    {
      "file_id": "...",
      "filename": "Smith_Contract.pdf",
      "document_type": "pdf",
      "size_bytes": 124000,
      "folder_id": "...",
      "folder_path": "Reports/2025",
      "is_indexed": true,
      "snippet": "...top-300-char chunk preview, only when indexed...",
      "match_type": "filename | semantic | hybrid",
      "filename_score": 0.8,
      "semantic_score": 0.71,
      "combined_score": 0.737,
      "created_at": "2026-04-15T08:18:00Z"
    }
  ],
  "total_found": 7
}
```

### Scoring

`combined_score = 0.3 * filename_score + 0.7 * semantic_score`. Hits
sorted by `combined_score` descending. Filename match scores: exact=1.0,
starts-with=0.8, contains=0.5, folder-path-only=0.3.

### Circuit breaker

If Weaviate p99 > 2s in the last 60s, the semantic path is skipped for
the next 60s. Hits return with `match_type="filename"` only and
`semantic_score=0.0`. Logged as `vault_hybrid_search_semantic_breaker_open`.

---

## `vault_fetch`

Four modes, dispatched by input shape:

| Input | Mode | Use when |
|---|---|---|
| `file_id` alone | `single_file` | reading a specific file end-to-end |
| `file_id` + `query` | `query_scoped` | targeted slice of a large indexed file |
| `file_id` of csv/xlsx | `tabular` | structured tabular data |
| `folder_id` alone | `folder_fanout` | quick folder overview (NOT analysis) |

`file_id` and `folder_id` are mutually exclusive — both → 400.

### Input

```json
{
  "file_id": "string (mutually exclusive with folder_id)",
  "folder_id": "UUID (mutually exclusive with file_id)",
  "query": "string (optional — triggers query_scoped on a file, scopes snippets in folder mode)",
  "pages": "string (optional, PDF only, e.g. '1-5')",
  "max_chars": "int (optional, default 50000, single_file mode)",
  "offset": "int (optional, default 0, single_file mode pagination)",
  "top_k": "int (optional, default 5, max 20, query_scoped mode)",
  "max_rows": "int (optional, default 500, max 5000, tabular mode)",
  "use_indexed_chunks": "bool (optional — assemble from vector store on indexed file)"
}
```

### Output — single_file mode

```json
{
  "file_id": "...",
  "filename": "...",
  "document_type": "pdf",
  "mode": "single_file",
  "content": "...full or truncated text...",
  "truncated": false,
  "total_chars": 12345,
  "total_bytes": 12345,
  "offset": 0,
  "has_more": false,
  "size_bytes": 50000,
  "page_count": 12,
  "download_url": "/v1/vault/.../download"
}
```

### Output — query_scoped mode

```json
{
  "file_id": "...",
  "filename": "...",
  "document_type": "pdf",
  "mode": "query_scoped",
  "query": "...",
  "chunks": [
    { "text": "...", "score": 0.87, "chunk_index": 12, "chunk_id": "...", "chunk_type": "standard" }
  ],
  "size_bytes": 5_000_000,
  "download_url": "..."
}
```

### Output — tabular mode

```json
{
  "file_id": "...",
  "filename": "balance_sheet.xlsx",
  "document_type": "xlsx",
  "mode": "tabular",
  "headers": ["Account", "FY23", "FY24"],
  "rows": [["Revenue", "100M", "115M"], ...],
  "row_count": 2847,
  "truncated_rows": 2347,
  "sheet": "Sheet1",
  "other_sheets": ["Notes", "Pivots"],
  "download_url": "..."
}
```

### Output — folder_fanout mode

```json
{
  "folder_id": "...",
  "folder_path": "Reports/2025",
  "file_count": 47,
  "files": [
    { "file_id": "...", "filename": "...", "document_type": "pdf",
      "size_bytes": 12000, "is_indexed": true,
      "content_preview": "...short snippet (300 chars max)..." }
  ],
  "truncated_files": 27,
  "routing_redirected": false,
  "suggested_next_action": {
    "tool": "batch_process",
    "reason": "Folder contains 47 files. vault_fetch fan-out returns overview only ...",
    "recommended_input": { "folder_id": "...", "analysis_brief": "..." }
  },
  "mode": "folder_fanout"
}
```

When the folder contains > 100 files, the call **errors** with
`routing_redirected: true` and the agent is forced to use `batch_process`
instead.

---

## `vault_search`

Semantic search across the workspace knowledge base.

### Input

```json
{
  "query": "string (required)",
  "top_k": "int (optional, default 10, max 30)",
  "domain": "string (optional, e.g. 'finance')",
  "min_score": "0.0–1.0 (optional, default 0.3)",
  "source_ids": "list[str] (optional, restricts to specific files)",
  "folder_id": "UUID (optional, restricts to folder + descendants)"
}
```

When `folder_id` and `source_ids` are both set, the intersection is used.

### Output

```json
{
  "query": "...",
  "results": [
    {
      "content": "...passage text...",
      "score": 0.87,
      "source_id": "...",
      "source_name": "...",
      "chunk_id": "...",
      "chunk_type": "standard | parent | child"
    }
  ],
  "total_found": 12
}
```

---

## `vault_analyze_folder` (Tranche 6 NEW)

Routing shortcut for "analyse every file in a folder." Wraps
`batch_process` so agents pick the right verb naturally.

### Input

```json
{
  "folder_id": "UUID (required)",
  "analysis_brief": "string (required) — what to extract / analyse",
  "target_artifact_type": "string (optional, e.g. 'cv_shortlist', 'contract_risk_matrix')",
  "output_format": "docx | xlsx | pdf (optional, default xlsx)"
}
```

### Output

Mirrors `batch_process` output, decorated with:

```json
{
  ...batch_process result...,
  "via": "vault_analyze_folder",
  "source_folder_id": "...",
  "source_file_count": 47
}
```

### Behaviour

1. Resolves `folder_id` → file IDs (respects 1000-file cap).
2. Calls `batch_process` with `file_ids` + `analysis_brief` as
   `instruction` + `generate_spreadsheet=true` (when
   `output_format=xlsx`).
3. Returns the synthesized cross-document deliverable.

---

## Audit + observability

Every call to all four tools is recorded in `tool_invocation_audit`:

* `tool_name`
* `input_summary` (sanitised dict — query strings capped at 120 chars, etc.)
* `duration_ms`
* `outcome` ∈ {`ok`, `soft_fail`, `hard_fail`, `redirected_to_batch`}
* `agent_id`, `tenant_id`, `conversation_id`, `message_id`

Rows older than 48h are swept by the scheduler. Prometheus metrics:

* `cyrenza_tool_invocations_total{tool_name, tenant_id, outcome}`
* `cyrenza_tool_invocation_duration_seconds{tool_name, tenant_id}`
* `cyrenza_vault_search_match_type_total{match_type}`
* `cyrenza_batch_routing_redirected_total{from_tool, to_tool, agent_id}`

---

## Error codes

| Code | Meaning |
|---|---|
| `validation_error` | Bad input shape (missing required, mutually exclusive both set, query < 3 chars) |
| `not_found` | File / folder doesn't exist or not visible to caller |
| `permission_denied` | Cross-tenant or cross-workspace access attempt |
| `routing_redirect` | Phase C guard: agent should use `batch_process` |
| `routing_loop_ceiling` | Phase C hard refuse: 11th vault_fetch in one turn |
| `synthesis_failed` | Artifact synthesis raised; no legacy fallback available |
| `integrity_empty_output` | Post-render gate: < 500 bytes (binary formats only) |
| `integrity_empty_synthesis_output` | Post-render gate: synthesis returned < 100 words |
| `internal_error` | Unhandled exception |
