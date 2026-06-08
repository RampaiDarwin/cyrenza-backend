# Cyrenza — Honest Product & Codebase Audit (2026-06-08)

Method: 9 agents read the actual code paths (not CLAUDE.md, not docstrings — both
have been wrong repeatedly). One agent queried the live Postgres + Weaviate.
Every finding tagged [VERIFIED] (read from code/DB) or [INFERRED]. This document
is the source of truth; CLAUDE.md is aspirational and contradicted in places
noted below.

---

## THE ONE-PARAGRAPH TRUTH

Cyrenza is a **genuinely-engineered, substantially-real backend** — not vaporware,
not 160 reskins, not mostly dead code. The plumbing is often well-built (streaming,
RLS mechanism, crypto, the agents' domain expertise are all real). But its **entire
intelligence layer hangs off one dead/at-risk dependency** (OpenAI — embeddings have
no fallback, and every model tier was rewired to gpt-5.4), it sits behind a **fatal
cross-tenant authorization hole**, its **production deploy never runs migrations**,
and it is validated by a **test suite that mocks the two things that actually fail in
production** (the LLM and Postgres). The breadth is real; the depth was never proven.
Your long list of failures is not 15 broken systems — it is ~5 root causes wearing
many masks.

---

## THE 5 ROOT CAUSES (your whole symptom list collapses into these)

1. **Single-provider single-point-of-failure.** Every model tier (routing, intent,
   agents, all 35 reviewers) was rewired to OpenAI `gpt-5.4*` (registry.py:228-285),
   and embeddings are OpenAI-only with **no fallback** (rag/embeddings.py:45,85) and
   **not checked by the secret guard or /health**. One dead/invalid key silently kills
   routing (primary path), vault indexing, vault search, firm-knowledge, and memory —
   simultaneously, while dashboards stay green.

2. **A system designed for frontier models is being run on a dead or weak model.**
   With no key, every turn fails at the provider call. With a local 7B, tool-calling,
   the "## PROPOSED PLAN" contract, and citation markers all silently depend on
   frontier-grade reliability the model can't deliver. → "tools failing," "agents
   respond failing," "plan mode horrible."

3. **The test suite proves the code connects to itself, not that the product works.**
   ~1.4% of 4,472 tests touch real Postgres; 0 touch a real LLM in PR CI; the flagship
   "does Cyrenza work?" CMA test hands the model its own pre-typed answer
   (test_pipeline_beats.py:76-107). Schema is built with SQLite `create_all`, never
   your alembic migrations. → "passing tests, nothing works."

4. **Production deploy never applies migrations + no stale-connection handling.**
   No `alembic upgrade head` in Dockerfile/IaC/worker (app.py:107 gates it to dev
   only); no `pool_pre_ping`/`pool_recycle` (db.py:108). A column shipped without its
   migration reaching prod → every write touching it silently rolls back (caught →
   logged → user already saw the answer). → "information gets lost and wiped."

5. **Breadth-first, depth-never.** 160 agents, 31 routers, 12 connectors, MCP server,
   matters/learning/watchers subsystems — all built, almost none proven against the
   real stack. Some is pure paper (compliance features imported by zero prod code).

---

## CRITICAL: SECURITY (fix before a second tenant or any real data)

**[VERIFIED — product-ending] Cross-tenant account takeover.** Open signup mints
`role="admin"` (auth.py:162,213) → `require_platform_admin` accepts `role=="admin"`
(platform/_common.py:27) → `POST /v1/platform/impersonate` mints a valid JWT for ANY
user in ANY tenant (impersonate.py:78-104). So: sign up → you're admin → impersonate
any tenant → read/write all their data. RLS, walls, tenant binding all become
decoration because the attacker legitimately holds the victim's tenant context.
Untested. Same broken gate exposes all `/v1/platform/*` god-view endpoints
(every other tenant's customers, usage, audit logs, feature flags).

**[VERIFIED] Production hardening hinges on an exact string match.** `environment`
defaults to `"development"` (config.py:58). In dev, an unauthenticated request gets
`role=admin` via `X-Tenant-ID` header (middleware.py:53,487). The secret guard +
bypass-close only fire when `environment == "production"` exactly — `"staging"`,
`"prod"` typo, or unset = wide open with a **publicly-known default JWT secret**
(config.py:111).

**[VERIFIED] Real foundations, though:** RLS is genuine (parameterized `set_config`,
FORCE RLS, boot refuses on missing policy, real Postgres tests in CI); API-key bcrypt
+ Fernet envelope credential encryption are real; filename sanitization, SSRF
blocklist, ethical walls, purge-lock are wired into real paths. The crypto/isolation
*primitives* are stronger than CLAUDE.md claims. The *authorization layer* on top is a
stub the code's own comments admit is unfinished (operators.py:7-8).

**[VERIFIED] Other:** no logout / no access-token revocation (a leaked token is valid
its full hour; refresh valid 7 days); prompt_guard is non-blocking by design (7
regexes, decoration); upload content-validation is magic-byte-prefix only and passes
unknown/HTML types; rate-limiting fails open to per-process counters on Redis loss;
webhook SSRF has a DNS-rebinding TOCTOU gap.

**Verdict: NOT safe for real customer data.** The cyber foundations are solid; the
security (authz) is broken. Single-tenant scripted demo only.

---

## PER-AREA SCORECARD

### Auth / onboarding / sessions — ~70% there
[VERIFIED] Signup/login/refresh are real; bcrypt + signed JWT + a real Redis JTI
denylist with rotation + refresh tenant-mismatch defense. BUT: no logout endpoint;
access tokens unrevocable; "onboarding" is just a funnel-stats dashboard (no wizard);
email verification is decorative (set, never enforced, no verify endpoint);
signup/login endpoints have no HTTP-level tests (the tests re-implement the logic).

### DB / persistence / migrations / RLS — isolation real; persistence not trustworthy as deployed
[VERIFIED] RLS isolation: production-trustworthy (real CI tests). Persistence happy-path
is well-built (streaming commits before message_stop, idempotency keys, partial-content
safety net). BUT: prod runs no migrations (root cause #4); no pool_pre_ping → stale
Cloud SQL connections silently fail commits; `run_pipeline_sync` returns a fake
message_id + empty conversation_id (stream.py:3681) so non-streaming/MCP callers can't
find what they persisted; schema-parity test is table-level only (column drift uncaught);
migration head is 082, docs say 080.

### Redis / caching / boot — boots reliably; one real caching caveat
[VERIFIED] Boots fail-fast on the dangerous axes (Postgres/RLS/secrets/agent-count),
degrades sanely on Redis/Weaviate/providers. No business data is Redis-only — the
"caching wipes data" fear is unfounded for work product. BUT: refresh tokens are
Redis-only and fail closed, so an `allkeys-*` eviction force-logs-out every user (the
maxmemory check is advisory only); CORS `allow_credentials=True` with no prod guard;
worker/API isolation depends on Cloud Run config, not code (app_worker mounts all
routes); /health always returns 200 (probes may never restart on failure); a Redis
cache uses pickle (context.py:83).

### Routing + the 160 agents — real specialists in a generic uniform; routing is a single-key SPOF
[VERIFIED] Routing logic is sound IF the OpenAI key works. With embeddings dead, it
silently routes EVERY auto-routed message to the alphabetically-first agent
(`actuarial-modeling`) at confidence 0 (router.py:811-824) — this IS "routing fails"
+ "agents feel generic," same cause, silent. The 160 agents' domain system_prompts are
genuinely deep and distinct (NOT reskins — refutes that fear). BUT 150/160 carry a
byte-identical generic per-industry "voice opening" surfaced FIRST (prompt.py:189);
finance/insurance prompts are degraded by LLM-generated "framework framework" filler
(1,408× in one file); tool lists barely differ (only the domain-native tool varies).
The expertise is real; the packaging makes them sound interchangeable. (Note:
`_router_llm.py` named in CLAUDE.md doesn't exist.)

### Pipeline / tools / streaming / plan mode — well-built plumbing, wrong substrate
[VERIFIED] Tool-error degradation is excellent (3-strike circuit breaker, malformed-JSON
retry, fails open). Streaming/SSE accumulator is production-grade (the best part — real
resume, fails open). BUT: `run_pipeline` is a single 3,100-line function with ~40 live
vars (maintenance hazard); the intent classifier fails OPEN, silently disabling the
tool-gating safety nets ("agent talked instead of acting"); plan mode is 6 hand-tuned
regexes on free text whose entire changelog is over-trigger bug-patches ("7
proceed-clicks for one MSA," "re-planned after the user typed Proceed") — structurally
fragile; on a weak model that doesn't emit the exact heading, the read-only tool clamp
makes the agent unable to deliver.

### Workflows / memory / continuity / context — mostly real; symptoms are upstream
[VERIFIED] Workflows DO run — default `stream=True` returns 202 + a detached background
task writing to Redis; invisible if the FE doesn't reattach (likely "workflows not
running"); also stuck-"queued" if the session factory is None. Continuity is genuinely
implemented (agent lock + 200-msg history + tool-pair reconstruction + persistence) —
the "broken" feel is dead provider calls + empty cross-conversation memory. Memory
recall has a working keyword fallback, but the WRITE path is 100% LLM-gated
(store.py:460) → dead keys = empty store = nothing to recall ("no sign of memory").
Context compilation is sound and degrades with user-visible banners. TWO real bugs:
context cache key omits conversation_id + agent_id → cross-conversation context bleed
within 30s (context.py:1725); zero-fragment budget cliff on heavy prompts. The
**learning loop never closes** — candidates written `status='candidate'`, loader reads
only `status='live'`, no auto-promotion (overrides.py:41) → "agents learn your firm"
structurally cannot happen unattended.

### Vault / RAG / ingestion — wiring is complete; the risk is silent total failure
[VERIFIED via live probe] The upload→store→chunk→embed→index→search chain exists
end-to-end and the infra is UP, but the live DB is EMPTY (0 vault_files, 0
conversations) — nothing has ever been run through this environment. So "uploads don't
index" is likely stale / FE-never-reached-backend / a prior fixed bug — re-test one
upload and read `pending_ingestions.status`. The real risk: the embeddings SPOF (root
cause #1) silently kills indexing + search + firm-knowledge + memory together with no
ops signal; and there is no periodic re-drainer for stuck "retrying" ingestions (only
runs once at startup; the docstring's "next-tick pickup" doesn't exist).

### Tests + bloat
[VERIFIED] ~15-25% genuinely proven (pure functions, renderers, model validation);
~75-85% wired-but-mocked. Confirmed pure-paper (imported by zero prod code, only their
tests): `jurisdiction_retention.py` (468 LOC) + `region_routing.py` (313 LOC) —
sold in CLAUDE.md as live GDPR/sovereignty controls. Liability if shown to a prospect.
31 routers (docs say 25); a 2,056-LOC `routers/platform/` package + 4,300-LOC
`matters/` subsystem undocumented in the architecture.

---

## WHAT'S GENUINELY RIGHT (you asked)

- RLS isolation mechanism — real, parameterized, CI-tested against real Postgres.
- Crypto — bcrypt API keys, Fernet envelope credential encryption, KMS option.
- Streaming / SSE accumulator — production-grade, fails open, real resume.
- The 160 agents' domain expertise — deep, distinct, credible (not reskins).
- Context compilation — sound, graceful degradation with user-visible banners.
- Tool-error handling — circuit breakers, retries, never crashes the turn.
- Filename sanitization, SSRF blocklist, walls, purge-lock — real and wired.
- Architecture — clean enough that swapping providers took 3 files.

It is NOT garbage. It is real, unproven, and dependency-starved.

---

## WHERE YOU ARE IN THE BUILD

**Feature-complete on paper; pre-alpha in reality.** ~70% of the *building* done,
~5% of the *proving* done — and proving is what makes it a product. You do not have a
single verified end-to-end path against real infrastructure.

On users vs investors: users is correctly a hell-no. Even an investor demo is only safe
as a **single-tenant, scripted happy-path on a flow you've actually made run** — which
today does not exist, and which the impersonation hole makes unsafe with any real data.

---

## WHAT REMAINS — the disciplined path (stop building breadth)

1. **Fix the fatal authz hole first.** Separate platform-operator identity from tenant
   `role`; stop minting `role=admin` on open signup; make the prod gate fail-closed for
   any non-"development" environment. Nothing else matters until this is done.
2. **Remove the single points of failure.** Add an embeddings fallback (or local
   embeddings — free, like the Ollama LLM wire) + an embeddings probe in /health; add
   `alembic upgrade head` to the prod deploy + column-level schema-parity test; add
   `pool_pre_ping`.
3. **Prove ONE vertical slice against real infra, watched:** signup → login → upload a
   file that actually indexes → ask one agent → get one cited answer → produce one
   artifact → it persists → log out → log back in → it's still there. Real Postgres +
   Redis + Weaviate + a real (or local) LLM + embeddings.
4. **Make the tests real:** one nightly real-LLM + real-Postgres (migrated, not
   create_all) e2e test of that slice, allowed to fail loudly. Stop trusting green CI.
5. **Then, and only then,** widen: the agent voice layer (cheap, high-leverage —
   rewrite the 150 generic openings, de-salad finance prompts), close the learning loop,
   the rest of the breadth.

The single highest-leverage truth: most of your symptoms are ONE missing capability
(a working provider + embeddings) and ONE missing discipline (proving the real path),
not 15 broken systems. The code is more real than it feels; it has just never been run
under the conditions that matter.
