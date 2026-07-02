# Phase H — Future Roadmap

**Date:** 2026-05-10. **Status:** none of the items in this document are built. They are proposed Phase I+ scope, ranked and shaped honestly so the team can pick what to build next.

The Phase H arc (H + H.5 + H.6 + H.7 + Tier-1 fixes) is shipped. The matter primitive, async work loop, dynamic responses, memory bridges, and operational items are in production code with 214 dedicated tests passing. The items below are extensions that build on that foundation — none of them are required for Phase H to be considered complete. They're future work, sequenced by likely customer signal.

---

## 1. Cross-matter intelligence

**The hypothesis:** patterns become visible when you can compare across matters in a practice area. *"All three of your patent litigations against companies in this industry resolved with treble damages — your second is heading the same way."* *"This deal's covenant package is unusual relative to your other M&A deals at this leverage ratio."* *"Three of your last four commercial-property acquisitions had cap-rate compression in the same submarket."*

**What's needed:**

- An aggregation layer over `MatterRow` + `MatterWorkplanRow` + `ArtifactRow` scoped to a tenant + practice area. Reads-only; no schema change.
- A new analyser that walks recent matters, extracts structured signals (decision patterns, deadline clustering, blocker recurrence, artifact-type distribution), and identifies the patterns.
- A new agent role: `cross_matter_analyst_<vertical>`. Operates across the matter set rather than within one matter. Surfaces findings in the daily brief or as a dedicated practice-area dashboard.

**Effort:** large. A new analytical surface, a new agent, a new cross-matter privacy contract (a partner sees patterns across her matters; she does not see patterns across someone else's). The privacy contract is the hard part — workspace membership handles it for the same workspace, but cross-workspace pattern detection means a partner who's in two workspaces sees patterns spanning both.

**When to build:** when a customer firm asks "I want to see patterns across my files" — likely a top-5 legal firm or a bank running 50+ deals concurrently. Not before.

**Risk if we don't build:** customer churn at the high end. Mid-market customers won't notice; large customers will compare to firm-internal analytics tools and find Cyrenza thin without it.

---

## 2. Predictive surfacing — learned-threshold layer

**The hypothesis:** the bias-toward-silence decider today is governed by hand-coded thresholds (`surface_rate_ceiling=0.30`, `auto_dismiss_ceiling=0.50`, `max_surfaces_per_matter=10`). Different firms have different definitions of "worth surfacing." A litigation boutique that lives on motion-deadlines has different signal than a corporate firm with 6-month closings. The thresholds should self-tune from each tenant's actual ack patterns.

**What's needed:**

- A new column or sidecar table tracking per-tenant ack-rate / dismiss-rate / re-surfaced-after-dismiss rates over rolling windows.
- A nightly job that recomputes per-tenant thresholds based on observed user behavior.
- A "is this surface above this tenant's bar?" check inside the initiative decider that reads the tenant's learned thresholds before the LLM call.
- An admin dashboard showing the learned thresholds vs. defaults so operators can see the curve and override.

**Effort:** medium. The data is already in the audit log (`agent_initiative_decisions.acked_at`, etc.). The hard part is choosing the right learning algorithm — too aggressive and the system over-fits to a noisy week; too conservative and it never adapts.

**When to build:** when drift dashboards show consistent over- or under-surfacing across customers, AND we have ≥ 4 weeks of ack data per tenant to learn from. So roughly Q3 2026.

**Risk if we don't build:** systemic over- or under-surfacing for some tenants because hand-coded thresholds don't fit their work cadence.

---

## 3. Engagement-level KPIs

**The hypothesis:** firm management wants to see "how is the engagement going?" — per-matter cost, time-to-completion, error rates, surface precision, follow-on-delivery rate. The data is already in the audit log.

**What's needed:**

- A new admin route: `GET /v1/admin/matters/{id}/kpis` returning rollups.
- A practice-management dashboard reading the same data aggregated by practice area.
- Per-matter cost split (chat cost + async cost + delegation cost).

**Effort:** small-to-medium. Pure read aggregation. The hard part is deciding which metrics matter; everything else is SQL.

**When to build:** when a customer firm asks for it. Likely a managing partner or COO at a customer who wants to know "is this AI tool earning its keep on the Aurora matter?"

**Risk if we don't build:** the cost-of-AI conversation gets hand-waved instead of grounded. Customers can't justify expansion to other practices without the data.

---

## 4. Multi-agent operating model — co-owners

**The hypothesis:** Phase H.5 enforces "one primary agent per matter." That's right for most engagements. But genuinely cross-domain matters (M&A: legal_corporate + finance_m_and_a; commercial real estate: cre_underwriting + finance_credit_corporate; insurance: insurance_p_c + insurance_legal) have *two* domain stakeholders, and forcing one to delegate to the other through the consultation API is a poor fit when the work is genuinely co-owned.

**What's needed:**

- Schema: `MatterRow.assigned_agent_id` becomes `assigned_agent_ids: list[str]` (or a new sidecar row type — e.g. a MatterAgent row carrying a role — neither of which exists yet).
- Routing: when multiple owners exist, the chat router picks based on the message's domain (or asks the user).
- Async loop: cycles run for each co-owner where appropriate, or one cycle reads context from both perspectives.
- Consultations between co-owners get rendered differently — first-class collaboration, not a delegation footnote.
- Surfaces: who gets which surface? Both, or smart routing based on which co-owner the change affects most?

**Effort:** large. The "one owner" assumption is baked into routing, sub-task runner, decider, drift suggestion. Each needs a multi-owner-aware variant.

**When to build:** when M&A or co-domain customers explicitly ask for it. Most matters are single-owner; co-ownership is a power-user feature.

**Risk if we don't build:** the agent-network-effects story is incomplete on the highest-value matters. Co-owned engagements feel like one specialist deferring to another rather than two specialists collaborating.

---

## 5. Customer-facing matter sharing

**The hypothesis:** matters are tenant + workspace scoped today. The next layer is sharing one matter outside the firm — to a client (read-only view of the workplan), to opposing counsel (specific artifacts), to a regulator (audit-grade snapshot). The infrastructure (ethical walls, workspace membership, signed URLs, RLS) is already there; what's missing is the user-facing product surface.

**What's needed:**

- A "share this engagement" action on the matter detail.
- A new role: `external_viewer` — read-only access to specific matter rows, with a redaction layer that strips internal-only fields (working notes, internal delegations).
- Time-bounded access: shares expire after N days; admin can revoke.
- An audit trail: every external read logs to `ActivityLogRow`.
- A token-based external auth path so the external party doesn't need a Cyrenza account.

**Effort:** medium. Mostly product surface + a redaction layer over the existing matter view endpoint. The privacy + revocation contracts are the hard part.

**When to build:** customer signal will be very specific — "I want to give my client a view of where their case stands" or "I need to send this matter snapshot to opposing counsel as part of meet-and-confer." First time we hear it from two customers, build it.

**Risk if we don't build:** customers go around Cyrenza to share PDFs and Word docs, which breaks the audit + provenance story. Sharing should happen *through* the platform, not despite it.

---

## 6. Outbound matter-driven integrations

**The hypothesis:** the matter is the unit of work, but the firm also lives in Asana / Jira / Salesforce / Slack / Outlook calendar. Push the matter's workplan to the project tool of record. Push deadlines to the calendar. Push surfaces to the right Slack channel.

**What's needed:**

- A new adapter type: matter-driven, not artifact-driven. Existing adapters (Slack, Google Sheets) are stateless artifact pushers; matter-driven adapters are stateful (sync workplan changes to a remote system).
- Trigger configuration per (tenant, matter, integration): "push this matter's workplan to Asana project XYZ; sync bidirectional."
- Conflict resolution: workplan is the SSoT, but if a partner edits the Asana task description, what wins?

**Effort:** medium-to-large per integration. The first one (Asana) is the largest because it sets the pattern; subsequent ones (calendar, Slack channel routing, Salesforce opportunity sync) are cheaper.

**When to build:** customer-driven. A firm that runs everything in Asana will ask for it on day three. A firm that lives in Cyrenza won't.

**Risk if we don't build:** Cyrenza becomes another silo customers manually copy out of. The matter primitive is the right shape to be the SSoT *across* the firm's tooling — without outbound integrations, it's just the SSoT inside Cyrenza.

---

# Recommended sequencing

**Q3 2026 (closest to current customer signal):**
- (3) Engagement-level KPIs — small effort, customer signal already exists from the few customers who've asked about cost.
- (5) Customer-facing matter sharing — medium effort, signal will come from any customer running client-facing work. Build the read-only-share path first; bidirectional sharing is a later wave.

**Q4 2026 (when scale signal arrives):**
- (2) Predictive surfacing — once we have ≥ 4 weeks of ack data per tenant.
- (6) Outbound integrations — start with Asana for the first customer that asks; the pattern carries to others.

**2027 / when top-of-market customers ask:**
- (1) Cross-matter intelligence — needs a top-5 firm or large bank as design partner.
- (4) Multi-agent co-ownership — needs an M&A or cross-domain customer to drive the design.

**Not now, but watch for signal:**
- A "team" layer between user and workspace for very large firms (the partial fourth-tier item from the Phase H complications audit). When a single customer asks "I want partner X to only see *their* matters in the litigation workspace," that's the trigger.

---

## What I'm NOT proposing

- Reopening the matter primitive. Phase H got the schema right; future work builds on it.
- Building a top-level Matters UI section. The reframe (matters are infrastructure; UI happens through conversations + brief + inbox + inspector) is the right shape; future capabilities should slot into existing surfaces.
- Adding more SSE event types. The current 9 cover everything.
- Replacing the bias-toward-silence decider with always-on LLM. Hard rules + soft shortcuts + LLM is the right cost shape.

---

## Track record

This document is the explicit "we built X, here's what's deliberately deferred" companion to the shipped Phase H docs. Update it when:

- A customer asks for one of these items (record the customer, the date, the exact ask — that's the signal that justifies prioritisation).
- An item gets built (move to a "built" list with the migration / PR / shipped date).
- An item gets deprioritised (record why — lessons for the next round of forward-planning).

The cost of forward-planning is keeping a doc honest. The cost of not forward-planning is rebuilding what was already worked through. This doc is the cheap one.
