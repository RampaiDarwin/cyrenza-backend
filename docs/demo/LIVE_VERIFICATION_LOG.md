# Live Verification Log — the naked-system evidence register

Every load-bearing claim, with the live evidence that makes it true —
or the honest blocker that keeps it pending. Started 2026-06-12 as the
live-evidence campaign companion to `docs/CYRENZA_HONEST_AUDIT.md`
(the 2026-06-08 code-level audit this register answers). A claim moves
to VERIFIED only on observed behavior against the running stack —
never on code reading alone.

| # | Claim | Verdict | Evidence |
|---|---|---|---|
| 1 | Signups / logins / re-login continuity | **VERIFIED live** | 10+ fresh tenants created by harnesses 2026-06-12; slice2 walk asserts re-login + conversation continuity |
| 2 | Tenant isolation (RLS) | **VERIFIED live + CI** | FORCE RLS blocked owner-credential psql queries until tenant context set (observed 2026-06-12); `@pytest.mark.real_db` CI suite |
| 3 | Cross-tenant takeover chain closed | **VERIFIED** | Operator email allowlist, fail-closed; `tests/test_platform_authz.py` 10/10; verified post-remediation 2026-06-12 (commit bc35ed3 log) |
| 4 | Deployed-env secret guard | **VERIFIED + fixed** | bc35ed3 — staging/pilot/unset environments now refuse weak JWT secrets; was production-string-only |
| 5 | Context cache isolation | **VERIFIED + fixed** | bc35ed3 — conversation_id + agent_id in the cache key (bleed regression tests); pickle → JSON in Redis |
| 6 | SSE streaming protocol end-to-end | **VERIFIED live** | 2026-06-12 streamed turns: `message_start → content_block_start(text) → N×text_delta → content_block_stop → message_delta → message_stop` + ping keepalive + agent_routed + conversation_title; streamed cleanly WITH embeddings down (degradation path proven) |
| 7 | Mid-stream resume (SSE accumulator) | **VERIFIED live** | 2026-06-12: second client attached via `GET /v1/chat/completions/{stream_id}/resume` mid-stream — replayed all 42 events and completed to message_stop |
| 8 | Tool-use blocks in a streamed turn | **VERIFIED live** | 2026-06-14: vault-grounded streamed turn emitted `content_block_start` type `tool_use` mid-stream for `vault_search` + `vault_fetch_file` (the 9-event protocol carries tool calls, not just text). `scripts/verify_tooluse_stream.py` |
| 9 | Agentic RAG → cited artifact | **VERIFIED live** | Six grounded bakes 2026-06-11/12; agent-chosen vault tool loops; citations resolve against Weaviate via gates; PROOF_REGISTER.md (5 exemplars) |
| 10 | Resolution gates kill fabricated citations | **VERIFIED live, twice** | adf75ee — `chunk_not_found` + `firm_artifact_not_found` both live-fired during the bake campaign; review_status flipped to failed; agent voluntarily re-baked clean |
| 11 | Document indexing end-to-end on local embeddings | **VERIFIED live** | 2026-06-12: full onboarding run green on Ollama nomic-embed-text (6 docs indexed + 35s vault-grounded retrieval) after the gemini->ollama flip; reconciler re-drain (43720be, 7 tests) covers future provider outages |
| 12 | Learning loop compounds unattended | **VERIFIED by test; live proof pending** | 43720be — strong candidates (confidence ≥ 0.8 ≈ 17+ edits) auto-promote with audit trail; weak signals queue for humans. Live proof needs accumulated real edits |
| 13 | Domain tools (CapIQ/Westlaw/CoStar) honest | **VERIFIED by inspection** | Real HTTP integrations behind per-tenant credentials; unlicensed path returns empty + use-web_search hint — no fake data, no fabricated markers. Paid path untestable without licenses |
| 14 | Firm-knowledge compounding (memo 2 cites memo 1) | **MECHANISM VERIFIED live; clean end-to-end run blocked on synthesis model** | 2026-06-13: ingest pipeline fixed (0ce059c — was structurally dead under RLS) + drained 37 rows; a live run then showed memo 2 RETRIEVE and CITE memo 1's real artifact (`firm-prov rows=2`) — the moat machinery fires end to end. Two blockers found + fixed: FIRM marker now ships ready-to-paste (8279f45, was UUID-transcription), and the firm queue now drains. Remaining: a fully gate-clean two-memo run needs the synthesis model to produce two consecutive clean memos; DeepSeek-V4-Pro fabricates chunk ids under the 30%-coverage gate + lands sections under word floors (audit root cause #2 — frontier-designed system on a weak model). Unblocks when synthesis points at Claude via Bedrock (AWS credits) |
| 19 | Context selection quality (provable) | **VERIFIED by harness** | 2026-06-13: `cyrenza/eval/context_eval.py` (pillar 8) scores context assembly on real CRE scenarios — sacred coverage, grounding precision, authority ordering, budget fit, wall-leak. 4/4 scenarios pass at 0.92; gate at `tests/test_context_eval.py` incl. 3 tests proving the harness catches dropped-sacred / wall-leak / moat-crowded-out. Wall-leak probe documents the pillar-7 gap honestly (packer doesn't filter walls yet) |
| 18 | PROV chunk-citation robustness | **VERIFIED — already correct** | Both vault tools (`vault_fetch_chunks` via chunk_select, `vault_search` via hybrid_search) already ship ready-to-paste `citation_marker` per chunk (2026-06-11). Fabricated chunk ids under load are model-quality variance the resolution gate catches — not a missing-marker bug |
| 15 | Memory write + recall in a live turn | **VERIFIED live** | 2026-06-14: `store_memory` -> embed -> Postgres, then `recall_memories` surfaced the target preference via a SEMANTICALLY-different query (embedding path, not substring), alongside other real firm memories. `scripts/verify_memory_live.py`. (Agent's DECISION to call `remember` is LLM-gated + separate.) |
| 16 | Workflow run end-to-end | **VERIFIED live** | 2026-06-14: ran shipped CRE catalog procedure `commercial_real_estate.underwriting.draft-rent-roll-summary` via `POST /workflows/{id}/run` (sync) -> 200, status `completed`, conversation + output message persisted, run_count 0->1. Caught + fixed a real bug first (777bc89): catalog-row counter bump 500'd under RLS after a successful pipeline — sync path returned 500, default streaming path silently stuck runs at 'running'. `scripts/verify_workflow_run.py` |
| 17 | Streamed FE walk (Next.js UI) | **PENDING** | API-level streaming verified (#6/#7); the UI consume + resume path needs the frontend running |

Known-red, ledgered, not hidden: `test_learning_loop_e2e` produces zero
candidates on a clean tree (upstream clustering fixture, pre-existing);
`test_routing_quality` fails ~275/285 locally (keyword-fallback routing
graded against embedding-calibrated ground truth — needs an embeddings
fixture or an explicit skip gate); the agent-audit gate is skipped
pending a v3-schema auditor redesign; no logout/access-token
revocation; upload validation is magic-byte-prefix only.
