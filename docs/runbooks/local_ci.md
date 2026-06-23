# Local CI Stopgap

## Why this exists

**GitHub Actions has never successfully run on this repository.** Every
triggered workflow — `pull_request`, `push`, and manual `workflow_dispatch` —
terminates immediately with `startup_failure`, before a single step executes.

This is **not a workflow-file bug.** It has been proven:

- `actionlint` reports `.github/workflows/ci.yml` as clean.
- A valid manual dispatch of a minimal one-line workflow fails identically.
- The failure mode is account/repo-level, not job-level.

The fix lives in **GitHub billing / account verification settings**, not in
code. Until that is resolved, "CI green" on github.com means nothing on this
repo — trust the local runner and `pytest`, not the Actions tab.

`scripts/run_ci.py` is the stopgap: a stdlib-only Python runner that executes
the **same commands** and **same pytest marker exclusions** as the PR-tier jobs
in `.github/workflows/ci.yml`, on a developer machine, with a truthful
pass/fail summary.

## Gate → ci.yml job mapping

Every PR-tier job in `ci.yml` is wired into the runner with the same command.
Nothing is dropped to make the runner green.

| Runner gate              | ci.yml job (`name:`)                  | Command (local-canonical)                                                                 | Tier    |
| ------------------------ | ------------------------------------- | ----------------------------------------------------------------------------------------- | ------- |
| `lint`                   | `lint` — Lint (ruff)                  | `ruff check cyrenza scripts tests`                                                         | fast    |
| `dormant-flag-gate`      | `dormant-flag-gate`                   | `check_no_dormant_flags.py` then `--audit` (both must pass)                               | fast    |
| `agent-produces-gate`    | `agent-produces-gate`                 | `pytest tests/test_agent_produces_resolves.py`                                            | fast    |
| `unit-tests`             | `unit-tests` — Unit tests (mocked)    | `pytest tests/ -m "not integration and not quality_beats and not replay_smoke and not replay_full and not chaos and not real_db and not real_redis and not e2e"` | full    |
| `replay-smoke`           | `replay-smoke`                        | `pytest tests/replay_corpus/ -m replay_smoke`                                              | full    |
| `cma-bellwether`         | `cma-bellwether`                      | `pytest tests/test_pipeline_beats.py`                                                      | full    |
| `routing-quality`        | `routing-quality` (var-gated)         | `pytest tests/test_routing_quality.py tests/test_routing_multilingual.py tests/test_routing_ambiguity.py` | routing |
| `rls-integration`        | `rls-integration` (real Postgres)     | `pytest tests/ -m real_db`                                                                 | infra   |
| `rate-limit-integration` | `rate-limit-integration` (real Redis) | `pytest tests/ -m real_redis`                                                              | infra   |

Notes on faithful differences:

- The runner uses `--tb=line -p no:cacheprovider` where `ci.yml` uses
  `--tb=short`. Same tests, same markers, same paths — just a tighter traceback
  and a pinned-off cache for reproducibility on a dev box.
- `routing-quality` mirrors `ci.yml`'s `if: ${{ vars.ROUTING_CALIBRATED == 'true' }}`.
  Locally it is gated on `CYRENZA_ROUTING_CALIBRATED=1` and is **off by default** —
  it needs a paid/rate-limited embedding + Gemini provider to mean anything.
- `rls-integration` and `rate-limit-integration` need service containers. They
  run only with `--with-infra` **and** explicit ephemeral test URLs (see below).

## True current state per gate (honest — measured locally)

This is the real local pass/fail today. Failing gates are **kept wired** in the
runner; the runner reports the failure rather than hiding it.

| Gate                     | Local state | Detail                                                                                                                                |
| ------------------------ | ----------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| `lint`                   | **FAIL**    | ruff reports **564 errors** (N806×172, B904×54, F841×53, F401×50, I001×49, E402×26, B017×20, …). 95 auto-fixable via `ruff check --fix`. |
| `dormant-flag-gate`      | PASS        | 13 `bool=False` settings all justified on the allowlist; all 13 allowlist entries map to live config.                                |
| `agent-produces-gate`    | PASS        | 3 tests pass (~1s).                                                                                                                   |
| `unit-tests`             | **FAIL**    | 151 failed, 8407 passed, 140 skipped, 66 errors (~32 min). Clusters: agent-depth import errors (business/marketing/consulting/insurance), agent-YAML hygiene/lint/quality, prompt-guard wiring, vault resolver, prov-streaming, multilingual, regulatory-UK, artifact characterisation goldens. |
| `replay-smoke`           | **FAIL**    | 1 failed / 4 passed — `consulting-market-entry-001` routing took 2154.9 ms vs a 2000 ms budget (latency, not a wrong-agent failure). |
| `cma-bellwether`         | PASS        | 2 tests pass (~30s). The "does Cyrenza work?" beat is green.                                                                          |
| `routing-quality`        | SKIPPED     | Off by default (needs a calibrated provider). Set `CYRENZA_ROUTING_CALIBRATED=1` to arm.                                              |
| `rls-integration`        | SKIPPED     | Needs `--with-infra` + ephemeral `CYRENZA_TEST_DB_URL`.                                                                               |
| `rate-limit-integration` | SKIPPED     | Needs `--with-infra` + ephemeral `CYRENZA_TEST_REDIS_URL`.                                                                            |

So `make ci` (full) **currently exits 1** because `lint`, `unit-tests`, and
`replay-smoke` fail. That is the truthful state — the runner is doing its job.
`make ci-fast` exits 1 today solely because of `lint`; the other two fast gates
pass. The path to a green full run is: fix the 564 lint errors, the 151 unit
failures + 66 collection errors, and the one replay latency regression.

## How to run

```sh
make ci          # all PR-tier gates (default --full). Exits 1 if any fail.
make ci-fast     # sub-30s pre-push subset: lint + dormant-flag + agent-produces
make ci-list     # print the gate table — what will run, what is skipped + why
```

Or call the runner directly:

```sh
.venv/bin/python scripts/run_ci.py --full
.venv/bin/python scripts/run_ci.py --fast
.venv/bin/python scripts/run_ci.py --list
```

The runner streams each gate's output live, then prints an aligned
`job | mirrors | result | time` summary and a final `RESULT: PASS/FAIL` line.
It auto-detects `.venv/bin/python` and `.venv/bin/ruff`, falling back to PATH.

## Install the pre-push hook

The hook runs `make ci-fast` (the sub-30s subset) and blocks the push on
failure:

```sh
make ci-install-hooks      # sets git config core.hooksPath=scripts/githooks
```

Bypass for a single push (use sparingly):

```sh
git push --no-verify
```

To uninstall: `git config --unset core.hooksPath`.

## Running the infra gates safely (ephemeral containers only)

`rls-integration` and `rate-limit-integration` run **destructive** tests
(`real_db` truncates tables; `real_redis` flushes keys). The runner **refuses**
to run them against the dev database (`:5433`), the default Postgres port
(`:5432`), or a low/default Redis logical DB on `:6379` — it prints a visible
`SKIPPED` line with the reason instead.

Spin up throwaway containers on non-dev ports, then point the test URLs at
them:

```sh
# Ephemeral Postgres (note: NOT :5432/:5433 — the runner blocks those)
docker run --rm -d --name cyrenza-ci-pg \
  -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=cyrenza_test \
  -p 5440:5432 postgres:15

# Ephemeral Redis on a non-dev port, logical DB 15
docker run --rm -d --name cyrenza-ci-redis -p 6390:6379 redis:7

export CYRENZA_TEST_DB_URL="postgresql+asyncpg://postgres:postgres@localhost:5440/cyrenza_test"
export CYRENZA_TEST_REDIS_URL="redis://localhost:6390/15"

# ci.yml's rls-integration applies migrations before the real_db tests:
.venv/bin/python -m alembic upgrade head

.venv/bin/python scripts/run_ci.py --with-infra

# Tear down
docker rm -f cyrenza-ci-pg cyrenza-ci-redis
```

If `CYRENZA_TEST_DB_URL` / `CYRENZA_TEST_REDIS_URL` are unset or point at a dev
port, the gates are skipped with an explicit reason — they are never silently
omitted, and they never run against your dev data.

## Arming the calibrated routing gate

Mirrors `ci.yml`'s `routing-quality` job (gated on the repo variable
`ROUTING_CALIBRATED`). Off by default because it needs a real embedding
provider + Gemini key the thresholds were calibrated against:

```sh
CYRENZA_ROUTING_CALIBRATED=1 .venv/bin/python scripts/run_ci.py --full
```
