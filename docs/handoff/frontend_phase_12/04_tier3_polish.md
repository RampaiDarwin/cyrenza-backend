# Tier 3 — Polish (useful before Q1 2027 GTM ramp)

9 items, total ~3 days. None of these block Phase 12 anchor pitches — but each removes friction or improves credibility for broader GTM.

---

## T3.1 — Rename `/solutions/real-estate` → `/solutions/residential-real-estate`

**Effort:** 0.5 days
**Owner:** Frontend + SEO

The page currently lives at `/solutions/real-estate` but the content is exclusively residential. The footer + nav list both "Real Estate" and "Commercial Real Estate" — the residential page should mirror the commercial-real-estate URL pattern.

### What changes

- Rename URL to `/solutions/residential-real-estate`
- 301 redirect from `/solutions/real-estate` → new URL (preserves SEO)
- Update nav + footer link labels: "Real Estate" → "Residential Real Estate"
- Internal links updated

### Why

Anchor customers who type cyrenza.com/solutions/real-estate today get the residential page. A commercial broker who lands on it gets a confused first impression. The fix is mechanical and SEO-safe (with the 301).

---

## T3.2 — Add Weaviate as a named subprocessor

**Effort:** 0.5 days (subject to counsel review)
**Owner:** Frontend + Legal counsel

`/legal/subprocessors` lists 9 entities (GCP, Stripe, Auth0, Vertex AI, OpenAI, Anthropic, xAI, PagerDuty) but does **not** list Weaviate, which is the actual vector store backing the Vault's RAG layer.

If Weaviate is hosted on GCP (e.g. Weaviate Cloud Services on GCP), confirm with counsel whether it's covered under the GCP entry. If self-hosted Weaviate, it's already covered. If using Weaviate Cloud as a separate service, add a dedicated row:

```
Weaviate (Weaviate B.V.) — Vector database hosting
Purpose: vector search backing Cyrenza Vault retrieval and the
firm-knowledge auto-indexing layer.
Region: [confirm with infra]
Data scope: embedded vectors of vault content + metadata; NEVER raw
Customer Data.
DPA: in place.
```

---

## T3.3 — Qualify OpenAI subprocessor entry as "embeddings only"

**Effort:** 0.25 days
**Owner:** Frontend + Legal counsel

OpenAI is on the subprocessors list. Enterprise customers worry about competing-AI-lab data exposure — they will ask "what does OpenAI do for Cyrenza?" The answer today is **embeddings only** (`text-embedding-3-small` for vector search). LLM inference goes through Anthropic / Google.

Update the subprocessor list entry:

```
OpenAI — text embeddings only
Purpose: embedding model (text-embedding-3-small) used for vector search.
Customer Data is sent only as the input text to be embedded; OpenAI's
data-use policies for API customers apply.
Cyrenza does NOT use OpenAI for chat/completion inference.
```

---

## T3.4 — Add COPPA mention to Privacy Policy (if EdTech ever in scope)

**Effort:** 0.25 days (subject to counsel review)
**Owner:** Legal counsel + Frontend

`/legal/privacy` currently doesn't mention COPPA (US Children's Online Privacy Protection Act). Only relevant if Cyrenza is ever used in K-12 EdTech contexts. Add a one-paragraph "we do not collect children's data; the Platform is not intended for users under 16" disclaimer for clarity.

---

## T3.5 — Add ABA Model Rule 1.6 + ABA Rule 5.3 + ethical-wall framework to `/solutions/legal`

**Effort:** 0.5 days
**Owner:** Frontend + content + Legal counsel review for accuracy

Legal-vertical anchor customers (AmLaw 100) evaluate Cyrenza against the ABA Model Rules, particularly:
- **Rule 1.6** (Confidentiality of Information) — "A lawyer shall not reveal information relating to the representation of a client unless the client gives informed consent"
- **Rule 5.3** (Responsibilities Regarding Non-Lawyer Assistance) — applies to AI tools used in legal work
- **Ethical walls** — the platform has `WallRow` infrastructure for ethical-wall enforcement (per Phase 1 design + Wave 4 RLS hardening)

Add a "Legal-specific compliance" section to `/solutions/legal`:

```
Built for ABA-rule compliance

Cyrenza's Legal Knowledge Workers operate under the Cyrenza
firm-knowledge framework that respects:
  • ABA Model Rule 1.6 — Confidentiality of Information. Every Knowledge
    Worker call is tenant-scoped; client information is never used to
    train AI models, and never exposed across firm boundaries.
  • ABA Model Rule 5.3 — Non-Lawyer Assistance. Every artifact carries
    a full audit trail; partners and supervising attorneys retain
    visibility into the work product the AI produced.
  • Ethical walls. The platform's wall-aware retrieval enforces ethical
    walls and Chinese walls at the database level (RLS + per-wall
    excluded-entity filters). A Knowledge Worker cannot retrieve
    information from a walled-off matter, even when that information
    would be relevant.
```

---

## T3.6 — Add MNPI / Chinese-wall references to `/solutions/finance`

**Effort:** 0.5 days
**Owner:** Frontend + content

Finance-vertical anchor customers (boutique IB, PE shops, sell-side research) evaluate against MNPI handling. Add a "MNPI + Chinese-Wall" section similar to the Legal one above:

```
Built for MNPI handling and Chinese-wall enforcement

Cyrenza's Finance Knowledge Workers operate under wall-aware retrieval
that respects:
  • Material non-public information (MNPI) walls. The platform's wall
    enforcement prevents Knowledge Workers from retrieving non-public
    information from a deal team into a research or capital-markets
    workflow. Wall configuration is tenant-controlled; admin sets up
    the walls, the platform enforces them at the database layer.
  • Section 16 reporting. The securities-counsel agent supports
    insider-trading framework analysis.
  • Reg M-A, Reg FD, Plain English Rule. The 10-K / 10-Q / 8-K /
    proxy / S-1 / S-3 / S-4 drafting agents apply the right disclosure
    framework based on the issuer's jurisdiction and listing venue.
```

---

## T3.7 — Add HIPAA BAA cross-link from `/solutions/insurance` → `/security` + DPA

**Effort:** 0.25 days
**Owner:** Frontend

L&H insurance customers are HIPAA-regulated. The Privacy Policy mentions "HIPAA BAA available" but the Insurance solution page doesn't cross-link. Add a one-liner:

```
For Life & Health insurance Customers handling Protected Health
Information, Cyrenza provides a HIPAA Business Associate Agreement.
[Learn more in the Data Processing Addendum →]
```

---

## T3.8 — Publish first transparency report

**Effort:** 0.5 days
**Owner:** Legal + Frontend

`/legal/law-enforcement-requests` commits to publishing annual transparency reports. The page currently has no published report. Even a "no requests received in 2025" line item is valuable signal for security-conscious anchors.

Add a `/legal/transparency` page (or section under law-enforcement-requests) with:

```
Transparency Report — 2025

Government and law-enforcement requests received: 0
Customer accounts affected: 0
Data produced in response to requests: 0
National Security Letters: 0 (or, where legally permitted, the relevant
counter or canary statement)
Customers notified before disclosure: N/A

Cyrenza did not voluntarily disclose Customer Data to any
governmental or law-enforcement authority during 2025.

This report will be published annually.
```

If 2025 had genuinely zero requests, this is the right time to commit to that on paper. The public commitment is what enterprise customers want.

---

## T3.9 — Add bug-bounty program mention to `/security`

**Effort:** 0.5 days (subject to setting up the program if it doesn't exist)
**Owner:** Security + Frontend

Even a $5,000-bounty program signals seriousness to security-conscious anchors. Common platforms: HackerOne, Bugcrowd, Intigriti.

Add to `/security` under "Vulnerability Management":

```
Coordinated Vulnerability Disclosure
Cyrenza runs a coordinated vulnerability disclosure program for
external security researchers. Reports are accepted at
security@cyrenza.com under our Safe Harbor commitment. Eligible
findings receive recognition and bounties of up to US$[5,000] per
qualifying vulnerability.
```

If no program exists today, the right path is: set one up (1 week setup with HackerOne or Bugcrowd) → ship the page copy → post the safe-harbor + bounty schedule. If a program is already in place internally, just expose the public-facing page.
