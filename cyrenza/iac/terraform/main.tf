/*
 * Cyrenza Multi-Region Terraform IaC — Root Module
 *
 * Wave 10B — Multi-region operational deployment.
 *
 * This root module is invoked per region (one workspace per region).
 * Each invocation provisions a complete regional Cyrenza stack:
 *   - Cloud Run service (cyrenza-{region})
 *   - Cloud SQL Postgres (regional HA)
 *   - Redis Memorystore
 *   - GCS vault bucket
 *   - Per-region service account
 *   - Cloud DNS record (api-{region}.cyrenza.com)
 *   - Secret Manager entries for DB/Redis/Weaviate/JWT secrets
 *
 * Weaviate cluster is provisioned separately (managed Weaviate Cloud
 * subscription per region, OR self-hosted on GCE per region) — see
 * docs/operations/multi_region_deployment.md § 1.2.
 */

terraform {
  required_version = ">= 1.5"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.20"
    }
    google-beta = {
      source  = "hashicorp/google-beta"
      version = "~> 5.20"
    }
  }

  backend "gcs" {
    # bucket configured via -backend-config flag at terraform init time
    # bucket = "cyrenza-tfstate-{region}"
    prefix = "terraform/state"
  }
}

# Provider configured per workspace; project + region come from variables
provider "google" {
  project = var.project_id
  region  = var.region
}

provider "google-beta" {
  project = var.project_id
  region  = var.region
}

# Per-region resources via reusable module
module "region" {
  source = "./modules/region"

  project_id              = var.project_id
  region                  = var.region
  region_short            = var.region_short
  service_image           = var.service_image
  service_max_instances   = var.service_max_instances
  service_concurrency     = var.service_concurrency
  service_cpu             = var.service_cpu
  service_memory          = var.service_memory
  db_tier                 = var.db_tier
  db_disk_size_gb         = var.db_disk_size_gb
  db_high_availability    = var.db_high_availability
  redis_tier              = var.redis_tier
  redis_memory_size_gb    = var.redis_memory_size_gb
  vault_bucket_class      = var.vault_bucket_class
  domain                  = var.domain
  dns_zone_name           = var.dns_zone_name
  cyrenza_region_routing_mode = var.cyrenza_region_routing_mode
  enable_dora_audit_log   = var.enable_dora_audit_log
  cors_allowed_origins    = var.cors_allowed_origins
  vpc_connector           = var.vpc_connector
  enable_cloud_armor      = var.enable_cloud_armor
}

# Outputs surfaced from module
output "cloud_run_url" {
  description = "Cloud Run service URL for this region"
  value       = module.region.cloud_run_url
}

output "db_connection_name" {
  description = "Cloud SQL instance connection name"
  value       = module.region.db_connection_name
}

output "redis_host" {
  description = "Redis Memorystore host"
  value       = module.region.redis_host
}

output "vault_bucket" {
  description = "GCS vault bucket name"
  value       = module.region.vault_bucket
}

output "service_account_email" {
  description = "Cloud Run service account email"
  value       = module.region.service_account_email
}

output "regional_dns_record" {
  description = "Regional DNS record (e.g., api-eu-west-3.cyrenza.com)"
  value       = module.region.regional_dns_record
}
