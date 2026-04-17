# Replay Corpus — Fixtures Runbook

A fixture is one representative Cyrenza request plus the structural
assertions that must continue to hold. The replay corpus is the
single highest-leverage reliability investment in Phase B because
it catches regressions unit tests miss.

## Why synthetic fixtures today, real anonymized requests tomorrow

The 16 fixtures that ship with this repo are synthetic — they were
written by hand to cover every industry and the common tool-category
combinations (vault + artifact, vault + calc + artifact, batch +
artifact, etc.). They exercise the real routing code path and would
catch any regression that breaks agent selection for a prototypical
request.

**The goal is 50 anonymized real requests.** Operators should
contribute anonymized fixtures from production traffic over time.
This document is the procedure.

## Adding a real anonymized fixture

### 1. Capture with user consent

Every contributed fixture must come from a user who has explicitly
opted in to research/replay contributions. The consent capture flow
is tracked in Phase C (admin-UI checkbox on conversation detail).
Until that ships, ask users directly and keep a record.

### 2. Anonymize

Before the fixture leaves production:

- Replace real tenant names + identifiers with neutral placeholders
  (`Acme Corp`, `MidCapIndustries`, etc.)
- Replace real personal names with anonymous equivalents
- Replace real addresses with comparable but fictional ones
- Replace vault filenames with descriptive-but-synthetic ones
  (`nda_draft_v3.pdf`, `pl_q1_2026.xlsx`)
- Scrub any $ figures that would identify the organization; keep
  them order-of-magnitude accurate so the request still exercises
  the right code paths
- Preserve the structural shape of the request — tool calls,
  artifact type, industry — because that's what the assertions key
  on

### 3. Write the YAML

```yaml
id: <industry>-<short-verb>-<sequential-nnn>
industry: <one of: legal | finance | insurance |
          commercial_real_estate | residential_real_estate |
          consulting | marketing | business>
input_text: |
  <The anonymized request, verbatim minus PII scrubbing>
vault_files: [list_of_synthetic_filenames.ext]
expected:
  routed_industry: <canonical industry>
  min_input_chars: <sanity floor on input length>
  required_tool_categories:
    - vault       # any of: vault | artifact | rag | batch |
    - artifact    # web | delegate | extract | calc
  max_routing_latency_ms: 2000
tags: [smoke]     # include 'smoke' only for a representative prototype
notes: |
  <Why this fixture exists. What regression would it catch?>
```

### 4. Validate locally

```
pytest tests/replay_corpus/test_loader.py -v
pytest tests/replay_corpus -m replay_smoke -v      # if tagged smoke
pytest tests/replay_corpus -m replay_full -v
```

All three must stay green. If your fixture fails, either:
- The fixture's `expected` block doesn't match how Cyrenza actually
  routes the request today. Investigate — this is exactly the kind
  of surprise the corpus is supposed to surface.
- A legitimate regression exists. Congratulations — the corpus
  just earned its keep.

### 5. Tag `smoke` sparingly

The smoke subset runs on **every PR** (see
`.github/workflows/ci.yml` → `replay-smoke` job). Keep it small
(~5 fixtures) and representative. Tag a fixture `smoke` if:

- It covers an industry that no other smoke fixture covers, OR
- It exercises a tool-category combination no other smoke covers, OR
- It's the canonical "if this breaks, Cyrenza is broken" request
  for an industry (e.g. `rre-cma-sea-point-001`).

Do not tag `smoke` just because a fixture is interesting. Every
smoke fixture adds 1-2 seconds to every PR build.

## What the harness asserts today vs tomorrow

### Today (route-only, fast)

- The request routes to the expected **industry**
- The routed agent has at least one tool in each required category
- The request length meets the declared floor
- Routing latency is under the declared budget
- No exception was raised during routing

### Tomorrow (nightly with real LLM)

Nightly (`replay_full` marker, gated on `CYRENZA_REPLAY_REAL_LLM=1`)
runs routing with real LLM inference + real embeddings and
additionally asserts:

- `expected.routed_industry` matches exactly
- `expected.routed_agent_id` matches exactly when specified
- The routed agent carries at least one tool in each
  `required_tool_categories` bucket

Without the env var set, every full-tier test auto-skips. This
keeps PR CI fast (stub embeddings would produce false positives on
specific-industry assertions) while preserving the nightly signal.

#### Future extension: full pipeline

The full-pipeline replay (actually running the agentic loop + tool
calls + artifact synthesis) is a Phase C+ target. When it ships
it'll layer on:

- Was an artifact produced?
- Was it the expected format?
- Did the expected tool *calls* actually happen (not just
  availability)?
- Did the response clear the visible-token floor?

## Anti-patterns

- **Don't assert on verbatim text.** LLM output is stochastic. A
  fixture that checks for the exact phrase "Based on the data" will
  fail at random. Assertions live at the structural level —
  industry, tools, artifact presence.
- **Don't commit real PII.** Even internal-only repos are a
  distribution boundary. If you aren't 100% sure the anonymization
  is complete, ask a second reviewer before merging.
- **Don't make fixtures too short.** A request under ~100 chars
  doesn't exercise the router's embedding + cosine-similarity path
  meaningfully. `min_input_chars` in the fixture's `expected` block
  guards against accidental truncation during anonymization.
- **Don't chain-ship smoke fixtures.** One smoke fixture per PR max.
  PR CI latency matters more than corpus breadth.

## Chaos tests are sibling, not child

The chaos harness (`tests/chaos/`) is deliberately separate. Chaos
tests inject faults (provider killed mid-stream, tool timeout,
malformed model output, etc.) and assert **graceful degradation** —
SSE error event emitted, audit row written, no stuck transaction.
They run weekly via `.github/workflows/chaos-weekly.yml` and don't
consume corpus fixtures. See `tests/chaos/faults.py` for the
available fault injectors.
