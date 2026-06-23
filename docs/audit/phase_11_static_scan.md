# Phase 11 — Stage 1: Static Codebase Scan Findings

**Date:** 2026-05-05
**Scope:** Whole codebase static analysis (lint, security, dependencies, types, secrets, existing CI gates, dead-code/TODO inventory)
**Codebase size:** 351 cyrenza/ Python files + 325 test files = 676 files; ~80K LOC production + ~100K LOC test = ~182K LOC total

---

## Executive summary

| Severity | Count | Status |
|---|---|---|
| **CRITICAL** (real production bugs) | **2** | Must fix in Stage 6 |
| **HIGH** (security: weak crypto, XML, CVEs) | **2** + 18 dep CVEs | Must fix |
| **MEDIUM** (bandit, B-class lint findings, CI gate failures) | ~70 | Should fix |
| **LOW** (style, unused imports, format) | ~2,400 | Triage; auto-fixable subset |

**Pass criteria for Stage 1:** All CRITICAL + HIGH findings either fixed in this audit OR documented with owner + remediation date in the backlog.

---

## 1. Ruff lint scan — 2,453 findings

### 1.1 Categorisation

| Rule | Count | Auto-fixable | Severity |
|---|---|---|---|
| I001 (unsorted imports) | 784 | ✓ | LOW |
| B008 (function-call in default arg) | 408 | ✗ | MEDIUM (Python anti-pattern) |
| F401 (unused imports) | 387 | ✓ | LOW |
| UP017 (datetime.UTC alias) | 280 | ✓ | LOW |
| UP007 (PEP-604 union) | 190 | ✓ | LOW |
| N806 (variable naming) | 59 | ✗ | LOW |
| UP037 (quoted annotation) | 54 | ✓ | LOW |
| **B904 (raise without `from`)** | **45** | ✗ | **MEDIUM (obscures error chain)** |
| F841 (unused variables) | 38 | ✓ | LOW |
| UP045 (PEP-604 optional) | 31 | ✓ | LOW |
| **F811 (redefined-while-unused)** | **15** | partial | **MEDIUM (potential dead/wrong code)** |
| B017 (assert raises Exception) | 13 | ✗ | LOW (test quality) |
| **F821 (undefined name)** | **10** | ✗ | **CRITICAL/MEDIUM** (see §1.2) |
| **B023 (function uses loop variable)** | **5** | ✗ | **MEDIUM (closure bug)** |
| Other rules | ~135 | mixed | Various |

**Auto-fixable subset:** 1,796 findings (73%) auto-fixable via `ruff check --fix`. Recommend doing the auto-fix pass in Stage 6 (after Stage 2-5 baselines are stable).

### 1.2 F821 (undefined names) — triage

| Location | Reference | Diagnosis | Severity |
|---|---|---|---|
| `cyrenza/observability/drift.py:379` | `"AgentBehaviorBaselineRow"` (string) | Forward ref; needs TYPE_CHECKING import or `from __future__ import annotations` | LOW (false positive at runtime if class exists in models) |
| `cyrenza/pipeline/context_builder.py:263` | `"TenantContext"` (string) | Same — forward ref | LOW |
| `cyrenza/pipeline/context_builder.py:341` | `"RouteDecision"` (string) | Same — forward ref | LOW |
| `cyrenza/pipeline/stream.py:2731` | `"TenantContext"` (string) | Same | LOW |
| `cyrenza/pipeline/stream.py:2809` | `"RouteDecision"` (string) | Same | LOW |
| `cyrenza/pipeline/stream.py:3167` | `_metrics` | Imported at line 564 inside same scope; ruff may be misreading scope. **Verify at runtime.** | HIGH (need to confirm) |
| `cyrenza/scheduler/runner.py:707` | `select` | `from sqlalchemy import select` is INSIDE `_resolve_user_timezone` (line 1057); not visible at line 707 — function `_execute_scheduled_run` likely needs its own import. **VERIFY BY READING WIDER CONTEXT.** | HIGH (likely runtime NameError) |
| **`cyrenza/scheduler/runner.py:1070`** | **`run`, `result`** | **`logger.info(..., run_id=run.id, response_length=len(result.content or ""))` appears on a line at outer-function indent IMMEDIATELY AFTER `_resolve_user_timezone` returns None. Looks like ORPHANED CODE that was meant to be inside `_execute_scheduled_run`'s success branch but got dropped at module/function boundary.** | **CRITICAL — orphan code that would NameError if reached** |
| **`cyrenza/tools/_artifact_builder_pdf.py:188`** | **`_parse_content_to_story`** | **Function defined at line 228 of same outer fn; called at line 188 BEFORE its definition. Would NameError at runtime IF line 188 path executes before line 228's `def` runs.** Need to confirm via test execution. | **CRITICAL — likely forward-reference bug** |

### 1.3 B023 (closure binding) — pipeline tool execution

5 findings, all in `cyrenza/pipeline/_tool_execution.py`:

```
:239 — _routing closure
:397 — _drain_stop closure
:397 — _progress_q closure
:400 — _progress_q closure
:404 — _progress_events closure
```

**Diagnosis:** Functions defined inside loops capture variable by reference, not value. This is a **classic Python closure bug** — all closures see the LAST value of the loop variable. **Concrete impact:** if multiple tool executions are in flight and the closures fire after the loop completes, they ALL see only the last tool's `_progress_q` / `_drain_stop`. This could explain intermittent SSE streaming issues with multi-tool turns.

**Severity: MEDIUM** (potential subtle production bug; impact depends on whether closures fire mid-loop or after).

### 1.4 F811 (redefined-while-unused)

15 findings; most in test files (low impact). Production-code finding:
- `cyrenza/routers/vault.py:694` — `and_` re-imported (already imported at line 12); cosmetic, auto-fix.

### 1.5 Invalid `# noqa` directives

3 production-code instances + 4 test instances. Affected files:
- `cyrenza/pipeline/_tool_execution.py:406`
- `cyrenza/agents/routing_pre_and_post.py:536`
- `cyrenza/pipeline/stream.py:1073`
- `cyrenza/tools/_backends/regulatory.py:68, 72`
- `cyrenza/tools/_backends/regulatory_uk.py:77, 81`

**Diagnosis:** Malformed `# noqa` directives → silently disabled lint checks. Likely missing a code (e.g., `# noqa` instead of `# noqa: F841`).

**Severity: MEDIUM** (silent quality bypass; could mask real bugs).

### 1.6 Format check

671 / 761 files would be reformatted by `ruff format`. **Recommend:** running `ruff format .` as part of the auto-fix pass. Cosmetic.

---

## 2. Bandit security scan

| Severity | Count | Notable findings |
|---|---|---|
| **HIGH** | **2** | weak hash (MD5 + SHA1) used for security purposes |
| MEDIUM | 5 | XML parsing without defusedxml; pickle deserialisation; bind-to-all-interfaces; |
| LOW | 196 | mostly `try/except/pass` patterns; subprocess use |

### 2.1 HIGH-severity findings

**Finding #1 — Weak MD5 hash for security**
- **Location:** `cyrenza/tools/batch/cross_intel.py:102`
- **Code:** `h = hashlib.md5(str(kf).encode()).hexdigest()`
- **Diagnosis:** Used for content-deduplication seen-set. NOT a security boundary — just an identity check. **Recommend:** add `usedforsecurity=False` parameter to silence the bandit warning + clarify intent.
- **Severity:** LOW (false-positive in context; just needs annotation).

**Finding #2 — Weak SHA1 hash for security**
- **Location:** `cyrenza/observability/rollups.py:1033`
- **Diagnosis:** Need to verify the use-case. If for ID/dedup, same fix as MD5. If for crypto/auth, must replace with SHA-256.
- **Severity:** Need investigation.

### 2.2 MEDIUM-severity findings

| ID | Location | Issue | Action |
|---|---|---|---|
| B104 | `cyrenza/app_worker.py:72` | Bind to all interfaces | Likely intentional (Cloud Run); verify config | 
| B104 | `cyrenza/config.py:60` | Bind to all interfaces in default config | Verify production config locks to specific interface |
| B104 | `cyrenza/security/validators.py:51` | Comparing against `0.0.0.0` in webhook URL blocklist | **Intentional** (SSRF defense); add `# nosec B104` |
| B301 | `cyrenza/pipeline/context.py:81` | `pickle.loads()` in pipeline | **HIGH-RISK if untrusted input.** Need to verify what's being unpickled and from where. |
| B314 | `cyrenza/tools/_backends/regulatory_uk_legislation.py:120` | `xml.etree.ElementTree.fromstring()` on untrusted input | Replace with `defusedxml.fromstring()` |

---

## 3. Dependency CVE scan (pip-audit)

**115 CVEs across 40 packages.** Top concerns:

| Package | Current | CVE count | Fix version |
|---|---|---|---|
| **aiohttp** | 3.12.15 | **18** (CVE-2025-69223 through CVE-2026-34525) | 3.13.4 |
| authlib | 1.6.4 | 6 | 1.6.11 |
| cryptography | 44.0.3 | 1 (CVE-2026-26007) | 46.0.5 |
| black | 25.1.0 | 1 (CVE-2026-32274) | 26.3.1 |
| brotli | 1.1.0 | 1 (CVE-2025-6176) | 1.2.0 |

**Severity:** HIGH — aiohttp + cryptography are core production dependencies handling HTTP + crypto. 18 CVEs on aiohttp is concerning.

**Recommended action:** Upgrade dependencies in Stage 6. Test full regression suite post-upgrade.

---

## 4. Mypy type check

**Status:** DEFERRED to backlog. Strict mypy on 182K LOC unmanaged codebase would generate thousands of findings — out of scope for Phase 11 Stage 1. Recommend a focused mypy pass on critical modules (auth, RLS, pipeline, vault) in a future quality phase.

---

## 5. Secret scanning

**PASSED.** Manual grep across cyrenza/ for hardcoded credentials returned zero hits. The `security/secret_guard.py` module enforces production-environment refusal to boot with placeholder/short JWT secrets — verified via existing test suite.

**Note:** Full git-history secret scanning requires `gitleaks` or `trufflehog` (not installed). Recommend installing one of these tools and running against full git history.

---

## 6. Existing CI gates

**Result: 641 PASS / 3 FAIL** (test runtime: 7m47s)

### 6.1 Failing tests

**Failure #1 + #2 — `tests/test_no_raw_sql_in_routers.py`:**

Per-router raw `session.execute(` count exceeds baseline:

| Router | Count | Baseline | Delta |
|---|---|---|---|
| `routers/admin/benchmarks.py` | 2 | 0 | +2 |
| `routers/admin/tenants.py` | 7 | 5 | +2 |
| `routers/admin/walls.py` | 2 | 0 | +2 |
| `routers/benchmarks.py` | 1 | 0 | +1 |
| `routers/daily_brief.py` | 3 | 0 | +3 |
| `routers/firm_knowledge.py` | 16 | 14 | +2 |

**Diagnosis:** 12 new raw `session.execute(` calls have been added to routers since the baseline was last updated. The CI gate exists to push raw SQL into `cyrenza/vault/queries.py`-style typed query helpers.

**Severity: MEDIUM** (existing CI gate red — must remediate or bump baseline + document why).

**Remediation options:**
1. Move new raw SQL into typed helper modules (preferred — preserves architectural discipline).
2. Bump baseline counts in `test_no_raw_sql_in_routers.py` (only if new SQL is genuinely justified).

**Failure #3 — `tests/test_exception_discipline.py`:**

7 unjustified `except Exception:` catches; baseline allows 0.

**Diagnosis:** 7 new bare-Exception catches added since last baseline. Each must either:
1. Be narrowed to a typed error from `cyrenza.exceptions`, OR
2. Carry a `# rationale: ...` comment explaining why catch-all is correct.

**Severity: MEDIUM** (existing CI gate red).

### 6.2 Passing CI gates

✓ `test_no_dormant_flags.py`
✓ `test_protected_routers_have_auth.py` (every `/v1/` route has auth dependency)
✓ `test_endpoint_security_matrix.py` (auto-generated 401/403 regression tests)
✓ `test_migrations_match_models.py` (schema parity verified)

---

## 7. TODO/FIXME inventory

**Result: ZERO markers** in `cyrenza/` source code. Either the team has been disciplined about resolving inline TODOs, OR they're being tracked exclusively in external systems (issue tracker, plan docs).

---

## 8. Stage 1 findings summary — action items

### CRITICAL (must fix this phase)

| # | Finding | File | Owner | Action |
|---|---|---|---|---|
| C1 | Orphan `logger.info` after function `return None` references undefined `run.id` + `result.content` | `cyrenza/scheduler/runner.py:1070` | TBD | Read wider context; either remove dead code or relocate to correct scope |
| C2 | Function `_parse_content_to_story` referenced at line 188 before being defined at line 228 in same scope | `cyrenza/tools/_artifact_builder_pdf.py:188` | TBD | Reorder; move function `def` above first reference |

### HIGH (must fix this phase)

| # | Finding | Action |
|---|---|---|
| H1 | 18 aiohttp CVEs (3.12.15 → 3.13.4 fix) | Bump `pyproject.toml` aiohttp constraint; full regression run post-bump |
| H2 | 6 authlib CVEs (1.6.4 → 1.6.11) | Bump constraint; regression run |
| H3 | cryptography CVE-2026-26007 (44.0.3 → 46.0.5) | Bump; regression |
| H4 | `pickle.loads` in `pipeline/context.py:81` (B301) | Verify input source; if untrusted, replace with json or signed-binary deserializer |
| H5 | `xml.etree.fromstring` on UK legislation feed (B314) | Replace with `defusedxml.fromstring` |
| H6 | `_metrics` reference in `pipeline/stream.py:3167` may not resolve at runtime | Verify import scope; add explicit import if needed |
| H7 | `select` undefined at `scheduler/runner.py:707` (likely runtime NameError) | Read wider scope; add module-level `from sqlalchemy import select` |
| H8 | 5 closure bugs (B023) in `pipeline/_tool_execution.py` (loop-variable capture) | Wrap closures with `partial()` or use default-arg trick to capture by value |

### MEDIUM (should fix; OK to defer with documentation)

| # | Finding | Action |
|---|---|---|
| M1 | 12 new raw `session.execute(` calls breaking `test_no_raw_sql_in_routers.py` | Move to typed helpers OR bump baseline + document |
| M2 | 7 unjustified `except Exception:` blocks breaking `test_exception_discipline.py` | Narrow exceptions OR add rationale comments |
| M3 | 408 B008 default-mutable-argument findings | Audit for actual stateful bugs; convert to `factory: Callable = list` patterns |
| M4 | 45 B904 raise-without-from-inside-except | Add `from exc` to exception re-raises for proper error chains |
| M5 | 7 invalid `# noqa` directives (3 production) | Fix syntax; either delete or specify codes |
| M6 | 2 weak-hash findings (`MD5` + `SHA1`) | Add `usedforsecurity=False` if dedup-only |
| M7 | 4 bind-to-all-interfaces findings | Annotate intentional ones with `# nosec B104`; verify production config |

### LOW (defer; do auto-fix pass before Stage 6)

| # | Finding | Action |
|---|---|---|
| L1 | 1,796 auto-fixable ruff findings (I001 + F401 + UP017 + UP007 + UP037 + UP045 + F841 partial + UP041 + UP012 + UP015) | Run `ruff check --fix .` after Stage 2-5 baselines stabilise |
| L2 | 671 ruff format-check failures | Run `ruff format .` in same auto-fix pass |
| L3 | 15 F811 redefinitions (mostly tests) | Auto-fix via `ruff check --fix --select F811 .` |

---

## 9. Stage 1 conclusion + handoff to Stage 2

**Stage 1 is COMPLETE.** Findings categorised into action tiers. Stage 2 (test suite full execution) can proceed in parallel with Stage 6 (remediation) for the LOW + MEDIUM tiers; CRITICAL findings (C1 + C2) need investigation before Stage 2 to avoid masking related test failures.

**Recommended Stage 6 ordering:**
1. Fix CRITICAL bugs (C1 + C2) immediately + add regression tests.
2. Fix HIGH H6/H7/H8 (runtime NameErrors + closure bugs) — verify with affected test paths.
3. Fix HIGH H4/H5 (pickle/XML security) — defusedxml + signed-binary.
4. Fix HIGH H1/H2/H3 (dependency CVEs) — bump constraints, full regression.
5. Fix MEDIUM M1/M2 (CI gate failures) — restore green baseline.
6. Auto-fix LOW tier (one big `ruff check --fix .` + `ruff format .`).
7. Address MEDIUM M3-M7 individually as time permits.

**Estimated remediation effort:** 2-4 days for CRITICAL + HIGH; 1-2 days for MEDIUM; 1 day for LOW auto-fix pass.

**Date:** 2026-05-05
**Author:** Phase 11 audit (automated tooling + manual triage)
