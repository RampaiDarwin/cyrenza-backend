# Local CI

`scripts/run_ci.py` mirrors the pull-request gates in `.github/workflows/ci.yml`
and fails if any selected gate fails. It does not silently remove a red gate.

```bash
make ci-list
make ci-fast
make ci
```

The fast tier runs lint, Mypy, Bandit, dependency audit, dormant-feature
checks, and the assistant runtime contract. The full tier adds the mocked unit
suite and CRE transaction acceptance test.

## Infrastructure tests

Real-infrastructure tests must target disposable systems. `run_ci.py` rejects
development PostgreSQL ports 5432 and 5433 for its destructive database gate.

```bash
CYRENZA_TEST_DB_URL=postgresql+asyncpg://postgres:...@localhost:55432/cyrenza_test \
CYRENZA_TEST_REDIS_URL=redis://localhost:56379/15 \
uv run python scripts/run_ci.py --with-infra
```

Never point `CYRENZA_TEST_DB_URL` at `cyrenza_cre_enterprise`, a hosted
environment, a shared database, or a database containing work that must be
preserved. Vault, Weaviate, live provider, and browser suites have their own
markers and must be run only with the named test environment or credentials.

The pre-push hook runs the fast tier:

```bash
make ci-install-hooks
```

Bypassing the hook does not waive the merge gates.
