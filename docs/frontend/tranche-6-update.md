# Tranche 6 Frontend Update — Agent Work-Product Integrity

Three coupled backend changes that the FE needs to know about.

## TL;DR

1. **Artifact errors now surface clearly.** Pre-Tranche-6, the
   "agent says 'producing report…' and nothing appears" failure mode
   was silent. Now the FE will receive either a real artifact OR an
   explicit error SSE — never ghost text. Add a handler for the new
   `safety_warning` block with `warning_type=artifact_generation_failed`.

2. **`vault_search` and `vault_fetch` returned shapes changed.** Both
   tools now have richer outputs (snippets, match types, fan-out
   modes). Old fields preserved for backward compat for one release.

3. **Routing guardrails fire automatically.** When an agent tries to
   loop `vault_fetch` over many files, the system nudges it
   mid-conversation; over a hard ceiling, the call errors. The FE
   doesn't need to do anything — but you may want to surface the
   nudges in the UI as agent self-correction signals.

## 1. Artifact integrity — new error surfaces

### `safety_warning` SSE event

When the artifact tool reports success but the result is incomplete
(missing `artifact_id`, `download_url`, etc.), the stream emits:

```json
{
  "type": "safety_warning",
  "warning_type": "artifact_generation_failed",
  "message": "The artifact tool reported success but produced incomplete output (missing: artifact_id, download_url). No file was generated."
}
```

**Suggested UI**: a yellow inline notice in the chat thread saying
"Artifact generation failed — the system caught an incomplete result.
The agent will retry on the next message."

### Tool-result error shapes

`create_artifact` can now return:

| `error_code` | What it means |
|---|---|
| `synthesis_failed` | Synthesis engine raised, no legacy fallback. |
| `synthesis_setup_failed` | Spec / template / branding lookup raised. |
| `integrity_empty_output` | Render produced < 500 bytes (binary format). |
| `integrity_empty_synthesis_output` | Synthesis returned but < 100 words. |
| `validation_error` | Bad input from agent. |

The chat will see the error message in the tool_result content; surface
it to the user as "The agent's artifact attempt failed: <error>" rather
than swallowing.

## 2. `vault_search` v2 — hybrid + snippets + match types

### What's new in each result entry

```ts
type VaultSearchResult = {
  file_id: string;
  filename: string;
  document_type: string;
  size_bytes: number;
  folder_id: string | null;
  folder_path: string | null;       // NEW — display breadcrumb
  is_indexed: boolean;
  snippet: string | null;            // NEW — top-300-char chunk preview
  match_type: "filename" | "semantic" | "hybrid";  // NEW
  filename_score: number;            // NEW — 0.0–1.0
  semantic_score: number;            // NEW — 0.0–1.0
  combined_score: number;            // NEW — 0.3·fn + 0.7·sem
  created_at: string;
};
```

### New input params

```ts
{
  query: string;                     // unchanged
  document_type?: string;            // unchanged
  scope_folder_id?: string;          // NEW — restrict to folder + descendants
  semantic?: boolean;                // NEW — true skips filename leg
  semantic_min_score?: number;       // NEW — default 0.3
  limit?: number;                    // unchanged, default 20, max 50
}
```

### Suggested UI

* Show `snippet` as a 1–2 line preview under each result (greyed,
  italics).
* Show a small badge for `match_type`:
  - `filename` → 📄 "filename match"
  - `semantic` → 🔍 "content match"
  - `hybrid` → ✓ "exact match"
* When `is_indexed=false`, show "(not indexed)" so the user knows the
  snippet is missing for a reason.

## 3. `vault_fetch` v2 — four modes

The response shape now dispatches on the `mode` field:

| Mode | Triggered by |
|---|---|
| `single_file` | `file_id` alone (default behaviour preserved) |
| `query_scoped` | `file_id` + `query` (returns top-K chunks instead of full content) |
| `tabular` | `file_id` of a csv/xlsx (auto) |
| `folder_fanout` | `folder_id` alone |

### `tabular` mode

```ts
{
  mode: "tabular",
  headers: string[],
  rows: string[][],
  row_count: number,
  truncated_rows: number,
  sheet: string | null,           // primary sheet name (xlsx only)
  other_sheets: string[],         // additional sheet names (xlsx only)
  download_url: string,
}
```

**Suggested UI**: render as a table directly; if `truncated_rows > 0`,
show "showing 500 of 2,847 rows — download for full data."

### `folder_fanout` mode

```ts
{
  mode: "folder_fanout",
  folder_id: string,
  folder_path: string,
  file_count: number,
  files: Array<{
    file_id: string;
    filename: string;
    document_type: string;
    size_bytes: number;
    is_indexed: boolean;
    content_preview: string | null;
  }>;
  truncated_files: number,
  routing_redirected: boolean,    // true → call errored, batch_process required
  suggested_next_action?: {
    tool: string,                 // typically "batch_process"
    reason: string,
    recommended_input: {...},
  },
}
```

**Suggested UI**: file-list panel with previews; if `truncated_files > 0`,
show a callout: "47 more files in this folder — use 'analyse folder'
for full coverage."

### `query_scoped` mode

```ts
{
  mode: "query_scoped",
  query: string,
  chunks: Array<{
    text: string;
    score: number;
    chunk_index: number;
    chunk_id: string;
    chunk_type: "standard" | "parent" | "child";
  }>,
  size_bytes: number,
  download_url: string,
}
```

**Suggested UI**: render chunks as expandable cards sorted by score;
each card shows the chunk text + a score bar.

## 4. New tool: `vault_analyze_folder`

For "analyse every file in a folder" requests. The agent will reach
for this tool now; the result is a single artifact (xlsx by default).

```ts
// Input
{
  folder_id: string,
  analysis_brief: string,
  target_artifact_type?: string,
  output_format?: "docx" | "xlsx" | "pdf",  // default "xlsx"
}

// Output: same as batch_process, plus:
{
  ...batch_process result,
  via: "vault_analyze_folder",
  source_folder_id: string,
  source_file_count: number,
}
```

The artifact appears in the conversation as a normal artifact tile —
no FE changes required. The `via` field is informational.

## 5. Routing guardrails (informational)

When the agent gets nudged or refused, you may see:

* A new system-shaped `user` message in the conversation history
  starting with `SYSTEM NOTICE (stream-layer routing guard):` — this
  was injected by the backend and the agent saw it next round. Do
  NOT show this to the user; filter from the displayed transcript.
* Tool-result error with code `routing_loop_ceiling` — the 11th
  single-file `vault_fetch` in one turn was refused. Surface as a
  small inline note ("the agent was redirected to a more efficient
  tool").

## Migration window

Both v1 response shapes (without snippets / mode / etc.) and v2 are
emitted during the transition: v2 fields are additive (old fields
preserved). Plan to update FE rendering within one release.

## Testing locally

* `vault_search` "SETA" against the dev tenant → results carry
  `match_type: "hybrid"` for indexed files, `match_type: "filename"`
  for non-indexed.
* `vault_fetch` of a CSV → returns `mode: "tabular"` + headers/rows.
* `vault_fetch(folder_id=…)` of the dev `Candidate CV's` folder
  (which has 300 files) → returns `routing_redirected: true` and
  errors with `routing_redirect`. Agent retries via
  `vault_analyze_folder` or `batch_process`.

## Backend channel

`#backend-platform` for questions. The full contract lives in
`docs/api/vault_tools_v2.md`.
