/*
 * Cyrenza Per-Region Module — Outputs
 */

output "cloud_run_url" {
  description = "Cloud Run service URI"
  value       = google_cloud_run_v2_service.cyrenza.uri
}

output "db_connection_name" {
  description = "Cloud SQL instance connection name (for clients)"
  value       = google_sql_database_instance.cyrenza.connection_name
}

output "db_instance_name" {
  description = "Cloud SQL instance name"
  value       = google_sql_database_instance.cyrenza.name
}

output "redis_host" {
  description = "Redis Memorystore host"
  value       = google_redis_instance.cyrenza.host
}

output "redis_port" {
  description = "Redis Memorystore port"
  value       = google_redis_instance.cyrenza.port
}

output "vault_bucket" {
  description = "GCS vault bucket name"
  value       = google_storage_bucket.vault.name
}

output "audit_bucket" {
  description = "GCS audit-log bucket name"
  value       = google_storage_bucket.audit_log.name
}

output "service_account_email" {
  description = "Cloud Run service account email"
  value       = google_service_account.cyrenza_run.email
}

output "kms_key_id" {
  description = "Cloud KMS key for vault encryption"
  value       = google_kms_crypto_key.vault_kek.id
}

output "regional_dns_record" {
  description = "Regional DNS record (e.g., api-eu-west-3.cyrenza.com)"
  value       = google_dns_record_set.regional.name
}

output "cloud_armor_policy" {
  description = "Cloud Armor security policy name (if enabled)"
  value       = var.enable_cloud_armor ? google_compute_security_policy.cyrenza[0].name : ""
}
