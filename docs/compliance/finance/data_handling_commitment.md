# Finance — Data Handling Commitment Letter

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

---

[Customer addressable — customise with firm name]

Dear [Firm CEO / GC / CCO / CISO],

This letter formalises Cyrenza Inc.'s data-handling commitments
for your firm. It supplements our Master Service Agreement +
Data Processing Addendum + references applicable finance-vertical
regulations.

## 1. Role

Cyrenza is Data Processor for firm + client content uploaded,
transmitted, or generated through Cyrenza. Data Controller for
administrative data (account-holders, authentication, billing).

## 2. Use of your data

Cyrenza uses your content SOLELY to:

- Provide the Cyrenza services to your firm + authorised users.
- Maintain + improve platform reliability + security.
- Respond to valid legal process with appropriate notice to
  your firm.
- Bill you accurately per the contract.

Cyrenza does NOT use your content to:

- Train or fine-tune AI models (ours or any third party's).
- Generate aggregated / anonymised datasets sold to third
  parties.
- Prospect or market to your clients, counterparties, or
  transaction targets.

## 3. LLM provider commitments

Our primary LLM providers (Anthropic, OpenAI, Google) are
contractually committed, on enterprise tier:

- No model training on customer content.
- Limited provider-side retention (30 days typical for abuse
  monitoring; no long-term retention).
- Enterprise confidentiality terms.
- Data residency (EU-region available for EU / UK content).

BYO-VPC inference available for firms requiring maximum
data-isolation (inference runs in your Azure OpenAI / Vertex
AI deployment; no Cyrenza-visible content).

## 4. MNPI + Chinese-wall support

We support your firm's MNPI + Chinese-wall obligations:

- **Deal scoping:** Vault files, memories, + artifacts can
  be scoped to specific deals (`entity_type='deal'`).
- **Chinese walls:** Two-sided wall model (`WallRow`) blocks
  side-A users from retrieving side-B content.
- **Firm-knowledge default OFF:** Finance tenants default to
  firm-knowledge-auto-ingest OFF to prevent cross-deal
  leakage. Admin opt-in required.
- **Audit log:** Every wall-relevant retrieval logged.
  Firm admins can export audit trails on demand.

## 5. Regulation S-P + privacy

- Nonpublic personal information (NPI) of your customers
  receives same tenant-isolation + encryption controls as
  all customer content.
- We do not disclose NPI except as legally required or at
  your firm's direction.
- Breach notification supports your Reg S-P customer-
  notification obligations.

## 6. SOC 1 Type II (Enterprise tier)

For Enterprise customers where your auditor relies on
Cyrenza for ICFR-relevant services, we provide:

- Annual SOC 1 Type II report covering specified controls.
- Control-listing aligned with customer's reliance.
- Auditor-access + bridge-letter support.

## 7. Record retention + deletion

- Customer-configured retention aligned with SEC / FINRA
  book-and-record rules (17a-4 / 204-2).
- Immutable / WORM-capable storage (Enterprise tier).
- Customer-initiated retention-change effective immediately.
- Deletion support + certification.

## 8. Breach notification

- Confirmed Tier-1 incident customer notification within 72
  hours (often sooner).
- Initial summary + continued updates every 24 hours until
  resolved.
- Post-incident report within 30 days.
- Support for your firm's Reg S-P + state-law + SEC / FINRA
  notification obligations.
- DORA-aligned reporting for EU-regulated customers.

## 9. Compelled disclosure

- Prompt notification to firm's legal contact where legally
  permitted before responding to subpoena / warrant.
- Opportunity to challenge + narrow.
- Document + share our response internally.

## 10. Subprocessors

- Published subprocessor list at
  [cyrenza.com/subprocessors](https://cyrenza.com/subprocessors).
- 30-day advance notice for material subprocessor changes.
- Customer objection rights per contract.

## 11. Cross-border transfers + data residency

- Default U.S. primary. EU-region hosting available for
  EU + UK tenants.
- Standard Contractual Clauses + UK IDTA in place for
  cross-border transfers.
- Per-jurisdiction residency on Enterprise tier.

## 12. Audit rights

- Annual SOC 2 Type II + SOC 1 Type II (Enterprise)
  reports + ISO 27001 certificate available under NDA.
- Customer right to audit per contract (reasonable scope,
  on-site or remote).
- DORA audit rights per customer contract for EU-
  regulated customers.

## 13. Exit + data portability

- 30-day export window at contract termination.
- Deletion certification.
- API + bulk archive export formats.
- Documented + stable across versions.

## 14. Contact

- 24x7 incident hotline: per contract.
- Security: [`security@cyrenza.com`](mailto:security@cyrenza.com)
- Privacy: [`privacy@cyrenza.com`](mailto:privacy@cyrenza.com)
- Finance diligence:
  [`finance-diligence@cyrenza.com`](mailto:finance-diligence@cyrenza.com)
- Legal:
  [`legal@cyrenza.com`](mailto:legal@cyrenza.com)
- SOC 1 + DORA:
  [`compliance@cyrenza.com`](mailto:compliance@cyrenza.com)

Sincerely,

[Name], CISO, Cyrenza Inc.
[Name], GC, Cyrenza Inc.

---

Effective as of the engaging MSA + DPA. Material changes
announced with 30-day advance notice.
