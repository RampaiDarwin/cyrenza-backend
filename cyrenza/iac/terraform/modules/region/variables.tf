/*
 * Cyrenza Per-Region Module — Variables
 */

variable "project_id" { type = string }
variable "region" { type = string }
variable "region_short" { type = string }
variable "service_image" { type = string }
variable "service_max_instances" { type = number }
variable "service_concurrency" { type = number }
variable "service_cpu" { type = string }
variable "service_memory" { type = string }
variable "db_tier" { type = string }
variable "db_disk_size_gb" { type = number }
variable "db_high_availability" { type = bool }
variable "redis_tier" { type = string }
variable "redis_memory_size_gb" { type = number }
variable "vault_bucket_class" { type = string }
variable "domain" { type = string }
variable "dns_zone_name" { type = string }
variable "cyrenza_region_routing_mode" { type = string }
variable "enable_dora_audit_log" { type = bool }
variable "cors_allowed_origins" { type = list(string) }
variable "vpc_connector" { type = string }
variable "enable_cloud_armor" { type = bool }
