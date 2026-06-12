# Azure Pilot Deploy — one firm, real documents, off the dev laptop

Audience: the operator standing up the first design-partner pilot.
Goal: the single Cyrenza service + its four dependencies running on
Azure (where the model credits already live), serving ONE pilot
tenant, verified by the same harnesses that proved the local stack.

Scope honesty: this is a pilot runbook, not production IaC. The
repo's terraform targets GCP Cloud Run and is NOT reused here; for
one design partner, az-CLI provisioning is faster and easier to tear
down. Productionizing (IaC, autoscale, blob-native storage, alerting)
is a Phase-3 follow-on.

---

## 1. Topology

| Component | Azure service | Notes |
|---|---|---|
| API (this repo) | Container Apps (1 replica) | Image from the repo `Dockerfile`; port 8000; min/max 1 replica for the pilot — the SSE + in-process schedulers assume a single instance. |
| PostgreSQL | Database for PostgreSQL Flexible Server (B-series) | App runs `alembic upgrade head` at boot and applies + audits RLS policies; boot REFUSES traffic if policies are missing. |
| Redis | Azure Cache for Redis (Basic C0) | Set `maxmemory-policy=noeviction` (or `volatile-*`). `allkeys-*` evicts refresh tokens under pressure — known failure mode. |
| Weaviate | Container Apps (single container) + Azure Files volume | Ports 8080 (HTTP) + 50051 (gRPC). Persistence on the mounted share. |
| File storage | Azure Files share mounted into the API container; `STORAGE_BACKEND=local`, `LOCAL_STORAGE_PATH=<mount>` | Supported backends today are `gcs \| s3 \| local` — there is no Azure Blob adapter, so `local` + mounted share IS the supported Azure path. Do not claim blob storage. |
| LLM runtime | Azure AI Foundry partner models (existing) | `LOCAL_MODEL=DeepSeek-V4-Pro`, fallbacks grok-4.3 / Kimi-K2.6 via `OPENAI_BASE_URL=<foundry>/openai/v1`. Same wiring as dev. |
| Embeddings | Ollama (local, in-VPC) — `nomic-embed-text`, 768-dim | `EMBEDDING_PROVIDER=ollama` + `EMBEDDING_BASE_URL=http://<ollama-app>:11434/v1`. Run the official `ollama/ollama` image as a third Container App (internal-only) with the model pulled at start. Zero per-call cost, no quota, and tenant documents never leave the deployment for embedding — a trust-story line item, not a workaround. Verified live 2026-06-12: full onboarding (6 docs indexed + vault-grounded retrieval) on local embeddings after free-tier Gemini died under bulk indexing (six documents stuck on 429s while `/readyz` reported embeddings up — the single-probe check can't see throttling). Gemini/OpenAI remain supported via the same env if a hosted provider is ever preferred. |

## 2. Environment contract (what boot will enforce)

The app self-protects in `environment=production` — provision secrets
BEFORE first boot or it will refuse to start:

```
ENVIRONMENT=production
JWT_SECRET=<32+ random bytes — secret_guard refuses placeholders/short>
CONNECTOR_ENCRYPTION_KEY=<Fernet key — secret_guard refuses empty>
DATABASE_URL=postgresql+asyncpg://<user>:<pw>@<flex-server>:5432/cyrenza
REDIS_URL=rediss://:<key>@<cache>.redis.cache.windows.net:6380/0
WEAVIATE_URL=http://<weaviate-app-internal>:8080
WEAVIATE_GRPC_PORT=50051
STORAGE_BACKEND=local
LOCAL_STORAGE_PATH=/mnt/vault
LOCAL_MODEL=DeepSeek-V4-Pro
LOCAL_MODEL_FALLBACKS=grok-4.3,Kimi-K2.6
LOCAL_MODEL_BACKGROUND=grok-4.3
OPENAI_BASE_URL=<foundry-endpoint>/openai/v1
OPENAI_API_KEY=<foundry key>
EMBEDDING_PROVIDER=gemini
GOOGLE_API_KEY=<rotated key>
```

Put every secret in Container Apps secrets (or Key Vault references),
never in the image. Generate locally:
`python -c "import secrets; print(secrets.token_urlsafe(48))"` (JWT)
and `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.

## 3. Provisioning order

1. **Resource group + Files share** — one share for Weaviate data,
   one for vault storage.
2. **Postgres Flexible Server** — create DB `cyrenza`; allow the
   Container Apps environment's outbound; require TLS.
3. **Redis cache** — set the maxmemory-policy immediately (portal:
   Advanced settings).
4. **Container Apps environment** — internal ingress for Weaviate,
   external HTTPS ingress for the API.
5. **Weaviate app** — image `semitechnologies/weaviate` (match the
   local compose version), volume-mount the share at Weaviate's
   persistence path, internal-only.
6. **API app** — `az acr build` the repo `Dockerfile`, deploy with
   the env contract above, mount the vault share at `/mnt/vault`.
   First boot runs migrations + RLS apply/audit automatically; watch
   logs until `Scheduler started`.

## 4. Verification gate (do not onboard a partner past a red step)

Run the SAME harnesses that proved local, pointed at the deployment:

```bash
export CYRENZA_BASE_URL=https://<api-host>

# 1. Dependency health
curl -s $CYRENZA_BASE_URL/readyz   # ready:true, postgres/embeddings/chat up

# 2. The full proven slice: upload -> index -> agent cites real files
#    -> DOCX artifact -> re-login continuity
.venv/bin/python -m scripts.slice2_cre_walk

# 3. The register-grade bake with self-inspection + gate checks
.venv/bin/python -m scripts.bake_credit_memo_grounded

# 4. Onboarding dry-run (fresh tenant + docs + smoke retrieval)
.venv/bin/python -m scripts.onboard_design_partner \
    --firm "Deploy Verify Co" --email verify@cyrenza.test \
    --docs scripts/slice2_docs --smoke
```

All four green = the pilot is real. Then onboard the partner per
`design_partner_onboarding.md`.

## 5. Pilot-period operations

- **Logs**: Container Apps log stream; the app logs structured JSON
  with tenant_id bound — `prov_resolution_failed` lines are the
  citation gates firing (good), `artifact_synthesis_parse_error` is
  the known DeepSeek variance (re-roll protocol in the onboarding
  runbook).
- **Cost**: B-series Postgres + Basic Redis + 2 small Container Apps
  ≈ low hundreds of USD/month — inside the MS credits alongside model
  spend. Model spend dominates; a full memo turn is the unit to watch.
- **Teardown**: delete the resource group. Tenant data export first
  via the GDPR export endpoint if the partner wants their artifacts.

## 6. The AWS alternative (Activate approved 2026-06-12)

Same shape maps to AWS if/when credits make it preferable: App Runner
or ECS for the two containers, RDS Postgres, ElastiCache Redis, and —
unlike Azure — native object storage via the existing `s3` storage
backend (no mounted-share workaround). Model runtime flips to Bedrock
by env (`docs` claim verified: provider abstraction + fallback chains
already in place). Decision rule: stay on Azure while the Foundry
models + MS credits carry the pilot; revisit when either runs out.
