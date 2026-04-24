# Legal — Data Handling Commitment Letter

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

---

[Customer addressable template — customise with firm name]

Dear [Firm Managing Partner / General Counsel / CISO],

Cyrenza Inc. ("Cyrenza," "we," "us") provides this letter to
formally set out our commitments on how we handle your firm's
data + client content on the Cyrenza platform. This letter
supplements our Master Service Agreement + Data Processing
Addendum + supersedes any conflicting representations in
marketing materials. It is intended for your reliance + is
sharable with your clients under your reasonable Rule 1.6
judgment.

## 1. Who handles your data

Cyrenza is the Data Controller for a narrow scope (account-
level data for firm administrators — names, emails,
authentication tokens, billing contacts) + the Data Processor
for the broad scope (all firm + client content you upload,
send, receive, or generate through Cyrenza).

## 2. How your data is used

We use your content SOLELY to:

- Provide the Cyrenza services to your firm + users;
- Maintain + improve platform reliability + security;
- Fulfill legal obligations (e.g., respond to valid subpoenas
  with legally-required response);
- Bill you accurately for usage under the contract.

We DO NOT use your content for:

- Training or fine-tuning AI models — either ours or any
  third-party provider's.
- Direct marketing or sales prospecting to your clients.
- Sharing with any third party beyond what's necessary to
  operate the service under the documented subprocessor
  list.
- Generating aggregated-anonymous datasets sold to third
  parties.

## 3. LLM provider data-handling commitments

Our LLM providers (Anthropic, OpenAI, Google) have
contractually committed, on an enterprise-tier basis:

- No model training on content transmitted via Cyrenza.
- Provider-side retention limited to brief abuse-monitoring
  window (typically 30 days); no long-term retention.
- Confidentiality of content consistent with enterprise
  DPA terms.
- Data residency available in EU-regions for EU / UK-sourced
  content where elected.

For your firm's enterprise posture, we can also route
inference through your own Azure OpenAI / Vertex AI deployment
(BYO-VPC inference), eliminating provider-side content
handling entirely. See our VPC-locked inference documentation.

## 4. Client-confidence + matter-scoping

We support your firm's ABA Model Rule 1.6 obligations via:

- **Matter scoping:** Each vault file, memory, + artifact
  may be scoped to a specific matter; retrieval + recall
  honour the scope.
- **Ethical walls:** Two-sided wall configuration (side-A
  matter-IDs + users vs side-B matter-IDs + users) enforced
  at retrieval + recall.
- **Audit trail:** Every access is logged. Firm admins can
  export audit trails on demand.
- **Firm-knowledge handling:** For law firms, firm-knowledge
  auto-ingest is DEFAULT OFF to respect ethical-wall
  sensitivity. Firm admin may opt in with full awareness of
  cross-matter implications.

## 5. Privilege + work-product

We design + operate Cyrenza with the intent that attorney-
client privilege + work-product protection are not waived
by the firm's use of the platform. Specifically:

- Tenant isolation via Postgres Row-Level Security prevents
  cross-tenant access to content.
- End-to-end encryption (TLS in transit, AES-256 at rest)
  applies to all content.
- Cyrenza staff do not access customer content except
  under documented break-glass procedures (abuse-
  investigation, legal-compliance, with audit trail).
- LLM provider contracts prohibit training + limit retention.
- Subprocessor list is published + updated with 30-day
  advance notice of material changes.

Preservation of privilege ultimately depends on your firm's
practices + the specific jurisdiction's case law on cloud-
vendor communications. Courts have generally found properly-
structured vendor relationships do not waive privilege.

## 6. Breach notification

If Cyrenza confirms an incident affecting your firm's data,
we will:

- Notify your designated incident contact within 72 hours
  of confirmed Tier-1 incident (most incidents notified
  sooner in practice).
- Provide initial incident summary with known scope,
  impacted data categories (if known), and corrective
  actions initiated.
- Continue updates at least every 24 hours until resolved.
- Deliver a post-incident report within 30 days covering
  root cause, scope, remediation, + lessons learned.
- Support your firm's own regulatory notification
  obligations (state breach-notification laws, bar-
  association ethics reporting as applicable).
- Work with your counsel to coordinate + synchronise
  external communications.

## 7. Subpoenas, warrants, + compelled disclosure

If Cyrenza receives a subpoena, warrant, or other legal
process seeking your content:

- We will (where legally permitted) promptly notify your
  designated legal contact to give your firm the opportunity
  to object, quash, or narrow the request before we respond.
- We will respond only to the scope legally required +
  challenge overbroad requests.
- We will document the request + our response + share
  documentation with you.
- If a gag order or similar instrument bars notification,
  we will document internally + notify you upon expiration
  of the bar.

## 8. Data retention + deletion

- Customer content retained per your firm's configured
  retention policy (default 90 days chat, indefinite vault).
- Admin-initiated retention-change effective immediately.
- Tenant-initiated bulk deletion supported via tenant tooling
  + our GDPR / CCPA endpoints.
- Deletion propagates to backups within 30 days
  (backup-delete alignment).
- Upon contract termination, all customer content deleted
  within 30 days unless the contract specifies longer
  retention for regulatory purposes.

## 9. Data residency + transfers

- Default hosting: Google Cloud Platform, U.S. primary region.
- EU / UK tenants: EU-region hosting available — EU
  tenants default to EU hosting on signup.
- Standard Contractual Clauses (2021 EU Commission module)
  in place for cross-border transfers with third-country
  recipients.
- UK IDTA in place for UK-origin transfers.

## 10. Subprocessor transparency

Current subprocessor list available at
[cyrenza.com/subprocessors](https://cyrenza.com/subprocessors).
We notify tenant admins of material subprocessor additions
with 30-day advance notice. Your firm may object; if we
cannot accommodate, you have a commercially-reasonable
right to terminate.

## 11. Compliance + audits

- SOC 2 Type II report available annually under NDA.
- ISO 27001:2022 certificate + Statement of Applicability
  available.
- Penetration test summary available under NDA.
- Your firm retains reasonable-audit rights per the contract
  for on-site or remote audit where needed beyond third-
  party reports.

## 12. Termination + data portability

- At contract termination, your firm receives:
  - 30-day export window for all content (API + bulk
    archive available).
  - Deletion certification after export.
  - Backup-delete alignment within 30 days thereafter.
- Content export formats documented + stable across
  versions.

## 13. Contact

- 24x7 incident hotline: per contract
- Security: [`security@cyrenza.com`](mailto:security@cyrenza.com)
- Privacy: [`privacy@cyrenza.com`](mailto:privacy@cyrenza.com)
- Legal: [`legal@cyrenza.com`](mailto:legal@cyrenza.com)
- Client diligence: [`legal-diligence@cyrenza.com`](mailto:legal-diligence@cyrenza.com)

Sincerely,

[Name]
Chief Information Security Officer
Cyrenza Inc.

[Name]
General Counsel
Cyrenza Inc.

---

This letter is effective as of the date of the engaging
Master Service Agreement + Data Processing Addendum.
Material changes to Cyrenza's data-handling practices will
be communicated with 30-day advance notice + this letter
updated.
