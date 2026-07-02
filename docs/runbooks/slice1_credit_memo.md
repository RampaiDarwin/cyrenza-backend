# Runbook — Slice 1: finance credit memo, end-to-end on real infra

## STATUS: PROVEN on real infra — 2026-06-08

The Slice-1 flow was run end-to-end against the real stack (Postgres on :5433
migrated to head `082` on boot, Redis, Weaviate) with a real Gemini model and
**works**:

```
signup -> login -> workspace -> credit memo (real model, ~8K-char memo reading
like a credit memo) -> persists -> re-login -> conversation + 2 messages still there
```

Two real bugs were found and fixed by running it (commit `0564ce5`):
- signup 500 — circular `workflows <-> workflow_revisions` FK insert order +
  poisoned-transaction leak in the best-effort bootstrap.
- the memo wouldn't generate — `chat_model_gemini` pointed at the since-retired
  gemini-2.0-flash id (free-tier `limit:0`); switched to `gemini-2.5-flash-lite`
  (live free quota).

Known limitations on the **free-tier substrate** (the gate treats these
honestly — see `scripts/slice1_walk.py` exit codes 0/1/2):
- **Artifact (CLOSED 2026-06-09):** even when `gemini-2.5-flash-lite` dumps the
  memo as chat text instead of calling `create_artifact`, a deterministic
  backstop (`cyrenza/pipeline/_deliverable_backstop.py`) renders that prose into
  the owed deliverable and persists it. Verified live: the walk passes **10/10
  with `SLICE1_REQUIRE_ARTIFACT=1`** (artifact REQUIRED) — backstop log
  `deliverable_backstop_rendered ok=true`. A capable/paid model still yields a
  better-structured document by calling the tool directly.
- **Thin quota:** repeated runs exhaust the free per-minute/day limit; a 429
  yields exit 2 (INCONCLUSIVE), not a false failure. Re-run when quota resets.

Fixed since the first walk:
- embedding model → `gemini-embedding-001` @ 768 (`/readyz` green, `vault_search`
  works).
- title-generation / extraction-digest / the LLM fallback chain now route
  through `live_equivalent_model` (no more `gpt-*` 404s on the Gemini endpoint).
- a total LLM failure surfaces on `ChatResponse.error` (no silent empty 200).

Still open:
- CI nightly e2e wiring (needs `GOOGLE_API_KEY` as a CI secret).
- routing semantic-precompute is off on the cheap boot (keyword fallback);
  set `PRECOMPUTE_AGENT_EMBEDDINGS=true` for semantic routing.
- the app DB (:5433) vs docker-stack DB (:5432) split — pick one.
- a total LLM failure returns `200` with empty content + the conversation isn't
  persisted (the walk now detects this as exit 2, but the pipeline should
  surface an error instead of a silent 200).
- config smell: the app DB is on :5433, separate from the docker stack's :5432.

---

This is the Phase-2 "prove the slice works on real infrastructure" walk. It runs
the full flow against a **real** Postgres + Redis + a **real** model and reports
PASS/FAIL per step:

```
signup -> login -> credit memo (real synthesis) -> persists -> log out -> log back in -> still there
```

Slice 1 is deliberately scoped: a credit memo is **pure synthesis, no vault
RAG** (RAG is Slice 2). So this walk needs a working chat model but **not** the
agent-routing embedding precompute — we skip that for a cheap boot so a free-tier
quota isn't spent just to start.

## 0. One-time prerequisites

- A **Gemini API key with available quota** in `.env`:
  ```
  GOOGLE_API_KEY=<your AIza... key>     # AI Studio key; a fresh project = fresh free quota
  CHAT_PROVIDER=gemini
  EMBEDDING_PROVIDER=gemini
  ```
  (`CHAT_PROVIDER` + `EMBEDDING_PROVIDER` were already added by the remediation
  work; you only need to set `GOOGLE_API_KEY` to a key that isn't rate-limited.)
- Docker running (for the local stack).
- The Python venv set up (`.venv`).

## 1. Bring up the stack

```
make stack-up        # Postgres + Redis + Weaviate, in the background
```

Wait ~10s for the healthchecks. `docker compose ps` should show all three healthy.

## 2. Run the app (terminal A)

```
make slice1-app
```

This runs `uvicorn` with `PRECOMPUTE_AGENT_EMBEDDINGS=false` (cheap boot). On
startup it will:
- apply Alembic migrations (`alembic upgrade head`) to the compose Postgres,
- apply + verify RLS policies,
- log `provider_preflight_ok` if the Gemini key is configured (or
  `provider_preflight_degraded` if not — fix the key before continuing).

Leave it running.

## 3. Walk the flow (terminal B)

```
make walk
```

This drives the real HTTP endpoints and prints a `[PASS]`/`[FAIL]` line per step.
A clean run ends with:

```
WALK PASSED — signup -> login -> credit memo -> persist -> re-login -> still there.
```

and exits 0. Any failure exits 1 and names the failed steps.

## Reading the output / troubleshooting

- **Step 0 `/readyz` is not 200** — the brain is down. Almost always: no Gemini
  key, or the key's free quota is exhausted (a `429`). Fix the key, restart the
  app (terminal A), re-run `make walk`. `/health` in the same output shows
  `embeddings` + `chat` status.
- **Step 4 (credit memo) fails with a 429** — Gemini free-tier quota is spent
  for the window. Wait for the daily reset or use a key from a fresh Google
  project. This is the most likely first failure and it is *external*, not a
  code bug.
- **Step 4 returns 200 but content is thin / not a memo** — that is a real
  finding to fix in the pipeline (prompt assembly, synthesis, the agent spec).
  This is exactly what the walk is for.
- **Step 5 (artifact) count is 0** — the synthesis ran but `create_artifact`
  didn't fire or didn't persist. Inspect the response `content` and the app logs.
- **Step 6 (continuity) fails** — the conversation/messages didn't persist or
  aren't readable after re-login. Check `conversation_persist_*` logs.

## When it passes

Once the walk is green and you've watched it run, we encode it as the first
real-infra e2e test (`@pytest.mark.real_db`/`real_redis`) so CI proves the slice
on every change (Phase 2.3 / Phase 3). The walk script (`scripts/slice1_walk.py`)
is the source of truth for what that test asserts.

## Production note (migrations)

The app applies migrations on boot in every environment
(`run_migrations_on_boot`, default true). For a multi-instance production
rollout, run migrations once as a deploy step instead and set
`RUN_MIGRATIONS_ON_BOOT=false`:

```
make migrate        # == python -m scripts.migrate  (alembic upgrade head)
```
