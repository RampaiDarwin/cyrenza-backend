# Cyrenza Product Audit — keep / shrink / cut / rebuild

Date: 2026-06-07. Method: 5 parallel deep audits (synthesis+reviewers, memory+knowledge,
learning+intelligence, pipeline+routing+proactive, frontend), each reading the actual code.

## The one finding

> **Cyrenza was built like an engineering showcase — maximize impressive subsystems —
> instead of a professional product — maximize work-product quality + the feeling of a
> brilliant colleague.** Most of the "intelligence" machinery is wired and structurally
> correct but terminates in an admin dashboard or an approval queue nobody is clicking,
> learning from traffic that doesn't exist yet. Meanwhile the fundamentals — the right
> named document, knowing the firm, working, feeling human — were neglected. Every symptom
> the founder felt is this one root.

The good news: the moat pieces are real and worth protecting — provenance/citations,
the deterministic quality gate, the firm-knowledge corpus + ingest loop, RLS, the
connector framework, the document-engine we just built, and a clean information
architecture on the FE. The work is **subtraction + finishing the fundamentals**, not a
rebuild.

---

## Prioritized action list

### P0 — the fundamentals + the leaks the user feels (do first)

1. **Author `document_dna` + `required_inputs` for the top ~40 named documents.** Only
   4 of 299 specs have a blueprint (the SEC forms we just added); the other 295 inject
   empty blocks → generic prose. This is *the* root cause of "Form 10-K → generic memo,"
   and the infra is already wired. Pure authoring. (Phase 3) — **backend, M, low risk.**
2. **Strip the QA console off the deliverable** (`artifact-download-card.tsx`). Remove
   Conviction/Specificity/quality badges, the reviewer agent_id ("Reviewed by
   reviewer_finance_credit"), retry count, and the verbose "Review failed — N issues"
   list. A clean artifact ships **silently**; only a genuine blocking issue earns one
   quiet, human-worded pill. This is the loudest "built as an eval harness" tell. — **FE, M.**
3. **Stop showing memory as a panel** (`memory-spine-panel.tsx`). Delete the per-message
   "Memory used — 4 firm · 1 profile · 2 lessons" layer-accounting card (complaint #1).
   Memory should live in the prose + inline `[FIRM:…]` citations (the prompt already asks
   the model to weave it in). — **FE, S.**
4. **Render every document through the modern viewer** (`DocPanel` → `DocumentRenderer`).
   Kill DocPanel's dated inline markdown-as-document path ("old old old"); route all
   paths through the existing paper-on-canvas renderer. — **FE, M–L.**
5. **Decouple Plan Mode from routing confidence** (`plan_mode.py`). Low routing confidence
   alone currently fires a clarify-and-plan turn on ordinary requests (the friction the
   founder hit). Require ≥2 files OR a genuinely long brief. — **backend, S, low risk.**
6. **Fix the routing gate, not the router.** Let a confident filename hint (10-K → finance)
   short-circuit before the LLM tiebreak; lower the hint's `min_base_score`; stop emitting
   `routing_ambiguous` to the user on fallback. Kills "10-K → legal at 0.438, ambiguous." — **backend, M.**

### P1 — shrink the theater (reduce latency + surface area)

7. **Reviewer rethink (construction over correction).** Demote the LLM editorial reviewer
   to a surgical, high-stakes second opinion framed as improvement; keep the deterministic
   gates (quality, provenance, integrity) + conviction-promotion (those bite). Collapse
   the **35-reviewer YAML fleet → ~9** (generic + 8 vertical). Delete `specificity_score`
   (computed, never consumed) and the reviewer shadow-diff (dormant, burns $). Kill the
   default "FAILED" banner. — **backend, M.**
8. **Fix the tier maps.** 3 of 7 pin-keys aren't real artifact types, so 295/299 types
   (incl. most of finance) synthesize *and* review at Sonnet. Pin synthesis to expert
   (quality-first; we're pre-partner-quality, stop cost-optimizing) or drive tiering off a
   real `stakes` field. — **backend, S.**
9. **Collapse the 5 discipline gates → 2–3.** Merge announce-without-tool + past-tense
   (same failure family, overlaps the chat reviewer); keep thinking-visible,
   production-gate, denial-verification. Fix the `stream.py:3268` assert that only bounds
   1 of 5. Biggest latency lever after the artifact pipeline. — **backend, M.**
10. **Unify the double memory recall** into one agent-scoped, matter-scoped call rendered
    under one heading. Today every turn recalls memories twice and ignores agent + matter
    scope on the prompt path. — **backend, M.**
11. **Delete the dead FE transparency components** (`context-panel`, `pipeline-stepper`,
    `plan-steps-visualization`, `search-progress-panel`, `summary-progress-indicator`,
    `provenance-details-panel`, `reasoning-panel`) + 2 dead Layout stub branches; drop
    tokens + raw model id from `message-footer`; cut the cost/cycles/errors KpiGrid from
    `ConversationInspector`. — **FE, S.**

### P2 — cut the dead weight (low risk, big surface-area win)

12. **Cut the `llm/routing/` package** — an abandoned half-migration running dark next to
    the real `resolve_model` path, with 3 default-on config flags whose docstrings *lie*
    about being wired + a probe tick burning tokens for a dead consumer. ~11 files + ~7
    tests. — **backend, M, low risk.**
13. **Cut the competitive-benchmark harness** (`competitive_eval.py`,
    `cyrenza_quality_metrics.py`, `head_to_head.py`, both benchmark routers,
    `competitive_baselines/`) — never run by any automated path; the public marketing
    endpoint returns empty data. Keep the manual CLI if sales needs numbers. ~1,500 lines. — **backend, M.**
14. **Cut the dormant proactive cruft**: the disabled `scheduler/daily_brief.py` sweep
    (replaced by `brief_events.py`), `market_data.py`'s empty `FEED_REGISTRY`, the orphan
    `_retry_decision.pyc`. Fix `topic_change`'s broken change-ratio gate (over-fires).
    Default `deadline_extraction` ON for consenting tenants (the one great proactive
    surface, dark by default). — **backend, S each.**
15. **Shrink `observability/rollups.py` (1,084 lines) + `drift.py` (779)** — keep
    failure-rate/cost gauges; cut 2σ drift alerts that page no one. Defer the learning-loop
    ML (`refinement`, `prompt_refiner`, `shadow_tester`, `effectiveness`, routing-tuner
    proposer) until real edit volume exists — keep the cheap `overrides` + `lesson_distiller`
    + `edit_clustering` read spine. — **backend, M.**
16. **Wire or cut `firm_knowledge_corpus_search`** — fully built, tested, but in 0/160
    agent YAMLs (unreachable); the denial gate even references it. — **backend, S.**

---

## Per-cluster verdicts (summary)

**Synthesis & reviewers** — KEEP: quality gate, provenance registry, integrity gate,
document-DNA infra (starved of data), conviction-promotion, synthesizer, engine. SHRINK:
editorial reviewer, 35→9 reviewer fleet. CUT: specificity_score (dead), shadow-diff
(dormant), dead chat-reviewer retry constants. FIX: tier maps (3/7 keys fake).

**Memory & knowledge** — Grounding is REAL now (R4 fixed); both memory blocks reach the
prompt; `firm_knowledge_check` is correctly silent. SHRINK: double recall → one scoped
call; M3.4 manifest → on-demand. CUT/WIRE: `firm_knowledge_corpus_search` (unreachable).
KEEP: retrieval, ingest loop, correction detector, consolidation, profile, POV synthesis.

**Learning & intelligence** — CUT: `llm/routing/` package (dead half-migration), competitive
benchmarks (never run, empty public endpoint). SHRINK: rollups + drift, the learning-loop
ML around an empty edit loop. KEEP: `overrides`/`lesson_distiller`/`edit_clustering` read
spine, per-tenant routing-threshold read, weekly eval suite (make regressions visible).

**Pipeline, routing & proactive** — KEEP: intent classifier (fast-path), router skeleton,
citation streaming, tool_circuit, tool_routing. SHRINK: 5 discipline gates → 2–3, Plan
Mode (decouple from routing confidence). REBUILD: routing gate (filename short-circuit, no
user-facing "ambiguous"). CUT: `_retry_decision.pyc`, `market_data` empty registry,
`daily_brief` sweep. FIX: topic_change ratio gate; harden circuit-breaker all-open path.

**Frontend** — Further along than feared (clean IA, Firm Knowledge rebuilt colleague-first,
modern DocumentRenderer exists). KEEP: IA/sidebar, working-log/thinking collapse,
CitationPanel, FirmKnowledge. SHRINK HARD: artifact-card QA console. CUT: memory-spine
panel, 7 dead transparency components, KpiGrid, message-footer tokens/model. REBUILD:
route all DocPanel rendering through DocumentRenderer.
