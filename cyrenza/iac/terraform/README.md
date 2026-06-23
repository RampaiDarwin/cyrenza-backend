# Cyrenza Multi-Region Terraform IaC

**Wave 10B — Multi-region operational deployment.**

This Terraform configuration provisions Cloud Run + Cloud SQL + Redis + Weaviate
+ GCS resources per region for Cyrenza's multi-region deployment.

## Directory layout

```
cyrenza/iac/terraform/
├── README.md                          # This file
├── main.tf                            # Root: variables + provider + module composition
├── variables.tf                       # Variable declarations
├── outputs.tf                         # Outputs (Cloud Run URL, SQL connection name, etc.)
├── modules/
│   └── region/                        # Reusable per-region module
│       ├── main.tf                    # Cloud Run + SQL + Redis + GCS resources
│       ├── variables.tf
│       └── outputs.tf
└── regions/
    ├── eu-west-3.tfvars               # Paris configuration
    ├── eu-central-1.tfvars            # Frankfurt configuration
    ├── eu-west-1.tfvars               # Dublin configuration
    ├── europe-west2.tfvars            # London configuration
    ├── asia-southeast1.tfvars         # Singapore configuration
    ├── asia-northeast1.tfvars         # Tokyo configuration
    ├── asia-east2.tfvars              # Hong Kong configuration
    └── australia-southeast1.tfvars    # Sydney configuration
```

## Prerequisites

* Terraform >= 1.5
* `gcloud` CLI authenticated as project owner OR Terraform service account
  with: `roles/run.admin`, `roles/cloudsql.admin`, `roles/redis.admin`,
  `roles/storage.admin`, `roles/dns.admin`, `roles/secretmanager.admin`,
  `roles/iam.serviceAccountAdmin`
* GCP project per region (recommended) — `cyrenza-eu-prod`, `cyrenza-apac-prod`
* Required APIs enabled (see `multi_region_deployment.md` § 2.1)
* Cloud Storage bucket for Terraform state per region (`cyrenza-tfstate-{region}`)

## Usage

```bash
# Initialize for a specific region
cd cyrenza/iac/terraform
terraform workspace new eu-west-3       # First time only
terraform workspace select eu-west-3
terraform init -backend-config="bucket=cyrenza-tfstate-eu-west-3"

# Plan
terraform plan -var-file=regions/eu-west-3.tfvars -out=eu-west-3.plan

# Apply
terraform apply eu-west-3.plan

# Outputs
terraform output cloud_run_url
terraform output db_connection_name
terraform output weaviate_endpoint
```

## Per-region cost estimates

See `docs/operations/multi_region_deployment.md` § 9 for per-region monthly
cost projections (typically $1,500-$3,000/month per region for Phase 1
load).

## Compliance + verification

Each region must satisfy the data-residency commitments in the relevant
compliance pack(s):
- EU regions: `docs/compliance/{de,fr,es,it,nl,ie}_legal/` + `_finance/`
- UK: `docs/compliance/uk_legal/` + `uk_finance/` + `uk_insurance/` +
  `uk_residential_real_estate/`
- APAC regions: `docs/compliance/{sg,au,hk,jp}_legal/` + `_finance/`

Outside-counsel sign-off required before each region goes live with
production tenant data.

## DORA contractual provisions (EU financial-services tenants)

For EU regions hosting financial-services tenants subject to DORA
(applicable from January 2025), the per-region module embeds:
- Audit logs accessible to ACPR/BaFin/CBI/Bank of Italy on demand
- Subcontractor notification framework
- ICT incident notification integration with `cyrenza/observability/`
- Exit + data-portability automation

## Status

**Status:** READY FOR REVIEW (DevOps coordinator + founder)

**Blockers:**
1. Founder must confirm GCP project structure (single-project vs
   per-region projects)
2. Outside-counsel sign-off on Multi-Region DPA addendum
3. Budget approval for ~$10,000-$18,000/month additional infra (Phase 1)
4. Wave 10A compliance packs sign-off for each region's commitments

Once unblocked, deployment sequence per `multi_region_deployment.md` § 3.
