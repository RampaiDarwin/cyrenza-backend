# Cyrenza Standard Model Card

**Status:** DRAFT — awaiting outside counsel review
**Owner:** CISO + Chief Scientist
**Last updated:** 2026-04
**Review cadence:** 6 months; re-review on material model change.

This model card discloses the AI models Cyrenza uses, how they are
deployed, what controls customers have, and what assurances apply.
Per-vertical overlays (e.g., `legal/model_card.md`) layer domain-
specific considerations on top of this baseline.

## Models in production

Cyrenza uses a multi-provider fallback strategy for resilience +
capability coverage. Tenants elect the default mix or can
configure provider overrides per T-AE P0.5.

### Primary providers

| Provider | Models | Role |
|---|---|---|
| Anthropic | Claude Sonnet 4.6, Claude Opus 4.6, Claude Haiku 4.5 | Primary — agent execution, synthesis, reviewer |
| OpenAI | GPT-5.4, GPT-5.4 Mini, GPT-5.4 Nano, o3, o4-mini | Secondary fallback + routing |
| Google | Gemini 2.5 Pro, Gemini 2.5 Flash, Gemini 2.5 Flash Lite | Tertiary fallback + long-context + routing |

### Embedding models

- OpenAI `text-embedding-3-small` — vault chunk embedding +
  routing embedding.

### Model routing

- Routing: Gemini 2.5 Flash (fast agent classification).
- Synthesis: Claude Opus 4.6 (primary); fallback chain on provider
  failure.
- Reviewer: Claude Sonnet 4.6 or Opus 4.6 per artifact type.
- Background / batch: Claude Haiku 4.5.

## Capability tiers

Agents reference capability tiers, not model IDs. Tiers resolve
at runtime:

| Tier | Model | Use case |
|---|---|---|
| basic | GPT-5.4 Nano | Classification, routing, cheap ops |
| standard | Claude Haiku 4.5 | Batch + background tasks |
| advanced | Claude Sonnet 4.6 | Primary agent work |
| expert | Claude Opus 4.6 | High-stakes reasoning |
| frontier | Claude Opus 4.6 | Highest capability |

## Data handling commitments from providers

Every primary provider is contracted on enterprise terms that
include:

- **No model training on customer data.** Customer inputs + outputs
  are not used to train or fine-tune provider foundation models.
- **Data retention.** Provider-side retention limited per enterprise
  terms (typically 30 days for abuse monitoring, no long-term
  retention).
- **Data residency.** EU-region hosting available via provider
  enterprise tiers for EU + UK tenants.
- **Security commitments.** SOC 2 Type II for all primary providers.
- **Confidentiality.** Provider confidentiality terms cover
  content-level material transmitted.

Copies of provider DPAs + enterprise-terms available under NDA.

## Deployment options

### Default — multi-provider fallback

All tenants start with the default multi-provider fallback chain.
Traffic is routed based on tier requirements and provider health.

### Tenant provider override (T-AE P0.5)

Tenants on Enterprise plans may configure
`TenantRow.provider_override_config` to pin inference to a specific
provider. Useful for:

- Customer preference for Anthropic-only
- Customer existing enterprise agreement with specific provider
- Regulatory / compliance tenant preferring specific provider

### BYO VPC-locked inference (T-AE P1.6)

Enterprise tenants may elect to route inference to their own
Azure OpenAI / Vertex AI deployment. Configuration via admin API.
Useful for:

- Maximum data isolation (inference happens in customer VPC)
- FedRAMP-adjacent or similar sovereign requirements
- Existing customer enterprise agreement leveraged
- Regional data-residency beyond Cyrenza defaults

Documentation: `docs/enterprise/byo-inference.md`.

## Tenant-level controls

Customers can configure the following:

| Control | Granularity | Default |
|---|---|---|
| Provider override | Tenant | Multi-provider fallback |
| BYO VPC inference | Tenant | Off (Cyrenza-managed) |
| Firm-knowledge auto-ingest | Tenant with industry defaults | Off for Legal / Finance / Insurance; On for CRE / Residential / Consulting / Business / Marketing (T-AE P0.2) |
| Data retention | Tenant | 90 days chat, indefinite vault (customer-controlled) |
| Industry enablement | Tenant | Per signup selection |
| Agent enablement | Tenant | All enabled, customer can disable |
| Audit log export | Tenant | On request |

## Platform controls

Controls Cyrenza applies to every inference:

### Input-side

- **Prompt injection detection:**
  `security/prompt_guard.py` runs on user input + vault-retrieved
  content. Non-blocking (defense-in-depth) — detection flagged
  via SSE warning + audit log.
- **PII detection:** Automated PII detection on inputs for
  specific customer segments on request.
- **Content filters:** Provider-side safety filters active
  (Anthropic + OpenAI default filtering; Google SafetyAttributes).

### Output-side

- **Citation enforcement:** Every numeric or source-attributable
  claim in artifacts requires a provenance marker (PROV / WEB /
  FACT / CONSULT per `cyrenza.tools.artifact_synthesis.provenance`).
- **Reviewer gate:** Every artifact passes through the
  industry-specialised reviewer + quality gate
  (`cyrenza.tools.artifact_synthesis.reviewer`).
- **Fabrication mitigation:** Provenance coverage minimum 80%.
  Hedge-verb uncited density capped.
- **Orphan detection:** Orphan-marker sentinel escalation.

### Audit-side

- **Every tool invocation logged** via
  `ToolInvocationAuditRow` (fire-and-forget) with tenant,
  user, agent, tool, duration, outcome, tokens.
- **Tenant isolation** via RLS on every row.
- **Trace IDs** propagated via OpenTelemetry.

## Model evaluations

Cyrenza operates a continuous model evaluation program:

- **Per-agent eval datasets:** 10-20 prompts per agent with
  expected elements + rubric. Runs weekly (Sunday 02:00).
- **Reviewer drift monitoring:** `reviewer_drift_check()` 2σ
  alert on reviewer pass-rate regression.
- **Delegation A/B:** Weekly A/B on `delegate_agent` vs
  single-agent path per vertical (T-AE P0.6).
- **Judge score vs competitors:** Monthly blind evaluation on
  50 prompts per vertical against named-competitor baselines.

## Human oversight

Cyrenza agents are professional-work-product tools. Human oversight
is expected + encouraged:

- **Attorney / advisor review:** Every artifact produced carries
  disclaimers that it is a draft requiring professional review.
- **Reviewer architecture:** Specialist reviewer runs on every
  artifact before user receives it — flags major / blocking issues.
- **Artifact audit trail:** Every artifact has full provenance —
  sources cited, reviewer verdict, retry history, tool calls.
- **User corrections fed back:** User-corrections to agent
  output feed the edit-clustering → prompt-refinement loop
  (tenant-opt-in).

## Known limitations

- **Not a licensed professional:** Cyrenza agents are AI tools,
  not licensed attorneys, actuaries, doctors, or CPAs. Artifacts
  are drafts requiring human professional review before reliance.
- **Training data cutoffs:** Underlying models have training-data
  cutoffs. Recent events + regulatory changes may not be reflected
  without web-search augmentation.
- **Hallucination potential:** Despite provenance + reviewer
  gates, any generative AI system may produce inaccurate
  content. Customers must verify critical facts.
- **Context-window limits:** Very long documents may require
  chunking or retrieval-augmented processing.

## Transparency commitments

Cyrenza publishes:

- This model card, updated every 6 months.
- Material change disclosures within 30 days.
- Publicly-observable platform incidents per status page.
- EU AI Act Article 50 system-interaction disclosures.

## Contact

- AI safety / model inquiries:
  [`aisafety@cyrenza.com`](mailto:aisafety@cyrenza.com)
- Privacy: [`privacy@cyrenza.com`](mailto:privacy@cyrenza.com)
- Security: [`security@cyrenza.com`](mailto:security@cyrenza.com)
