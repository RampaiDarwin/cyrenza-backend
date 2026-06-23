# Legal — Compliance Narrative

**Status:** DRAFT — awaiting outside counsel review
**Last updated:** 2026-04

This document narrates Cyrenza's compliance posture for the
specific regulatory + professional-conduct landscape of U.S.
(and international) law firms. It is the primary document a
firm's General Counsel, CISO, or Client Security Officer uses
to understand whether Cyrenza's controls support their
compliance obligations.

## 1. Regulatory + professional-conduct framework

Cyrenza's legal-vertical compliance considers these frameworks:

### ABA Model Rules of Professional Conduct

- **Rule 1.1 (Competence):** Attorneys have a duty of
  technological competence. Comment 8 requires attorneys to
  keep abreast of changes in the law + practice, including the
  benefits + risks associated with relevant technology.
- **Rule 1.6 (Confidentiality of Information):** Central rule
  for technology procurement. Requires the attorney to make
  "reasonable efforts" to prevent unauthorised disclosure.
  2012 amendments explicitly extend the duty to the handling
  of electronic records.
- **Rule 5.1 / 5.3 (Responsibilities regarding nonlawyer
  assistants):** Extends supervisory duty to vendors, not
  just employees. Technology vendors handling client data
  are within scope.
- **Rule 7.1 (Communications Concerning Lawyer's Services):**
  Bears on firm-side marketing claims about AI-tool use —
  not Cyrenza-specific, but firms should not overclaim tool
  capabilities.

### ABA Formal Opinions on technology

- **Formal Opinion 477R (2017):** Securing Communication of
  Protected Client Information — reasonable-efforts framework
  for electronic communications + storage.
- **Formal Opinion 498 (2021):** Virtual Practice — vendor
  diligence + confidentiality for cloud practices.
  Emphasises reasonable vendor diligence without requiring
  per-client consent for routine vendor use.

### State variations

- **New York (NY RPC 1.6):** Similar to Model Rule;
  supplementary NY Bar ethics opinions on cloud use.
- **California (CA B&PC § 6068(e) + CA RPC 1.6):** Enhanced
  confidentiality duty under statute + rule.
- **Texas (TX Disciplinary Rule 1.05):** Similar scope.
- **Illinois + other states:** Substantially equivalent
  requirements.

Firms operating multi-state must comply with the most-
protective applicable rule.

### Generally-applicable privacy + data-protection

- **GDPR + UK GDPR:** Applies where the firm serves EU + UK
  data subjects. Cyrenza supports SCC + UK IDTA; EU-region
  hosting available.
- **CCPA + CPRA + state omnibus:** Applies to California
  consumer-data handling + similarly in VA, CO, CT, UT,
  TX, and expanding.
- **HIPAA:** Not directly applicable to law firms unless
  they're a business associate of a healthcare covered
  entity. Firms handling PHI must ensure BAA in place +
  Cyrenza can sign BAA where appropriate via enterprise
  engagement.

### EU + UK AI-specific

- **EU AI Act (entered into force 2024, phased implementation):**
  Cyrenza's products are used in legal services, which the
  Act characterises as high-risk in certain limited contexts.
  Cyrenza as provider complies with transparency + risk-
  management requirements; law-firm customers retain
  deployer obligations.
- **Article 50 (AI interacting with natural persons):**
  Cyrenza-generated content discloses its AI-origin per
  Article 50 where applicable.

### Assurance frameworks referenced

- **SOC 2 Type II:** Annual independent CPA attestation on
  Trust Services Criteria.
- **ISO 27001:2022:** ISMS certification with 3-year
  certification cycle + annual surveillance.
- **CSA CAIQ / STAR:** Cloud Security Alliance baseline.

## 2. Cyrenza controls mapped to Model Rule 1.6 "reasonable efforts"

The Rule 1.6 Comment 18 factors govern what counts as "reasonable
efforts" for a given firm. Cyrenza's controls support the firm's
compliance:

| Rule 1.6 Comment 18 factor | Cyrenza control |
|---|---|
| Sensitivity of the information | Restricted classification by default; tenant isolation via RLS |
| Likelihood of disclosure if no protections | Industry-standard encryption at rest + in transit; tenant-side access control at API + UI |
| Cost + difficulty of additional safeguards | No cost-to-firm for default security; BYO-VPC option for incremental cost |
| Whether safeguards create adverse impact on representation | Transparent model-card + audit logs enable firm oversight without practice disruption |
| Extent to which the safeguards are generally available | Cyrenza's controls align with SOC 2 TSC + ISO 27001 Annex A — industry standard for SaaS |

## 3. Control domain posture

### Governance

- Board-level cybersecurity oversight.
- CISO reports to CEO. Dotted line to Board.
- Documented information-security policy annually reviewed.
- Annual risk assessment covering legal-specific risks (ethical
  wall implementation, matter-isolation, privilege preservation).

### Identity + access

- SAML SSO + MFA required for all workforce.
- Tenant admin can require SSO + MFA for firm users.
- Role-based + attribute-based access control within tenant.
- Ethical-wall enforcement via `WallRow` two-sided model
  (T-AE Phase 1 P1.2).

### Data protection

- **Encryption at rest:** AES-256, KMS-managed keys.
- **Encryption in transit:** TLS 1.2+.
- **Tenant isolation:** Postgres RLS on every tenant-scoped
  table. Weaviate multi-tenancy.
- **Matter scoping:** `entity_type='matter'` on memories +
  vault files (T-AE Phase 1 P1.1).
- **Firm-knowledge handling:** For Legal tenants, firm-knowledge
  auto-ingest is DEFAULT OFF (T-AE P0.2) because of ethical-
  wall sensitivity. Admin can opt in with explicit awareness
  of cross-matter implications.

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
  controls support preservation of attorney-client privilege
  + work-product protection. Case law trends favour non-waiver
  when properly structured vendor relationships are in place.

### Ethical walls + adversarial matters

- `WallRow` model supports multiple concurrent walls with
  side-A / side-B entity + user lists.
- Admin UI to configure walls at `/v1/admin/walls/*`.
- Audit log captures every wall-relevant recall + retrieval.
- Implementation white paper available under NDA.

### Incident management

- 24x7 IR team.
- Tier-1 incident customer-notification 72-hour SLA (often
  sooner in practice).
- Bar-reporting obligation support — IR plan flags events
  requiring firm's disclosure to bar associations.
- Regulator notification support per state breach-notification
  laws.

### Audit + logging

- Every action logged to `ActivityLogRow` or
  `ToolInvocationAuditRow` with actor, action, target,
  timestamp.
- Tenant-scoped audit-log export on demand.
- 7-year audit-log retention.

### Shared responsibility

- **Cyrenza:** Platform security, encryption, tenant
  isolation, breach detection + notification, SOC 2 / ISO
  program maintenance.
- **Firm:** User account management, role assignment, ethical
  wall configuration, matter-scope configuration, firm-
  knowledge opt-in decision, privilege-preservation practices.

## 4. EU AI Act posture (where applicable)

- Cyrenza operates as provider of AI system per Article 3(68).
- Legal-use AI system for practice-of-law support is in
  recital considerations; not per-se high-risk under Annex III
  but firms should assess case-by-case.
- Article 50 disclosures implemented — AI-generated content
  marked as such where required.
- Risk-management system documented.
- Quality-management system via SOC 2 + ISO 27001.
- Human-oversight architecture — agents produce drafts, not
  final work product; attorney review is required before
  reliance.
- Technical documentation available under NDA.

## 5. Recent ABA Formal Opinions + developments

- **Formal Opinion 498 (2021) — Virtual Practice:** Covers
  cloud + outsourced technology. Clarifies vendor-diligence
  expectations + confirms that per-client consent is not
  required absent material change.
- **Formal Opinion 477R (2017) — Securing Communication:**
  Establishes "reasonable efforts" standard. Cyrenza's
  controls map to factors.
- **Formal Opinion 512 (2024) — Generative AI Tools:**
  Addresses GenAI-specific considerations. Cyrenza designed
  with this framework in mind — human-oversight architecture,
  citation-enforcement, model-transparency.

## 6. Representations + warranties

Cyrenza's standard enterprise terms include:

- No use of customer content to train underlying models.
- Notification of material subprocessor changes with 30-day
  notice.
- Breach notification SLA per applicable law + contract.
- Right to audit (reasonable scope + cadence) or rely on
  SOC 2 report.
- Data-processing terms aligned with customer's DPA.
- Exit + data-portability provisions.

## 7. Ongoing program + improvements

- **Quarterly:** Access reviews, RLS policy audit, vendor
  re-assessment.
- **Semi-annual:** Penetration testing (one event per year
  + one internal test per year).
- **Annual:** Risk assessment, SOC 2 Type II audit, policy
  reviews, BCP test, ethical-wall audit.
- **Continuous:** Vulnerability scanning, patch management,
  SIEM monitoring.

## Contact

- `legal-diligence@cyrenza.com` — legal vertical compliance
  questions
- `privacy@cyrenza.com` — data-handling + DPA questions
- `security@cyrenza.com` — technical security questions
- `legal@cyrenza.com` — contract + legal review

## References

- Shared baseline: [`../_shared/platform_security_baseline.md`](../_shared/platform_security_baseline.md)
- Model card: [`model_card.md`](model_card.md)
- Data-handling commitment: [`data_handling_commitment.md`](data_handling_commitment.md)
- Incident response: [`incident_response_plan.md`](incident_response_plan.md)
