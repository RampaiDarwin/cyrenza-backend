# Hosting Cyrenza on AWS — the deployment sketch

> Status (2026-06-16): Cyrenza is NOT deployed anywhere. It runs in dev on
> the founder's laptop. `iac/terraform/` is an empty stub — no AWS or GCP
> infra is actually declared. The only live AWS asset is the Activate
> account + a Bedrock key (quota-blocked). This doc is the plan for when a
> design partner needs a hosted instance — not before.

## The decision: AWS, long-term
**Host on AWS.** The deciding reason is co-location with the LLM: once you
flip to Claude on **Bedrock** (AWS), the dominant traffic — ~550k tokens
per memo — should stay inside AWS. Hosting the app anywhere else (GCP,
Azure) means every LLM call crosses clouds: egress cost on the heaviest
payload you have, added latency, and key-management instead of an IAM task
role. Three more reasons reinforce it: (1) your **Activate credits** are on
AWS; (2) enterprise CRE buyers (banks, REITs) **trust and often require
AWS**; (3) one cloud = one bill, one IAM model, one ops surface for a small
team. GCP Cloud Run is a lovely product and the old spec aspired to it, but
splitting compute from the LLM is the wrong trade.

## Current stack → AWS service mapping
| Cyrenza component | Today | AWS service (recommended) |
|---|---|---|
| FastAPI single service (`app.py`) | laptop | **App Runner** (push container → HTTPS + autoscale). ECS Fargate if you outgrow it. NOT EKS. |
| PostgreSQL (asyncpg, RLS) | local PG | **RDS for PostgreSQL** (`db.t4g.small`). RLS is Postgres-only — non-negotiable. |
| Redis (refresh tokens, SSE, rate limits) | local | **ElastiCache for Redis** (`cache.t4g.micro`); set `maxmemory-policy noeviction` or `volatile-*` (see CLAUDE.md). |
| Weaviate (vectors) | local | **Weaviate Cloud** (managed, $45–280/mo). Do NOT self-host early. |
| Vault files + artifacts | local disk | **S3** |
| LLM (chat/synthesis) | Azure/DeepSeek | **Bedrock** (Claude, `us-east-1` — co-located, zero egress) |
| Embeddings | Gemini (GCP) | keep Gemini for now (tiny payloads); or move to Bedrock Titan later to fully unify |
| Secrets (`.env`) | file | **Secrets Manager** / SSM Parameter Store — never bake into the image |
| Container builds | — | **ECR** + GitHub Actions → App Runner auto-deploy |
| Logs/metrics | structlog/Prom/OTel | **CloudWatch** now; AWS Managed Prometheus / X-Ray later |

## What you do NOT need yet
EKS/Kubernetes, multi-region, read replicas, autoscaling groups, service
mesh, per-tenant VPC isolation. Single-region, single-service, fully
managed. Resist the urge to over-build — the audit already showed the risk
is under-selling, not under-engineering.

## Rough monthly cost (small scale, before credits)
| Service | ~Monthly |
|---|---|
| App Runner (1 vCPU / 2 GB, always-on) | $25–70 |
| RDS `db.t4g.small` | $25–50 |
| ElastiCache `cache.t4g.micro` | $12–25 |
| Weaviate Cloud (Flex→Plus) | $45–280 |
| S3 + transfer + Secrets + ECR | $10–30 |
| Bedrock tokens (~$3–5/memo on Claude) | usage-based |
| **Total infra** | **~$120–450/mo** |

All of it is **covered by your Activate credits** for the first year+. Right
now those credits sit idle while you pay Azure (Microsoft credits) for the
LLM and run the app on a laptop.

## Phased plan
- **Phase 0 — now:** stay on the laptop for demos. Do not deploy. (Flip
  Bedrock for the LLM once the quota lands — that's independent of hosting.)
- **Phase 1 — first design partner needs a hosted URL (~1–2 days):**
  App Runner + RDS + ElastiCache + Weaviate Cloud + S3 + Bedrock +
  Secrets Manager. Write it as Terraform so `iac/terraform/` stops being a
  stub. Single region (`us-east-1`, where Bedrock is enabled).
- **Phase 2 — multiple pilots:** RDS Multi-AZ + PITR backups, App Runner
  autoscaling, WAF, CloudWatch alarms.
- **Phase 3 — enterprise / first bank:** SOC2 track, tighter VPC isolation,
  per-tenant data-residency options, KMS-backed envelope keys (the KEK
  provider the audit flagged as paper).

## The one-line summary
You don't have an AWS *deployment* — you have an AWS *account*. Long-term,
put Cyrenza on AWS (App Runner + RDS + ElastiCache + Weaviate Cloud +
Bedrock), because that's where your LLM and your credits live and where
your enterprise buyers expect you to be. But don't deploy until a partner
needs it — the laptop is fine for the demo, and the credits aren't going
anywhere.
