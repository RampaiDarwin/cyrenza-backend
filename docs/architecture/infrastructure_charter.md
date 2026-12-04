# Cyrenza Infrastructure Charter (Historical AWS Target)

> **Authority notice (2026-07-28):** This document records a prior
> founder-approved AWS target. It is not deployed reality and is not the
> current authoritative architecture. It conflicts with the GCP Terraform
> currently present in the repository. Use
> [`README.md`](./README.md) and
> [`deployment_and_operations.md`](./deployment_and_operations.md) until Phase
> 0 selects one production cloud and this document is either replaced or
> re-approved.

> **Status: FIRMED 2026-06-16, founder-approved.** This is the locked
> reference for Cyrenza's infrastructure. It exists to STOP the churn
> (we kept changing the stack — Azure/DeepSeek, Gemini, Bedrock, Ollama —
> because we kept optimizing in a vacuum). **Do not change anything in
> this charter except via the Change-Discipline Rule below.** Related:
> `aws_deployment_sketch.md` (how to deploy), `data_residency_and_zdr.md`
> (the trust tiers), `../runbooks/bedrock_claude_flip.md` (the LLM flip).

## The Change-Discipline Rule (the most important line in this document)
> **Infrastructure changes ONLY when (a) a paying customer's contractual
> requirement forces a new capability (ZDR, region, isolation), or (b) we
> hit a MEASURED scaling ceiling. Never speculatively, never to chase a
> new service, never "to be ready."** Everything else below is settled.

This is the rule that makes the stack firm. A customer demanding a
different *model* or *region* is a **config change** (the model-abstraction
layer), not an infrastructure change — so even that does not churn the
foundation.

## The principle
One simple, managed, all-AWS foundation, defined in code (Terraform),
changed only by deliberate PR. We are **not** building a maximal
"scale-ready" stack now — that is the opposite of seamless and the exact
mistake Harvey's engineering posts warn against (they built heavy infra
*after* customers forced it). We commit to a foundation that runs today,
scales to the first 10–50 customers without re-architecture, and can
*absorb* the enterprise tiers when they are forced.

## This is a commitment, not a rebuild — what stays from today
The single-service FastAPI app (one process, **no microservices**),
PostgreSQL + RLS, Redis, Weaviate, the S3-capable storage layer, the
**own agent runtime** (`pipeline/stream.py`) and its **model-abstraction
layer** — all stay. We have been changing the *edges* (which model, which
embedder), not the core. Firming = committing to the core + two tidy-ups
(all inference on Bedrock; everything in a VPC) + Terraform + the rule.

## The firmed stack
| Layer | Firm choice | Why |
|---|---|---|
| Cloud | **AWS, single account, in a VPC** | LLM (Bedrock) + credits live here; enterprise CRE buyers trust it; one cloud, one IAM, one bill |
| App runtime | **One FastAPI service on ECS Fargate** (ALB + ACM TLS) | "One service, one process" is correct — do NOT microservice. Fargate is the firm destination (full VPC control, scales to any size); not App Runner (would later migrate), not EKS/Kubernetes (premature) |
| Database | **Amazon RDS for PostgreSQL** (Multi-AZ at pilot) | RLS is the multi-tenant boundary, Postgres-only, non-negotiable; managed PITR/failover |
| Cache / ephemeral | **Amazon ElastiCache for Redis** (`noeviction`/`volatile-*`) | Refresh tokens, SSE accumulator, rate limits |
| Vector store | **Weaviate, self-hosted in the VPC** | Keeps the RAG investment AND keeps vectors in our AWS account (the ZDR story). pgvector consolidation is a *later* evaluation, not a now-change |
| Object storage | **Amazon S3** (SSE-KMS) | The `storage_backend=s3` path already exists |
| **LLM** | **Claude on Amazon Bedrock** (us-east-1, ZDR/no-retention) | The firmed default brain. DeepSeek/Azure is a temporary stopgap, NOT the architecture |
| **Embeddings** | **Bedrock (Titan or Cohere), same account as the LLM** | Ends the embedding churn: all inference is Bedrock, in our AWS, one trust posture. (One-time re-index off the current 768-dim) |
| Secrets | **AWS Secrets Manager / SSM** | Stop shipping `.env` to production |
| Observability | **CloudWatch** (Prometheus/OTel export there) | |
| CI/CD | **GitHub Actions → ECR → ECS** | One push, one deploy |
| IaC | **Terraform** (make `iac/terraform/` real) | Infra as reviewed code is what makes it firm |
| Agent runtime | **Own pipeline (`stream.py`) + model-abstraction layer** | Owning the agent loop is right (Harvey validates it); the multi-model abstraction is the asset — no LangGraph/framework |

## The two churn-killers
1. **All inference on Bedrock** — LLM *and* embeddings, one provider, one
   account, one ZDR posture. No more Gemini-vs-Ollama-vs-DeepSeek. The
   model-abstraction layer stays so a customer demanding a different model
   is a config change, not an infra change.
2. **Everything in the VPC** — so the enterprise ZDR/residency tiers become
   deployment config, not a re-architecture.

## The two resolved forks
- **SA data residency:** run in **us-east-1** now (Claude lives there;
  af-south-1/Cape Town likely lacks Claude on Bedrock [VERIFY when it
  matters]). "SA customer data must stay in SA" is a **build-when-forced
  tier**, not a now-decision.
- **Embeddings:** **Bedrock Titan/Cohere** (all-AWS, managed, ZDR) over
  self-hosted Ollama. One-time re-index off the current 768-dim store.

## The scaling tiers (build-when-forced — do NOT pre-build)
| Stage | Run | Add — only when forced |
|---|---|---|
| Now → first 10–50 customers | The stack above; single region (us-east-1); multi-tenant shared | Nothing |
| Enterprise tier | + single-tenant / in-VPC deploy, customer region, **KMS-held KEK**, region-pinning | When a bank's contract forces it (on the VPC foundation) |
| Scale tier | + RDS read replicas, Fargate autoscaling, multi-AZ | When a MEASURED ceiling forces it |

## Explicitly NOT being built now (the anti-scope)
Kubernetes/EKS · microservices · multi-region · a custom agent cloud ·
single-tenant deployments · the KMS-backed KEK (still software-managed
today — wire it for the enterprise tier) · region-pinning/data-sovereignty
(removed as paper; rebuild for the enterprise tier). All deferred to
build-when-forced.

## When we actually deploy
Per the rule, we deploy to AWS **when a design partner needs a hosted
URL** — not before. The laptop/dev environment is fine for founder demos.
Until then this charter is the *plan*, `iac/terraform/` gets written when
the first deploy is real, and the only live near-term infra action is the
Bedrock LLM flip (gated on the AWS token-quota increase).

## One-time migrations implied by this charter (when deploy happens)
1. Embeddings → Bedrock (re-index the vector store at the new dimension).
2. `.env` → AWS Secrets Manager / SSM.
3. `iac/terraform/` → real (the whole stack as code).
4. Storage backend → S3 (`storage_backend=s3`).
5. The Bedrock LLM flip (per the runbook; gated on the quota).
