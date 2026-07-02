# Cyrenza — Execution Action Plan

**v1, 2026-06-27 — every action step to the first signable deliverable + first SA design partner**

> **Scope discipline.** Phase 1 is exhaustive (every step) because it is real and imminent. Phases
> 2–5 list only their major moves — granular planning is deferred until each gate is near, by
> design. **Owner tags:** `[C]` = Claude / engineering (I execute), `[F]` = Founder (GTM, ops,
> SA-market, decisions), `[C+F]` = joint. **The one outcome everything serves:** an SA design
> partner runs a real deal and signs the output.

---

# PHASE 1 — The sprint to the first signable deliverable (now → ~8 weeks)

## Workstream A — ENGINE: make the deliverable *signable*

- [ ] **A1.** `[F]` Source 4–5 **real SA broker packages** (OM + rent roll + T-12) across types
  (multifamily, retail, industrial/commercial) — anonymized is fine. This is the single biggest
  unblocker; the engine must be proven on SA deals, not just the US Lund Pointe OM.
- [ ] **A2.** `[C]` Build a test harness that runs each deal end-to-end through the pipeline and
  logs every failure, weak output, missing citation, and tie-out gap (the "run real, find real"
  loop that found this quarter's bugs).
- [ ] **A3.** `[C]` Measure citation coverage per artifact (numeric claims vs cited claims). Decide
  empirically whether the per-metric `citation_marker` fix is needed, or whether the synthesis-cap
  fix already closed it (the "measure before investing" call from the citation memo).
- [ ] **A4.** `[C]` *If A3 shows a real gap:* implement per-metric `citation_marker` threading
  (schema + agent guidance + synthesis copies the marker), validated via the cheap isolated-
  synthesis test — not an 11-minute agent run.
- [ ] **A5.** `[C]` Harden the **tie-out / variance register** into a deterministic, complete pass:
  every figure where rent roll ↔ lease ↔ T-12 ↔ broker headline disagree, each with dollar +
  value-at-cap impact, surfaced as a clean first-class output (a table), not buried in prose.
- [ ] **A6.** `[C]` Make **post-sale normalization a default step**, not prompt-dependent: forward
  property-tax reassessment to the purchase basis, market vacancy, market management fee, reserves.
  (This quarter's deep run did it only when explicitly asked — it should always happen.)
- [ ] **A7.** `[C]` Close the known open items: confirm the `auto_classifier` Bedrock fix in a live
  ingest; verify streamed-output delivery end-to-end; clear the pre-existing model-id-literal test
  debt (the spawned chip); `[F]` revert the 2 dirty CRE YAMLs; `[C+F]` get CI actually running
  (the account-level GitHub block).
- [ ] **A8.** `[C]` Re-run the full batch post-fixes. The bar to clear: **zero fabricated
  citations, complete tie-out, full citation coverage on every numeric claim, every deal.** This is
  the engineering definition of "signable."
- [ ] **A9.** `[C+F]` Have a real CRE professional (founder's network) review 2–3 outputs cold.
  Capture every correction. Fix. Re-review until the verdict is *"nothing to correct."*
  **← Platform Phase 1 proof-gate.**

## Workstream B — PRODUCT: the deal-desk MVP surface

- [ ] **B1.** `[C+F]` **Decide the MVP surface** for the first partner: the existing
  chat-plus-cited-artifact pipeline (fastest to a real deal) vs a minimal deal-desk UI.
  *Recommendation: ship the first partner on the existing pipeline + a clean deliverable; productize
  the desk UI after the gate clears.* This decision sequences B2–B5.
- [ ] **B2.** `[C]` Define the **deal as an object** — the OM, rent roll, T-12, the rebuilt NOI, the
  variance register, and the memo tracked together under one deal, not as loose files.
- [ ] **B3.** `[C]` The **concierge entry**: one place the user drops a deal and says what they want
  ("underwrite this"), instead of picking a named agent. Minimal routing change over the existing
  pipeline.
- [ ] **B4.** `[C]` The **output package**: the cited memo + the variance register + the NOI bridge
  as one clean, shareable DOCX/PDF a partner can actually put in front of their committee.
- [ ] **B5.** `[C+F]` *(only if B1 chooses UI)* a minimal streamed deal-desk view — the deferred
  front-end walk, scoped to what one design partner needs, not the full product.

## Workstream C — PROOF ASSETS (the things that get you in the room)

- [ ] **C1.** `[C+F]` Record the **90-second demo** from the existing script (`docs/demo/MENLO_DEMO_SCRIPT.md`)
  on the Lund Pointe deal — the verification catch on a screen. Edit to ≤95s; cut the synthesis wait.
- [ ] **C2.** `[F]` A one-pager / short deck for design-partner outreach (problem → the catch →
  the offer).
- [ ] **C3.** `[C]` Polish 2–3 example deliverables (Lund Pointe + 1–2 SA deals once A1 lands) as
  reference proof.

## Workstream D — CUSTOMER: land the first SA design partner

- [ ] **D1.** `[F]` Write the precise **ICP**: SA acquirer / broker / fund doing real multifamily or
  commercial deals, currently rebuilding rent rolls and NOI by hand in Excel.
- [ ] **D2.** `[F]` Build a **named target list (20+)**: boutique acquirers, JSE-listed REIT
  acquisition teams, the big-four bank property-finance desks (Standard Bank, RMB, Nedbank, Absa,
  Investec), and active brokers. Your market knowledge, not mine.
- [ ] **D3.** `[F]` Define the **design-partner offer**: free or steeply discounted access in
  exchange for real deals, candid feedback, and a reference / case study.
- [ ] **D4.** `[F]` **Outreach** — warm intros first (co-founder's network, the AI-for-CRE
  Collective), then targeted cold. Goal: 3–5 first conversations.
- [ ] **D5.** `[F]` Land 1–3 design-partner agreements; get **one real deal** (their actual OM /
  rent roll) to run.
- [ ] **D6.** `[C+F]` Run their real deal through the engine; produce the deliverable; sit with them
  and ask the one question: *"Would you put your name on this and take it to committee?"*
  **← Product Phase 1 proof-gate (THE hinge).**
- [ ] **D7.** `[F]` **Pricing test**: ask 3 SA buyers what they'd pay per seat / per deal. The #1
  unvalidated assumption — settle it with real mouths, not a model.

## Workstream E — FOUNDATION / OPS (the enablers)

- [ ] **E1.** `[F]` Stand up the **entity structure**: Delaware C-corp + SA Pty Ltd subsidiary.
- [ ] **E2.** `[F]` **Security hygiene**: rotate the exposed Gemini keys; quick secrets audit.
- [ ] **E3.** `[F]` Basic posture for SA bank/firm conversations: a mutual NDA template + a clear,
  honest data-handling story (where their docs live, RLS isolation, deletion). Not SOC 2 yet —
  that's Platform P4.
- [ ] **E4.** `[F]` Keep the **fundraise materials** (deck + the demo) warm but *gated on the
  proof* — the D6 sign-off is what makes the raise real.

---

## The critical path (the ~8 steps that actually gate the first customer)

Everything above matters, but these are the load-bearing few, in order:

1. **A1** `[F]` — real SA deal docs (unblocks the whole engine track).
2. **A2 → A8** `[C]` — run the batch, fix every gap, hit zero-fabrication + complete tie-out.
3. **A9** `[C+F]` — a CRE pro says "nothing to correct."
4. **C1** `[C+F]` — the 90-second demo recorded.
5. **D1 → D5** `[F]` — ICP, list, offer, outreach, one real deal in hand.
6. **D6** `[C+F]` — the partner signs the output. **← this is the gate.**

If those six lines are done, Phase 1 is done and Phase 2 unlocks. Nothing else is on the critical
path; treat the rest as supporting.

---

# PHASE 2–5 — major moves only (granularity deferred to each gate)

**Platform P2 — structured deal-data graph:** `[C]` model units/leases/comps/deals as entities;
extract into the graph on ingest; cross-document verification; assemble the firm's verified comp
set. *First action when the gate nears: design the entity schema.*

**Product P2 — the full ~6-skill desk:** `[C]` wire lease-abstract, rent-roll-normalize,
NOI-rebuild, model, memo, monitor behind the concierge. *First action: the skill the second design
partner asks for most.*

**Product P3 — firm-memory UX** (needs Platform P2): `[C]` surface "below your portfolio avg / you
passed a similar deal" in-product. *First action: instrument what the firm-memory should compare
against.*

**Platform P3 — integrations:** `[C]` Yardi/MRI export ingest, then LOS. *First action: the data
source the first paying customer actually uses.*

**Platform P4 — bank-grade compliance:** `[F+C]` SOC 2 readiness, audit trails. *First action:
triggered by the first bank that asks for a security review.*

**Product P4 — lender-side:** `[C]` credit-committee-grade product. *Gate: a bank desk adopts.*

**Platform P5 / Product P5 — multi-market & geography:** `[C]` the per-market overlay; `[F]` Track-A
sequencing (Africa-first vs Gulf). *Gate: paying customers want a second market.*

---

## How we work it (partner division of labor)

- **I (Claude) own:** the entire engine track (A2–A8), the product plumbing (B2–B4), the demo cut
  (C1, C3), and re-running real deals (D6 execution). Give me A1 (real docs) and I can start the
  batch-and-fix loop immediately.
- **You (Founder) own:** sourcing the SA docs (A1), the whole customer track (D1–D7), the entity
  and security ops (E1–E4), and the go/no-go decisions (B1, the pricing).
- **The handshake:** A1 from you unblocks my engine work; A9 + D5 from you put a real deal + a real
  reviewer in front of the engine; D6 is where both halves meet and the gate is cleared.

*Companion to the Platform & Product Roadmap and the CRE Market thesis (docs/research/). Phases
advance on proof, not date.*
