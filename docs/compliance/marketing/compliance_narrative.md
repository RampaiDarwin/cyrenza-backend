# Marketing — Compliance Narrative

**Status:** DRAFT — awaiting outside counsel review
**Scope:** Light (per plan)
**Last updated:** 2026-04

## 1. Regulatory framework

### Consumer privacy

- **GDPR / UK GDPR:** EU + UK data subjects.
- **CCPA / CPRA:** California consumers.
- **State omnibus laws:** VA / CO / CT / UT / TX / others.
- **COPPA:** Under-13 data.
- **Canada PIPEDA + CASL:** Canadian consumer data + CASL
  for commercial email.
- **GLBA + HIPAA:** If marketing touches financial / health.

### Advertising + consumer protection

- **FTC Act §5:** Unfair or deceptive practices.
- **FTC Endorsement + Testimonial Guides:** Influencer +
  celebrity endorsements.
- **Truth in Advertising (advertising standards):**
  ASA UK, ANA US, AdChoices, IAB industry self-regulation.
- **Comparative advertising:** Rules on advertising
  claims comparing to competitors.
- **CAN-SPAM (US) + CASL (Canada):** Email-marketing.
- **Truth-in-Music + similar specialty regulations.**

### EU AI-specific

- **EU AI Act Article 50:** Transparency obligation for AI
  system interacting with natural persons + AI-generated
  content.

### Platform / channel

- **Meta Business Terms + Ads Terms:** Advertiser compliance.
- **Google Ads Policies:** Similar.
- **LinkedIn + TikTok + X / Twitter + Pinterest:** Platform-
  specific advertiser rules.

### Industry standards

- **ANA, IAB, WFA, ANA 4A's:** Industry associations +
  voluntary standards.
- **AAAA (American Association of Advertising Agencies):**
  Agency standards.

## 2. Core control posture

### Consumer PII handling

- Baseline encryption + tenant isolation.
- Consumer-rights support via CCPA / GDPR endpoints.
- Retention aligned with customer's privacy policy.

### AI-generated content transparency

- Article 50 auto-disclosure in rendering.
- Customer maintains labelling on distributed content.

### Claims substantiation enforcement

- Brand-audit agent + reviewer flag unsubstantiated
  performance / efficacy claims.
- Creative brief agent requires mandatory substantiation
  for comparative / performance claims.
- Claims-gate rule: no public launch without substantiation.

### Fair-housing + anti-discrimination (shared with residential)

- Cross-vertical fair-housing compliance architecture.

### Accessibility (WCAG 2.2 AA)

- Brand-audit flags accessibility failures on public content.

## 3. Campaign scoping

- `entity_type='campaign'` available for per-campaign scoping.
- Multi-channel + multi-region campaign structure supported.

## 4. Firm-knowledge auto-ingest ON

- Per T-AE P0.2, Marketing tenants default to ON.
- Moat-building across campaigns.
- Admin opt-out available.

## 5. EU AI Act posture

- Article 50 — AI-generated content labelling.
- Article 52 — emotion-recognition + biometric-
  categorisation not offered (not a Cyrenza use case).
- Generative-AI disclosure architecture documented.
- Customer-deployer labelling responsibility.

## 6. Platform-advertiser compliance

- Customer's advertiser relationships.
- Cyrenza's templates + prompts reference platform rules.
- Customer maintains actual platform compliance.

## 7. Representations + warranties

Standard marketing-tier terms include:

- No training on customer content.
- AI-generated content transparency (EU AI Act support).
- Claims-substantiation prompt + reviewer architecture.
- Accessibility-compliance screening.
- Fair-housing screening (where applicable).
- CAN-SPAM / CASL / FTC workflow support.

## 8. Ongoing program

- Annual: SOC 2, ISO 27001 surveillance, policy review.
- Quarterly: access reviews, fair-housing-output review
  (where applicable).
- Continuous: SIEM, vulnerability scanning.

## Contact

- [`marketing-diligence@cyrenza.com`](mailto:marketing-diligence@cyrenza.com)
- [`privacy@cyrenza.com`](mailto:privacy@cyrenza.com)
- [`security@cyrenza.com`](mailto:security@cyrenza.com)
