# Data residency, Zero Data Retention, and the "your data never leaves" path

> **Authority notice (2026-07-28):** Historical research and target options,
> not a current customer claim. Provider settings, deployment regions, key
> custody, retention terms, and isolation must be verified against the active
> environment before use. See [`README.md`](./README.md).

> Status (2026-06-16): a roadmap + honest-current-state note, written after
> Harvey's "Why we built our own cloud agent infrastructure" post made the
> point that **Zero Data Retention (ZDR) is architectural, not a feature**:
> "customer data is not written into durable application storage by
> default… this cannot be retrofitted." CRE banks and REITs will demand the
> same. This note maps what Cyrenza actually does with customer data today,
> the tension with our firm-knowledge moat, and the staged path to "your
> data never leaves." It is deliberately honest about gaps — do not
> represent anything here as live unless it is tagged LIVE.

## Why this matters
Enterprise CRE buyers — banks' property-finance desks, REITs, funds — put
privileged deal data through any tool they adopt. Their procurement/security
review will ask three things every time: (1) does your AI provider **retain
or train on** our data? (2) does our data **stay in our region**? (3) can we
**hold the keys / isolate** it? A demo answer ("it's on the cloud") ends the
pilot. ZDR and residency are won at the architecture layer, before the deal.

## The honest current data-flow map (what leaves the box, to whom, today)

| Surface | Today | Does customer data leave? | Retention risk |
|---|---|---|---|
| **Embeddings** | **Gemini** (`EMBEDDING_PROVIDER=gemini`, flipped for the demo) | **Yes — document text goes to Google** | Google API terms; not a ZDR posture |
| **LLM (chat/synthesis)** | Azure Foundry / DeepSeek-V4-Pro | **Yes — prompts + doc context go to Microsoft/partner** | Partner-model retention terms unclear/weak |
| **Vault file storage** | `storage_backend` ∈ local / GCS / S3 (per-file pinned, `storage.py`) | Stays where configured | Lives wherever the bucket is |
| **Persistence (the moat)** | VaultFileRow, ArtifactRow, MessageRow, FirmKnowledge + Weaviate vectors | Persisted by default | Durable by design |

**Read that top row again:** we flipped embeddings to Gemini ~today. That is
correct for *founder demos* and **wrong for any pilot touching real customer
data** — the Ollama-local option keeps embeddings on the box. This is the
single most actionable item in this note.

## The tension: our moat REQUIRES persistence, ZDR seems to forbid it
Harvey's ZDR line is "don't write customer data to durable storage by
default." Cyrenza's **firm-knowledge moat is the opposite — it depends on
persisting** every artifact and indexing it (the compounding advantage
horizontals can't copy). These only *seem* to contradict. The resolution:

> **ZDR for Cyrenza ≠ "store nothing." It means (a) the model + embedding
> PROVIDER does not retain or train on customer data, and (b) Cyrenza
> persists only WITHIN the customer's tenant boundary — encrypted,
> region-controlled, with customer-set retention.** The moat (persistence)
> and ZDR (no third-party retention, customer-controlled) coexist when
> persistence is tenant-scoped and customer-governed, not vendor-pooled.

## What Cyrenza already has (the substrate — LIVE)
- **Tenant isolation** — PostgreSQL RLS on every `tenant_id` table, audited at
  boot (refuses traffic if a policy is missing). [LIVE]
- **Envelope encryption** — per-row DEK (Fernet) wrapped by a per-tenant KEK,
  rotation re-wraps DEKs only (`crypto_envelope.py`). [LIVE] — *but see gap below.*
- **Ethical walls** — deny-by-default exclusion sets drop data before it reaches
  the prompt. [LIVE]
- **GDPR export + purge** — full cascade + a purge-lock that blocks reads during
  a purge window. [LIVE]
- **Model/provider abstraction** — the registry can route to a different model/
  provider per call (`live_equivalent_model`, the Bedrock/Azure/Anthropic
  branches). This is the lever that makes ZDR/region/BYO-model *possible.* [LIVE]
- **Configurable, per-file-pinned storage backend** (local/GCS/S3). [LIVE]
- **Local-embedding option** — Ollama keeps embeddings on the box (`EMBEDDING_PROVIDER=ollama`). [LIVE, currently OFF]

## What is NOT there (honest gaps — do not claim these)
- **KEK custody is software, not KMS/HSM.** The KMS-backed KEK provider was
  removed 2026-06-08 as unimplemented paper. A bank will want customer-held,
  KMS/HSM-rooted keys. [GAP]
- **No live region-pinning / data-sovereignty.** Those modules existed but were
  imported by zero production code and were removed. "Data stays in region" is
  **not** a live capability today. [GAP]
- **Embeddings currently leave** (Gemini) and the **LLM currently leaves** to
  Azure under weak/unknown retention terms. [GAP, until the flips below]
- **No signed ZDR posture / DPA** to hand a procurement team. [GAP]

## The "your data never leaves" spectrum (the offering tiers)

| Tier | Posture | Embeddings | LLM | Storage / keys | Who it's for |
|---|---|---|---|---|---|
| **0 — Demo (today)** | Data leaves freely | Gemini (cloud) | Azure/DeepSeek | local; software KEK | Founder demos ONLY — never real customer data |
| **1 — ZDR-with-frontier** | Only transient inference leaves, under no-retention | **Ollama (local)** | **Claude on Bedrock, ZDR + region-pinned** | tenant-encrypted; software KEK; signed DPA | First enterprise/bank pilots |
| **2 — Regional / sovereign** | Nothing leaves the region | Local | Bedrock in the customer's region | storage + DB in-region | Region-sensitive banks/REITs |
| **3 — Single-tenant / VPC** | Nothing leaves the customer's cloud account | Self-hosted | Bedrock in the customer's AWS account (or BYO model) | customer-held KMS KEK; single-tenant DB | Max-isolation enterprise ("your data never leaves your AWS account") |

The model-abstraction layer is what lets one codebase serve all four tiers —
exactly Harvey's "multi-model is table stakes" lesson: a customer who mandates
a specific model, region, or their-own-account deployment must be servable
without a rewrite.

## The roadmap (and when to build each — the Harvey discipline)
**The principle: build each tier when a paying customer's requirement forces
it, not before** (the same lesson as Harvey's Vault and agent-infra posts —
they built infra *after* scale/contracts demanded it). But architect so each
is *absorbable*, not a rewrite.

1. **NOW (before any non-founder demo with real data):** flip embeddings back
   to **Ollama-local**; keep Gemini only for throwaway founder demos. Write the
   data-flow map (this note) into your security one-pager.
2. **WITH the Claude flip:** use **Bedrock with ZDR + region-pinning**
   (us-east-1 or a customer region) and get Anthropic's/AWS's no-retention
   posture in writing. This alone moves you from Tier 0 to Tier 1.
3. **WHEN the first bank pilot asks:** wire the **real KMS-backed KEK** (close
   the paper gap), build the **region-pinning** layer back (honestly, from
   scratch), and stand up a **single-tenant/VPC** deployment option (Tier 2/3).
4. **Always:** keep the model/provider abstraction strong — it is the thing
   that makes "serve a bank on their terms" a config change, not a rebuild.

## One-line current state
Today Cyrenza is **persist-by-default, tenant-isolated, but data-leaves-the-box
(embeddings + LLM) with no live residency and a software-managed KEK** — fine
for founder demos, a blocker for a bank. The path to "your data never leaves"
is known and sits on substrate you already have (RLS, envelope encryption, the
model abstraction, local embeddings). Flip embeddings local + Claude-on-Bedrock-
ZDR to reach Tier 1; build Tiers 2–3 the day a bank pilot demands them.
