# Product Rethink: Reviewer + Memory

Status: **proposal, awaiting approval.** Code deferred until a provider is
funded — both changes touch behaviour that must be watched in live output,
and shipping them blind is how a working system silently regresses.

Author's note on confidence: the *diagnosis* below is [LIKELY] — grounded in
the code and in two direct user observations. The *magnitude* of the win is
[GUESSING] until measured live.

---

## The one idea under both

Cyrenza keeps exposing its own machinery as if the machinery were the product.
It isn't. The product is the work — the memo, the model, the answer. Two
symptoms of the same mistake:

1. A **reviewer** that grades every deliverable after the fact, then shows the
   grade.
2. A **memory panel** that lists what the system remembered, beside the chat.

A real colleague does neither. They don't hand you a QA scorecard with the
memo, and they don't show you a sidebar of "things I recalled about you." They
just produce good work and they just *use* what they know. The fix for both is
the same move we already started with the document-DNA programme:

> **Construction over correction. Demonstrate, don't display.**

Put the quality and the memory into the *first draft* and into the *prose* —
not into a grader and a panel bolted onto the end.

---

## Part 1 — Reviewer: from always-on grader to exception-triggered signal

### What exists today
`engine.synthesize_and_review` runs an editorial **reviewer agent on every
artifact** (35 reviewer YAMLs; archetype → vertical → generic selection). It
fails open on outage/parse/contradiction, and the only blocking path is a
clean `passed=False` with blocking/major issues → one retry → ship with a
banner. Outcomes roll up weekly with 2σ drift alerts. Before it, a
**deterministic `quality_gate`** already enforces the hard floors: required
sections, per-section + audience word floors, provenance coverage ≥ 80 %,
hedge density, filler rate, empty sections.

### The uncomfortable truth
The reviewer is a **correction layer** doing two jobs, badly split:

- **Hard failures** (missing sections, empty output, thin coverage) — the
  deterministic `quality_gate` already catches these, cheaper and reliably.
  The reviewer is redundant here.
- **Soft editorial judgment** ("is this *good*?") — this is exactly where an
  LLM grading another LLM is weakest and least correlated with reality. It
  rarely turns a passable draft into a great one; it mostly adds a second
  opinion of uncertain value.

And its *visible* output was already judged not-partner-grade — we just
stripped the quality/conviction/specificity badges and reviewer banners from
`artifact-download-card.tsx`. So today the reviewer costs an extra LLM call
(sometimes a full re-synthesis) on **every** artifact, for a signal we no
longer show and that largely duplicates the quality gate.

### Proposal
1. **Keep the deterministic `quality_gate` as the default guardrail.** It's
   cheap, reliable, and already the real floor.
2. **Demote the LLM reviewer from "always on" to "exception-triggered."**
   Invoke it only when (a) the quality gate flags a *soft* signal it cannot
   adjudicate (borderline coverage, hedge density at the edge), or (b) the
   `artifact_type` is high-stakes enough to justify the cost (e.g. `motion`,
   `form_10k`, `fairness_opinion`, `credit_memo`) per a small allowlist in
   `reviewer_tier_map`. The bulk of artifacts that pass the gate clean skip
   the reviewer entirely → lower latency and token cost.
3. **Repoint the reviewer's value from grading to construction.** When it does
   find a *real* recurring issue ("credit memos keep omitting the covenant
   cushion"), that finding should feed the **DNA / prompt refinement loop**
   (`learning/edit_clustering.py` → `prompt_refiner.py`) so the *next* draft of
   that doc type is born right — instead of a disposable per-artifact retry +
   banner. Correction compounds into construction.
4. **Keep fail-open.** Never block delivery. (Already true; stays true.)

### What ships without billing
- The exception-trigger gating logic + the high-stakes allowlist, with **unit
  tests** proving: pass-clean artifacts skip the reviewer; flagged/high-stakes
  ones still invoke it; fail-open paths unchanged.
- The wiring from reviewer findings → the existing learning queue.

### What needs billing to land
- The **measurement that justifies the demotion**: on a live sample, how often
  does the reviewer change the outcome vs the quality gate alone? If it's rare
  (hypothesis), demote aggressively; if it's not, keep more of it. I will not
  flip the default-on behaviour until this is measured.

---

## Part 2 — Memory: woven into the response, panel on-demand

### What exists today
Memory is recalled (`memory/recall.py`, `recall_for_system_prompt`) and
pre-loaded into the prompt context by `pipeline/context_builder.py`. M3.4 added
a **context manifest + ambient chip + slide-in "spine" panel** that shows the
user which memories were used. (The `MemorySpinePanel` mount was already
removed from `Session.tsx` earlier this arc.)

### The uncomfortable truth
The user's words: *"I thought memory would be SEEN IN THE AGENT RESPONSE and
not as a panel in a session."* They're right, and it's the same error as the
reviewer's QA console — surfacing an internal as if it were the deliverable. A
colleague who remembers your preferences doesn't show you a list of them; they
say *"since you usually want the downside case first…"* and then give it to you.
The memory is proven **by use, in the prose** — not displayed as metadata in a
sidebar. The ambient chip + spine panel (which I built in M3.4) is exactly the
panel the user is now saying is wrong.

### Proposal
1. **Weave recall into the response.** The memories are already in the prompt
   context; the change is the *instruction* in `build_system_prompt`. Shift it
   from "here is context you may use" to: *"You remember this client / matter.
   Ground your answer in what you know — reference prior decisions, preferences,
   and figures inline where they're relevant. Do not announce that you are
   using memory; a colleague doesn't say 'according to my memory,' they just
   know."*
2. **Demote the spine panel to on-demand.** No ambient chip / auto-panel on
   every turn. Memory provenance stays *available* — the user can deliberately
   open a memory view or ask "what do you remember about X?" — but the default
   experience is memory expressed through the answer.
3. **Move transparency to a deliberate surface.** The legitimate reason the
   panel existed is trust ("can I see what it knows?"). That belongs in a
   dedicated, opt-in Memory surface (the M4/M5 governance work) where the user
   *goes to look* — not bolted onto every chat turn. Colleague model by
   default; governance on demand.

### What ships without billing
- The on-demand demotion of the panel/chip (FE + the SSE manifest staying
  available but not auto-surfaced).
- The prompt-instruction change, behind a **shadow-diff** (dual-emit
  old+new prompt, structural-diff counter) per the repo's "How We Ship" rule —
  so we can compare without flipping the default.

### What needs billing to land
- Confirming the model **actually weaves naturally** rather than ignoring the
  memory or robotically announcing it ("As I recall from memory…"). That's a
  prose-quality judgment only visible in live output. I won't flip the default
  blind.

---

## Sequencing

1. **Now (no billing):** the structural, unit-testable pieces — reviewer
   exception-gating + tests; reviewer→learning wiring; memory prompt change
   behind shadow-diff; panel demoted to on-demand.
2. **On funding:** the two measurements that decide the defaults — reviewer
   value-over-gate, and memory-weaving prose quality. Flip defaults only after.

Both halves are the same bet the DNA programme already made: **the product is
the work, not the scaffolding around it.**
