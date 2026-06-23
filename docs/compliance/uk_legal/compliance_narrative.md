# UK Legal — Compliance Narrative

**Status:** DRAFT — awaiting outside-counsel review (recommended:
SRA-regulated firm with technology + compliance practice)
**Last updated:** 2026-05
**Scope:** England & Wales primary; Scotland + Northern Ireland
carve-outs flagged where divergent.

This document narrates Cyrenza's compliance posture for the
specific regulatory + professional-conduct landscape of England &
Wales solicitors + UK-headquartered legal practices (Magic Circle,
Silver Circle, City regional, in-house). It is the primary document
a firm's COLP / COFA / GC / CISO / Client Security Officer uses to
assess whether Cyrenza's controls support their Solicitors
Regulation Authority (SRA) obligations + UK data-protection
obligations.

US-equivalent pack (for cross-border firms): `docs/compliance/legal/`.

## 1. Regulatory + professional-conduct framework (UK)

### SRA Code of Conduct for Solicitors, RELs and RFLs (2019)

Critical rules engaged by AI-tool procurement:

- **2.1 (Honesty):** Service quality + advice candour.
- **2.2 (Integrity):** Including in adoption of new technology.
- **3.1 (Service to clients) + 3.2 (Competence):** Solicitors
  must provide a "competent and timely service". Use of AI
  must demonstrably improve, not degrade, this — paralleling
  the ABA Model Rule 1.1 "technological competence" duty.
- **3.4 (Information for clients):** Service-cost + scope
  transparency, including AI-tool use where material.
- **6.3 (Confidentiality):** Cornerstone duty — broader than
  ABA Rule 1.6. SRA Code 6.3 prohibits use of confidential
  information for the benefit of a third party + requires
  reasonable measures to protect against unauthorised
  disclosure. Vendor relationships must support this duty.
- **7.1 / 7.2 (Information about the firm):** Firm-side
  marketing + claims about AI-tool capability — firms should
  avoid overclaim.

### SRA Code of Conduct for Firms (2019)

- **2.1 (Compliance with the regulatory arrangements):** Firms
  must comply with all regulatory arrangements; vendor diligence
  is part of this.
- **4.1 (Effective governance + decision-making):** Firm must
  have governance over technology adoption.
- **9.1 (Maintenance of competence):** Including when adopting
  new tech.
- **3.6 + Schedule (Notifications):** Firm must notify SRA of
  material technology incidents including data breaches.

### SRA Standards and Regulations

- **Authorisation Rules:** Cyrenza is not a regulated entity;
  firms remain liable for compliance.
- **Practice Framework:** AI tools fit within "use of third-
  party providers" framework — firms accountable for vendor
  selection + ongoing oversight.

### Law Society Practice Notes (England & Wales)

- **Practice Note: Cloud computing (2024 update):** Vendor
  diligence framework + cloud-specific risks. Cyrenza's
  controls map to the recommendations.
- **Practice Note: Information security (current):** Data-
  classification, access controls, encryption — Cyrenza
  controls align.
- **Practice Note: Use of AI in legal practice (2024):** Most
  recent guidance addressing GenAI specifically. Recommends
  human-in-the-loop, citation verification, professional
  scepticism, and client transparency. Cyrenza designed with
  these recommendations in mind (mandatory reviewer pass +
  citation-marker grounding + audit trail).

### Bar Standards Board (BSB) — barristers

For chambers and self-employed barristers using Cyrenza:

- **Core Duty 5 (Provide a competent service)** — equivalent
  to SRA 3.1 / 3.2.
- **Core Duty 6 (Confidentiality)** — equivalent to SRA 6.3.
- **rC25 + Annex (Information security):** Reasonable steps
  to protect client information.

### CILEX Code of Conduct

For chartered legal executives (CILEX-regulated entities):
- Equivalent integrity, confidentiality + competence duties to
  SRA Code; Cyrenza's controls map identically.

### Scotland — Law Society of Scotland Practice Rules

- **Standards of Conduct:** Confidentiality + competence
  obligations parallel to SRA Code.
- **Cloud computing Practice Note (current):** Similar vendor-
  diligence framework.
- Cyrenza's controls support compliance for Edinburgh +
  Glasgow firms equivalently.

### Northern Ireland — Law Society of Northern Ireland Code

- Parallel structure; same principles apply for Belfast firms.

## 2. UK GDPR + DPA 2018 — data protection framework

### UK GDPR (post-Brexit retained)

- **Article 5 principles:** Lawfulness, purpose limitation,
  data minimisation, accuracy, storage limitation, integrity
  + confidentiality, accountability — all met.
- **Article 6 lawful basis:** Tenant determines lawful basis
  for personal data processing (typically legitimate interests
  for B2B legal-services use; consent for client-furnished
  personal data subject to client engagement letter).
- **Article 9 special category:** Applies where firm handles
  health / criminal-conviction / racial / political / religious
  data on behalf of clients. Cyrenza supports special-category
  processing under appropriate Article 9 condition + DPIA.
- **Article 28 processor obligations:** Cyrenza acts as
  processor; Article 28-compliant DPA available; sub-
  processor flow-down obligations honoured.
- **Article 30 records of processing:** Cyrenza maintains
  internal RoPA; firm-side RoPA is firm's responsibility.
- **Article 32 security:** Industry-standard encryption +
  access controls + integrity monitoring + breach detection.
- **Article 35 DPIA:** Cyrenza supports firm DPIAs for
  high-risk processing; published DPIA template available.
- **Article 44+ international transfers:** UK IDTA
  (International Data Transfer Agreement) supersedes EU SCCs
  from March 2024; UK Addendum to EU SCCs alternative.
  Adequacy decisions: UK→EU + EU→UK adequacy stable
  (currently to mid-2025; renewal pending); UK→US (DPF UK
  extension June 2024).

### Data Protection Act 2018

- **Part 2 + Part 3:** Supplementary UK-specific provisions
  (immigration exemption Sch 2 Part 1 para 4 — recently held
  unlawful in R (Open Rights Group) v SoS for the Home
  Department [2023] EWCA Civ 800; firms should not rely on
  it post-2023).
- **Part 5 (ICO enforcement):** Section 149-159 powers; max
  fines £17.5m or 4% global annual turnover for higher-tier
  breaches; £8.7m or 2% for lower-tier.

### Data (Use and Access) Act 2024 — reform pathway

- Government continues to consult on reforms to UK GDPR /
  DPA 2018; monitor for changes to lawful-basis framework
  and ICO governance.

### ICO supervisory authority

- **Information Commissioner's Office (ico.org.uk)** is the
  UK supervisory authority.
- Cyrenza maintains direct relationship via ICO registration
  + DPO designation (where applicable).
- Recent ICO guidance on AI + automated decision-making
  (LSE Cybernews 2024) — Cyrenza aligns with ICO
  recommendations on transparency + human-in-the-loop.

## 3. AML / Money Laundering Regulations 2017

For firms providing legal services within MLR 2017 scope:

- **Reg 7 (Customer Due Diligence):** Firm-side obligation;
  Cyrenza does not perform CDD on the firm's clients. Cyrenza
  supports the firm's CDD documentation via secure document
  storage.
- **Reg 28 (Enhanced Due Diligence):** Firm-side obligation
  for higher-risk situations.
- **Reg 30 (Reporting):** Firm-side SAR obligation; Cyrenza
  does not generate or submit SARs.
- **Reg 39 (Record-keeping):** 5-year retention requirement
  on CDD materials. Cyrenza supports retention via vault
  storage with tenant-controlled retention configuration
  (default 5 years achievable).

### SRA AML enforcement

- 2024 SRA Risk Assessment confirms continued enforcement
  focus on AML; firms should ensure CDD records are
  centrally accessible. Cyrenza's vault + audit-trail
  supports firm AML record-keeping.

## 4. UK AI regulation

### UK AI regulation — non-statutory framework

- The UK has NOT yet enacted EU-AI-Act-equivalent statute.
- White Paper "A pro-innovation approach to AI regulation"
  (2023) confirms sector-regulator-led approach.
- Five cross-cutting principles (safety + transparency +
  fairness + accountability + contestability + redress)
  — Cyrenza designed to support all five.
- ICO has primary AI oversight for personal data uses;
  Cyrenza aligns with ICO Guidance on AI + Data Protection.

### EU AI Act extraterritorial reach

- For UK firms with EU offices or EU clients, EU AI Act may
  apply extraterritorially.
- Cyrenza's products are "general purpose AI systems" under
  Article 51 (where applicable) — Cyrenza as provider
  complies with transparency + risk-management requirements;
  firm-customers retain deployer obligations.
- Article 50 (AI interacting with natural persons) — Cyrenza-
  generated content discloses its AI-origin per Article 50
  where applicable.

### FCA AI activity-based supervision

- For firms regulated by the FCA (eg in-house counsel of
  FCA-regulated firms), FCA's Operational Resilience +
  Senior Managers regime applies to AI-tool use.

## 5. Cyber Essentials + Cyber Essentials Plus

Cyrenza maintains Cyber Essentials Plus certification covering:
- Firewalls + secure configuration
- Access control
- Malware protection
- Patch management

UK government procurement increasingly requires Cyber Essentials
Plus from suppliers. Cyrenza's certification simplifies firm-side
procurement diligence.

## 6. Assurance frameworks referenced

- **SOC 2 Type II:** Annual independent CPA attestation on
  Trust Services Criteria.
- **ISO 27001:2022:** ISMS certification with 3-year
  certification cycle + annual surveillance audits.
- **CSA CAIQ / STAR:** Cloud Security Alliance baseline.
- **Cyber Essentials Plus:** UK-specific certification.

## 7. Cyrenza controls mapped to SRA Code 6.3 reasonable measures

The SRA does not enumerate "reasonable measures" — the test is
fact-specific. Cyrenza's controls support the firm's compliance:

| SRA factor | Cyrenza control |
|---|---|
| Sensitivity of client information | Restricted classification by default; tenant isolation via PostgreSQL row-level security; UK GDPR Article 32 controls |
| Risk of unauthorised disclosure | TLS 1.2+ in transit; AES-256 at rest with KMS-managed keys; per-tenant access control at API + UI; ICO-aligned cyber controls |
| Cost + difficulty of safeguards | No cost-to-firm for default security; BYO-VPC option for stricter residency requirements |
| Adverse impact on client representation | Transparent model card + audit logs enable firm oversight without practice disruption |
| Industry-standard safeguards | SOC 2 TSC + ISO 27001 Annex A + Cyber Essentials Plus alignment |

## 8. Control domain posture (UK-specific)

### Governance

- Board-level cybersecurity oversight.
- CISO reports to CEO. Dotted line to Board.
- Documented information-security policy annually reviewed.
- Annual risk assessment covering legal-specific risks
  (information barriers / Chinese-wall implementation,
  matter-isolation, privilege preservation).
- DPO appointed (where required by Article 37 UK GDPR).

### Identity + access

- SAML SSO + MFA required for all workforce.
- Tenant admin can require SSO + MFA for firm users.
- Role-based + attribute-based access control within tenant.
- **Information barriers / Chinese walls** — `WallRow`
  two-sided model (Phase 8 P1.2). Specifically supports
  English-law conflict-of-interest framework (Bolkiah v KPMG
  [1999] 2 AC 222) + the SRA framework on conflict-of-
  interest management.

### Data protection

- **Encryption at rest:** AES-256, KMS-managed keys.
- **Encryption in transit:** TLS 1.2+.
- **Tenant isolation:** PostgreSQL row-level security on every
  tenant-scoped table. Weaviate multi-tenancy.
- **Matter scoping:** `entity_type='matter'` on memories +
  vault files.
- **Firm-knowledge handling:** For Legal tenants, firm-knowledge
  auto-ingest is **DEFAULT OFF** because of confidentiality
  + ethical-walls implications. Admin can opt in with explicit
  awareness of cross-matter implications.
- **UK data residency:** Tenant `data_residency_zone='eu-west-1'`
  setting forces every component (Postgres, Weaviate, GCS,
  Redis, embeddings) to in-region UK-equivalent / EU
  infrastructure. Cross-region requests rejected at
  routing-layer (HTTP 421 / 307).

### Client-confidentiality posture

- **No model training:** LLM providers contractually prohibited
  from training on customer content.
- **Provider retention:** Provider-side retention limited to
  brief abuse-monitoring window (typically 30 days).
  No long-term provider-side retention.
- **Tenant-side retention:** Customer-controlled via admin
  UI — default 90 days for chat transcripts, indefinite for
  vault (customer-controlled).
- **Privilege preservation:** Tenant-isolation + encryption
  controls support preservation of legal advice + litigation
  privilege per English law (Three Rivers (No 5) [2003] EWCA
  Civ 474; Three Rivers (No 6) [2004] UKHL 48; SFO v ENRC
  [2018] EWCA Civ 2006). Properly-structured vendor
  relationship does not constitute privilege waiver.

### Information barriers / Chinese walls + adversarial matters

- `WallRow` model supports multiple concurrent walls with
  side-A / side-B entity + user lists.
- Admin UI to configure walls at `/v1/admin/walls/*`.
- Audit log captures every wall-relevant recall + retrieval.
- Implementation white paper available under NDA — supports
  Bolkiah-standard physical and information separation.

### Incident management + breach notification

- 24x7 IR team.
- Tier-1 incident customer-notification SLA: typically within
  72 hours, often sooner in practice.
- **UK GDPR Article 33 (controller's notification to
  supervisory authority within 72 hours):** Cyrenza supports
  firm's obligation by providing complete incident detail
  within firm's notification window.
- **UK GDPR Article 34 (data subject notification):** Firm
  remains controller; Cyrenza supports firm's obligation.
- **SRA notification:** Material technology incidents
  notifiable to SRA per SRA Code Part 3; Cyrenza IR team
  flags events qualifying for SRA disclosure.

### Audit + logging

- Every action logged to `ActivityLogRow` or
  `ToolInvocationAuditRow` with actor, action, target,
  timestamp.
- Tenant-scoped audit-log export on demand.
- 7-year audit-log retention (matches SRA + AML 5-year
  baseline + buffer).

### Shared responsibility

- **Cyrenza:** Platform security, encryption, tenant
  isolation, breach detection + notification, SOC 2 / ISO /
  Cyber Essentials Plus program maintenance.
- **Firm:** User account management, role assignment, ethical-
  wall configuration, matter-scope configuration, firm-
  knowledge opt-in decision, privilege-preservation practices,
  client-information lawful-basis determination.

## 9. Cross-border firms

For firms with US + UK + EU offices:

- Cyrenza supports per-tenant jurisdiction settings —
  London tenant gets UK rules, NY tenant gets US rules,
  Frankfurt tenant gets German rules (where Wave 8 ships).
- Same firm can operate multiple Cyrenza tenants, each pinned
  to its home jurisdiction.
- Cross-border data flows governed by UK IDTA / EU SCCs /
  UK Addendum / Adequacy Decisions as appropriate.

## 10. Representations + warranties (UK enterprise terms)

Cyrenza's standard UK enterprise terms include:

- No use of customer content to train underlying models.
- Notification of material subprocessor changes with 30-day
  notice.
- Breach notification SLA per UK GDPR Article 33 (72 hours)
  + contract.
- Right to audit (reasonable scope + cadence) or rely on
  SOC 2 report + Cyber Essentials Plus certification.
- Data-processing terms aligned with customer's DPA + UK
  GDPR Article 28.
- Exit + data-portability provisions.
- UK governing law + English jurisdiction (LCIA arbitration
  optional for international counterparties).

## 11. Ongoing program + improvements

- **Quarterly:** Access reviews, RLS policy audit, vendor
  re-assessment.
- **Semi-annual:** Penetration testing (one external + one
  internal per year).
- **Annual:** Risk assessment, SOC 2 Type II audit, ISO
  27001 surveillance, Cyber Essentials Plus renewal,
  ethical-walls audit, BCP test.
- **Continuous:** Vulnerability scanning, patch management,
  SIEM monitoring.

## Contact

- `legal-diligence@cyrenza.com` — legal vertical compliance
  questions
- `privacy@cyrenza.com` — data-handling + DPA questions
  (UK + EU data subjects + UK GDPR)
- `security@cyrenza.com` — technical security questions
- `legal@cyrenza.com` — contract + legal review

## References

- Shared baseline: [`../_shared/platform_security_baseline.md`](../_shared/platform_security_baseline.md)
- US-equivalent legal pack: [`../legal/`](../legal/)
- Multi-region deployment ops: [`../../operations/multi_region_deployment.md`](../../operations/multi_region_deployment.md)
- Phase 8 Extension architecture: [`../../architecture/PHASE_8_EXTENSION.md`](../../architecture/PHASE_8_EXTENSION.md)

---

**Outside-counsel review checklist** (for the SRA-regulated firm
performing the review):

- [ ] SRA Code citations accurate to current 2019 version
- [ ] Bar Standards Board references (if barristers relevant)
- [ ] Scotland + NI carve-outs accurate
- [ ] Law Society Practice Notes — current versions cited
- [ ] UK GDPR + DPA 2018 sections accurate
- [ ] AML / MLR 2017 obligations correctly framed
- [ ] AI Act extraterritoriality framing accurate
- [ ] Cyber Essentials Plus claim verifiable
- [ ] Privilege case citations current (Three Rivers + ENRC)
- [ ] Firm-specific addendum requirements (Magic Circle vs
  Silver Circle vs in-house) addressed
