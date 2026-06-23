/*
 * Cyrenza Multi-Region Terraform IaC — Variable Declarations
 *
 * Wave 10B.
 *
 * Variables are provided per region via `regions/{region}.tfvars`.
 */

# ----------------------------------------------------------------------
# Required variables (per-region)
# ----------------------------------------------------------------------

variable "project_id" {
  description = "GCP project ID for this region (e.g., cyrenza-eu-prod or cyrenza-{region})"
  type        = string
}

variable "region" {
  description = "GCP region code (e.g., eu-west-3, asia-southeast1)"
  type        = string
}

variable "region_short" {
  description = "Short region identifier for resource naming (e.g., euw3, asse1)"
  type        = string
}

variable "service_image" {
  description = "Container image URL (e.g., gcr.io/cyrenza-prod/cyrenza:v1.2.3)"
  type        = string
}

variable "domain" {
  description = "Customer-facing root domain (e.g., cyrenza.com)"
  type        = string
  default     = "cyrenza.com"
}

variable "dns_zone_name" {
  description = "Cloud DNS managed zone name"
  type        = string
  default     = "cyrenza-zone"
}

# ----------------------------------------------------------------------
# Cloud Run configuration
# ----------------------------------------------------------------------

variable "service_max_instances" {
  description = "Cloud Run max instance count (per region; scale according to anticipated load)"
  type        = number
  default     = 10
}

variable "service_concurrency" {
  description = "Cloud Run per-instance concurrency"
  type        = number
  default     = 80
}

variable "service_cpu" {
  description = "Cloud Run CPU allocation (e.g., 2)"
  type        = string
  default     = "2"
}

variable "service_memory" {
  description = "Cloud Run memory allocation (e.g., 2Gi)"
  type        = string
  default     = "2Gi"
}

variable "vpc_connector" {
  description = "VPC connector for Cloud Run (private SQL/Redis access)"
  type        = string
  default     = ""
}

# ----------------------------------------------------------------------
# Cloud SQL configuration
# ----------------------------------------------------------------------

variable "db_tier" {
  description = "Cloud SQL machine tier (e.g., db-n1-standard-1)"
  type        = string
  default     = "db-n1-standard-1"
}

variable "db_disk_size_gb" {
  description = "Cloud SQL disk size in GB"
  type        = number
  default     = 100
}

variable "db_high_availability" {
  description = "Enable regional HA (failover replica)"
  type        = bool
  default     = true
}

# ----------------------------------------------------------------------
# Redis Memorystore configuration
# ----------------------------------------------------------------------

variable "redis_tier" {
  description = "Redis tier (BASIC or STANDARD_HA)"
  type        = string
  default     = "STANDARD_HA"
}

variable "redis_memory_size_gb" {
  description = "Redis memory size in GB"
  type        = number
  default     = 1
}

# ----------------------------------------------------------------------
# GCS vault bucket
# ----------------------------------------------------------------------

variable "vault_bucket_class" {
  description = "GCS storage class for vault bucket"
  type        = string
  default     = "STANDARD"
}

# ----------------------------------------------------------------------
# Regional behaviour
# ----------------------------------------------------------------------

variable "cyrenza_region_routing_mode" {
  description = "Region routing middleware mode: enforce | warn | off (Wave 10.4)"
  type        = string
  default     = "enforce"
  validation {
    condition     = contains(["enforce", "warn", "off"], var.cyrenza_region_routing_mode)
    error_message = "cyrenza_region_routing_mode must be one of: enforce, warn, off"
  }
}

# ----------------------------------------------------------------------
# DORA + audit
# ----------------------------------------------------------------------

variable "enable_dora_audit_log" {
  description = "Enable enhanced audit logging required for DORA-applicable EU financial-services tenants (mandatory from Jan 2025 for applicable regions)"
  type        = bool
  default     = true
}

# ----------------------------------------------------------------------
# Security + networking
# ----------------------------------------------------------------------

variable "cors_allowed_origins" {
  description = "Allowed origins for CORS (e.g., https://app.cyrenza.com)"
  type        = list(string)
  default     = ["https://app.cyrenza.com"]
}

variable "enable_cloud_armor" {
  description = "Provision Cloud Armor security policy for this region"
  type        = bool
  default     = true
}
