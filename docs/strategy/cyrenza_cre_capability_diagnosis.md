# Cyrenza — CRE Capability Diagnosis

> **Historical diagnosis:** This June 2026 snapshot predates the current
> deterministic transaction, evidence, professional-production, and proof
> architecture. It remains useful as history but does not support current
> external claims. Claim authority is
> [`cyrenza_company_decisions_2026-08-24.md`](./cyrenza_company_decisions_2026-08-24.md).

**v1, 2026-06-29 — what CRE work requires vs. what Cyrenza's code actually does**

> **Method.** Five read-only code-diagnosis agents mapped Cyrenza's CRE-critical subsystems
> (financial math, document extraction/OCR, agents+workflows, document production, verification
> depth) against a requirements rubric, plus focused domain research (CRE documents, math, OCR
> landscape, segments, SA specifics). This is an honest internal assessment — graded harshly on
> purpose, because the point is to find the gaps that make the roadmap real, not to flatter the
> engine.

---

## The verdict in one line

**Cyrenza is a brilliant CRE analyst working with unreliable tools on a shaky foundation.** The
*method* — the agent prompts and the narrative deliverables — is genuinely institutional-grade.
The *machinery* underneath is not: the arithmetic is computed by the model in prose rather than by
deterministic functions, the rent-roll extraction loses structure and fails silently, the
"variance register" that anchors our pitch does not exist as a code artifact, and the product ships
the *memo* but not the *model*.

The uncomfortable consequence: **the deep verification we sell as the moat is, today, carried by
the model's intelligence, not by the engine.** The Lund Pointe tax-trap catch that anchors the demo
happened because a capable model met a deep prompt — *not* because a gate guaranteed it. A weaker
model, or a messier deal, could miss it, and nothing would stop the miss from shipping. **To own
the moat, the depth has to move out of prose and into functions, gates, and a model engine.** That
is exactly what the current CRE build must deliver; this diagnosis makes it concrete.

---

## The scorecard

| Subsystem | Grade | State |
|---|---|---|
| **Agent method / prompts** | **A** | Institutional-grade. 4.5 of 6 core skills deep. |
| **Narrative document production** | **A** | 28 CRE memo types, strong section structure. |
| **Document extraction / OCR** | **C+** | Text OCR real; table/rent-roll reconstruction lossy + silent-failure. |
| **Verification / tie-out** | **C** | Deterministic but narrow (~15% of what's needed); no real variance register. |
| **Financial math / calculations** | **D** | Computed in prose, not deterministic functions. The numbers aren't checked for correctness. |
| **The underwriting model** | **F** | Ships the memo, not the model. XLSX = static tables, no formula engine. |

The pattern is unmistakable: **deep where the LLM's intelligence lives (prompts, narrative);
shallow wherever deterministic machinery is required (math, reconciliation, the model, robust
extraction).**

---

## Part I — What CRE work actually requires (the rubric)

- **Documents:** offering memorandum (marketing package), rent roll, T-12 / operating statement
  (trailing 12 months + 2–3yr historicals), leases + lease abstracts, **estoppel certificates**,
  appraisals, loan docs. Real packages are multi-file, often scanned, formatted differently every
  time.
- **The math (deterministic, checkable):** NOI reconstruction; cap rate; DSCR; debt yield; LTV/LTC;
  **loan sizing = min(LTV, DSCR, debt-yield constraints)**; amortization (incl. IO periods);
  cash-on-cash; equity multiple; levered/unlevered IRR; loss-to-lease / mark-to-market; WALT;
  rollover/renewal-probability schedules; break-even occupancy; expense recovery (NNN/gross/
  modified-gross); waterfall/promote distributions; sensitivity + Monte Carlo; post-sale property-
  tax reassessment.
- **The deliverables:** the *memo* (credit / IC) **and the *model*** (a live XLSX pro-forma: NOI
  build → debt sizing → cash flows → returns → sensitivity). Real analysts ship both.
- **Verification depth:** cross-document reconciliation (rent roll ↔ leases ↔ T-12 ↔ broker
  headline), a structured variance register with dollar + value-at-cap impact, and systematic
  catches for what documents *hide* (loss-to-lease, concessions burning off, one-time income,
  expense understatement, tax-basis shifts).
- **Segments:** multifamily (per-unit revenue + turnover), office (WALT, co-tenancy, load factors),
  retail (co-tenancy, anchors), industrial/NNN (pass-through), hospitality (RevPAR, ADR),
  specialty (data center power, life science).
- **SA specifics:** income-capitalisation + DCF, IVS-aligned, SACPVP-registered; contractual
  rentals **with 8–10% escalations**, municipal rates, backup-power opex, vacancies, area cap
  rates.

---

## Part II — The Cyrenza diagnosis, subsystem by subsystem

### 1. Agent method / prompts — **A (deep)**
The prompts are institutional-grade. **4.5 of the 6 core deal-desk skills are production-deep:**
lease abstraction (7 clause disciplines + a failure-mode catalog), underwriting/DCF
(debt-sizing-to-binding-constraint, return tiers, 8-item failure catalog), rent-roll normalization
(schema-first, cite-by-cell, the "five numbers"), and both the credit and IC memos with real SA
conventions baked in (escalations, JIBAR pricing, load-shedding opex, the security package).
**Thin spots:** NOI-rebuild/tie-out is split across agents with no dedicated workflow; post-close
monitoring is a shell; **hospitality is missing entirely** and multifamily is treated like office.

### 2. Narrative document production — **A**
**28 CRE document types** with comprehensive narrative section structures (credit memo, IC memo,
rent-roll analysis, lease abstract, debt placement, valuation, development feasibility, ARGUS cash
flow summary, waterfall, workout, and more). For narrative decision documents, this is genuinely
CRE-grade. *(Quick win found: `credit_memo` isn't pinned to the expert/Opus synthesis tier — it
defaults to Sonnet. Lender memos should synthesize at Opus.)*

### 3. Document extraction / OCR — **C+ (real but fragile)**
Real infrastructure: PyMuPDF layout-aware extraction, a Tesseract OCR path, a vision-LLM (Haiku)
fallback, table detection (PyMuPDF + pdfplumber), hierarchical chunking, quality metadata. **But
the failure modes are the worst kind for a trust product — silent:**
- The **vision-LLM OCR fallback is gated OFF by default** → a scanned rent roll can return empty/
  garbage with no error.
- **Complex tables lose structure** — merged cells, nested T-12 month headers, and *scanned* tables
  become flat text; the rent-roll semantics disappear.
- **Silent truncation** — OCR capped at 30 pages, XLSX at 500 rows, with no warning → an incomplete
  rent roll gets underwritten as if complete.
- **Excel formulas are stripped** (`data_only=True`) → the rent-roll roll-up logic can't be verified.
- **No multi-file consistency** — OM says 50 units, rent roll shows 52, and nothing flags it.
The rent-roll input — the foundation of the whole wedge — is the weak link.

### 4. Verification / tie-out — **C (real, narrow, mis-marketed)**
**Genuinely real and deterministic:** the within-document tie-out gate (figures can't silently
drift from what the agent computed) and the citation-fabrication gate (no invented sources,
validated against Weaviate). These are solid and production-wired. **But:**
- The **"variance register" does not exist as a code artifact** — it appears only in NORTH_STAR and
  the roadmap/paper build scripts. In the product, divergences are free-text warnings, not a
  structured reconciliation table with dollar + value-at-cap impact.
- Cross-document reconciliation covers only ~11 canonical spine figures; the diagnosis estimates it
  catches **~15%** of what a lender's verification requires.
- **The deep catches are prose, not gates.** Loss-to-lease, concessions, one-time income, the
  post-sale tax reassessment — none are systematic; they depend on the agent being smart enough to
  compute and flag them. The gates validate what the agent *computed*, not what it *should have*.

### 5. Financial math / calculations — **D (prose, not functions)**
The calculator implements only primitives (NPV, IRR, WACC, CAGR, ratio, single-payment loan). **Every
institutional CRE metric — NOI build, cap rate, DSCR, debt sizing to the binding constraint,
amortization with IO, loss-to-lease, WALT, break-even occupancy, the waterfall, post-sale tax,
sensitivity, Monte Carlo — is computed ad-hoc by the model in prose.** There is no CRE financial
function library. The result: a miscalculated 1.25× DSCR can ship looking perfect and traced-to-
source, but wrong. **We verify that a number came from the rent roll; we do not verify that the
arithmetic on it is correct.** For a trust product, this is the deepest gap on the board.

### 6. The underwriting model — **F (memo, not model)**
The XLSX renderer produces **formatted static tables with auto-SUM totals — not a formula engine.**
No cell-reference linking, no live debt amortization/DSCR, no linked pro-forma, no in-workbook
IRR/NPV, no sensitivity tables. And there is **no CRE underwriting-model template** at all (the one
named `underwriting_memo` must be CRE-native). A real CRE deliverable is the memo *and* the live
model; Cyrenza ships the memo.

---

## Part III — Prioritized CRE Build

Ranked by impact on a signable deliverable:

1. **CRE financial function library (deterministic).** Move the math out of prose into callable,
   tested functions: NOI build + variance attribution; cap/DSCR/debt-yield; **loan sizing to the
   binding constraint**; amortization with IO; loss-to-lease/mark-to-market NPV; WALT; break-even
   occupancy; waterfall/promote (cumulative vs simple pref, catchup, clawback); post-sale tax
   reassessment; sensitivity + Monte Carlo. Synthesis calls functions; it no longer computes blind.
   *This is the #1 gap and the heart of "verification depth."*
2. **The real variance register + systematic hidden-risk gates.** Build the structured artifact:
   every rent-roll ↔ lease ↔ T-12 ↔ headline disagreement, with dollar + value-at-cap impact and
   root-cause. Extend reconciliation beyond the 11 canonical figures. Add deterministic gates for
   loss-to-lease, concessions, one-time income, opex, and tax-basis shifts — so the catch is
   guaranteed, not model-dependent.
3. **Robust, honest extraction.** Turn the vision-LLM OCR fallback **on by default**; kill silent
   truncation (surface warnings); reconstruct complex tables (merged cells, nested headers, scanned
   tables → structured rent roll); preserve Excel formulas; add multi-file consistency checks. Match
   the competitor pattern of flagging low-confidence extractions for review rather than guessing.
4. **The underwriting-model engine.** An XLSX formula engine with live cell dependencies (pro-forma
   → NOI → debt → cash flow → returns → sensitivity) + a CRE underwriting-model template. Ship the
   model, not just the memo.
5. **Quick wins.** Pin `credit_memo` to the expert/Opus tier; add hospitality (RevPAR/ADR) and
   deepen multifamily (per-unit revenue + turnover); add cross-deliverable tie-out (memo NOI ==
   rent-roll NOI by deal id); build the NOI-rebuild + post-close-monitoring workflows the prompts
   imply but don't orchestrate.

---

## How this changes the plan

It does not reposition the product; it turns the CRE direction into a concrete build list. The
goal is signable work, and this diagnosis says exactly what that means: **items
1–3 are the signable gate** (deterministic math, a real variance register, honest extraction), item
4 is the depth that makes the model-not-just-memo real, and item 5 is fast quality. The strategic
thesis is unchanged and, if anything, reinforced: the field's memos are commodity; the depth
machinery — the math library, the variance register, the systematic catches — is the moat, and
today it is the thing we most need to build. The good news is that the analyst is already smart;
we're giving it tools it can trust.

*Companion to the Platform & Product Roadmap and the CRE Market thesis (docs/research/). Compiled
2026-06-29 from a five-agent code diagnosis + domain research.*
