/*
 * Cyrenza Per-Region Module — Wave 10B
 *
 * Provisions a complete regional Cyrenza stack:
 *   - Service account
 *   - Cloud SQL Postgres instance + database + user (with Secret Manager
 *     entry for password)
 *   - Redis Memorystore instance
 *   - GCS vault bucket
 *   - Cloud Run service with proper env + secrets
 *   - Cloud DNS record (api-{region}.cyrenza.com → Cloud Run)
 *   - Cloud Armor security policy (if enabled)
 *
 * Weaviate cluster is provisioned separately (managed Weaviate Cloud
 * subscription per region OR self-hosted on GCE).
 */

locals {
  service_name        = "cyrenza-${var.region}"
  db_instance_name    = "cyrenza-${var.region_short}-db"
  redis_instance_name = "cyrenza-${var.region_short}-redis"
  vault_bucket_name   = "${var.project_id}-vault-${var.region_short}"
  sa_id               = "cyrenza-run-${var.region_short}"
}

# ----------------------------------------------------------------------
# Service account
# ----------------------------------------------------------------------

resource "google_service_account" "cyrenza_run" {
  account_id   = local.sa_id
  display_name = "Cyrenza Cloud Run service account (${var.region})"
  description  = "Service account for Cyrenza Cloud Run instance in ${var.region}"
}

# Minimum-privilege IAM bindings
resource "google_project_iam_member" "run_sql_client" {
  project = var.project_id
  role    = "roles/cloudsql.client"
  member  = "serviceAccount:${google_service_account.cyrenza_run.email}"
}

resource "google_project_iam_member" "run_redis_user" {
  project = var.project_id
  role    = "roles/redis.editor"
  member  = "serviceAccount:${google_service_account.cyrenza_run.email}"
}

resource "google_project_iam_member" "run_secrets_accessor" {
  project = var.project_id
  role    = "roles/secretmanager.secretAccessor"
  member  = "serviceAccount:${google_service_account.cyrenza_run.email}"
}

resource "google_project_iam_member" "run_logging" {
  project = var.project_id
  role    = "roles/logging.logWriter"
  member  = "serviceAccount:${google_service_account.cyrenza_run.email}"
}

resource "google_project_iam_member" "run_metrics" {
  project = var.project_id
  role    = "roles/monitoring.metricWriter"
  member  = "serviceAccount:${google_service_account.cyrenza_run.email}"
}

resource "google_project_iam_member" "run_trace" {
  project = var.project_id
  role    = "roles/cloudtrace.agent"
  member  = "serviceAccount:${google_service_account.cyrenza_run.email}"
}

# ----------------------------------------------------------------------
# Cloud SQL Postgres
# ----------------------------------------------------------------------

resource "random_password" "db_password" {
  length  = 32
  special = true
}

resource "google_sql_database_instance" "cyrenza" {
  name                = local.db_instance_name
  database_version    = "POSTGRES_15"
  region              = var.region
  deletion_protection = true

  settings {
    tier              = var.db_tier
    disk_size         = var.db_disk_size_gb
    disk_autoresize   = true
    availability_type = var.db_high_availability ? "REGIONAL" : "ZONAL"

    backup_configuration {
      enabled                        = true
      point_in_time_recovery_enabled = true
      transaction_log_retention_days = 7
      backup_retention_settings {
        retained_backups = 30
        retention_unit   = "COUNT"
      }
    }

    ip_configuration {
      ipv4_enabled = false
      private_network = "projects/${var.project_id}/global/networks/default"
      enable_private_path_for_google_cloud_services = true
    }

    database_flags {
      name  = "max_connections"
      value = "200"
    }

    database_flags {
      name  = "log_min_duration_statement"
      value = "500"
    }

    insights_config {
      query_insights_enabled  = true
      record_application_tags = true
      record_client_address   = true
    }

    maintenance_window {
      day          = 7    # Sunday
      hour         = 2    # 02:00 UTC
      update_track = "stable"
    }
  }
}

resource "google_sql_database" "cyrenza_db" {
  name     = "cyrenza"
  instance = google_sql_database_instance.cyrenza.name
}

resource "google_sql_user" "cyrenza_user" {
  name     = "cyrenza"
  instance = google_sql_database_instance.cyrenza.name
  password = random_password.db_password.result
}

resource "google_secret_manager_secret" "db_url" {
  secret_id = "cyrenza-db-url-${var.region_short}"

  replication {
    user_managed {
      replicas {
        location = var.region
      }
    }
  }
}

resource "google_secret_manager_secret_version" "db_url" {
  secret = google_secret_manager_secret.db_url.id

  secret_data = "postgresql+asyncpg://cyrenza:${random_password.db_password.result}@/cyrenza?host=/cloudsql/${google_sql_database_instance.cyrenza.connection_name}"
}

# ----------------------------------------------------------------------
# Redis Memorystore
# ----------------------------------------------------------------------

resource "google_redis_instance" "cyrenza" {
  name           = local.redis_instance_name
  tier           = var.redis_tier
  memory_size_gb = var.redis_memory_size_gb
  region         = var.region

  redis_version          = "REDIS_7_0"
  display_name           = "Cyrenza Redis ${var.region}"
  authorized_network     = "projects/${var.project_id}/global/networks/default"
  connect_mode           = "PRIVATE_SERVICE_ACCESS"
  auth_enabled           = true
  transit_encryption_mode = "SERVER_AUTHENTICATION"

  maxmemory_policy = "noeviction" # Cyrenza requires noeviction OR volatile-* (see CLAUDE.md)
}

resource "google_secret_manager_secret" "redis_url" {
  secret_id = "cyrenza-redis-url-${var.region_short}"

  replication {
    user_managed {
      replicas {
        location = var.region
      }
    }
  }
}

resource "google_secret_manager_secret_version" "redis_url" {
  secret      = google_secret_manager_secret.redis_url.id
  secret_data = "rediss://default:${google_redis_instance.cyrenza.auth_string}@${google_redis_instance.cyrenza.host}:${google_redis_instance.cyrenza.port}"
}

# ----------------------------------------------------------------------
# GCS vault bucket
# ----------------------------------------------------------------------

resource "google_storage_bucket" "vault" {
  name          = local.vault_bucket_name
  location      = var.region
  storage_class = var.vault_bucket_class

  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  versioning {
    enabled = true
  }

  encryption {
    default_kms_key_name = google_kms_crypto_key.vault_kek.id
  }

  lifecycle_rule {
    condition {
      age = 30
      with_state = "ARCHIVED"
    }
    action {
      type = "Delete"
    }
  }

  cors {
    origin          = var.cors_allowed_origins
    method          = ["GET", "POST", "PUT", "DELETE", "HEAD"]
    response_header = ["*"]
    max_age_seconds = 3600
  }

  logging {
    log_bucket = google_storage_bucket.audit_log.name
    log_object_prefix = "vault-access/"
  }
}

# Audit-log bucket
resource "google_storage_bucket" "audit_log" {
  name          = "${var.project_id}-audit-${var.region_short}"
  location      = var.region
  storage_class = "NEARLINE"

  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  retention_policy {
    is_locked        = false   # Set to true only after WORM compliance review
    retention_period = 31536000 # 365 days
  }
}

# Bucket-level IAM
resource "google_storage_bucket_iam_member" "vault_run" {
  bucket = google_storage_bucket.vault.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.cyrenza_run.email}"
}

# ----------------------------------------------------------------------
# Cloud KMS for vault encryption
# ----------------------------------------------------------------------

resource "google_kms_key_ring" "cyrenza" {
  name     = "cyrenza-${var.region_short}"
  location = var.region
}

resource "google_kms_crypto_key" "vault_kek" {
  name            = "cyrenza-vault-kek-${var.region_short}"
  key_ring        = google_kms_key_ring.cyrenza.id
  rotation_period = "7776000s" # 90 days

  lifecycle {
    prevent_destroy = true
  }
}

resource "google_kms_crypto_key_iam_member" "vault_kek_run" {
  crypto_key_id = google_kms_crypto_key.vault_kek.id
  role          = "roles/cloudkms.cryptoKeyEncrypterDecrypter"
  member        = "serviceAccount:${google_service_account.cyrenza_run.email}"
}

# Storage service account requires KEK access for bucket-level encryption
data "google_storage_project_service_account" "gcs_account" {}

resource "google_kms_crypto_key_iam_member" "vault_kek_gcs" {
  crypto_key_id = google_kms_crypto_key.vault_kek.id
  role          = "roles/cloudkms.cryptoKeyEncrypterDecrypter"
  member        = "serviceAccount:${data.google_storage_project_service_account.gcs_account.email_address}"
}

# ----------------------------------------------------------------------
# Cloud Run service
# ----------------------------------------------------------------------

resource "google_cloud_run_v2_service" "cyrenza" {
  name     = local.service_name
  location = var.region
  ingress  = "INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER"

  template {
    service_account = google_service_account.cyrenza_run.email

    containers {
      image = var.service_image

      resources {
        limits = {
          cpu    = var.service_cpu
          memory = var.service_memory
        }
      }

      env {
        name  = "CYRENZA_REGION"
        value = var.region
      }

      env {
        name  = "CYRENZA_REGION_ROUTING_MODE"
        value = var.cyrenza_region_routing_mode
      }

      env {
        name  = "CYRENZA_REGION_URL_PATTERN"
        value = "https://api-{region}.${var.domain}"
      }

      env {
        name  = "ENVIRONMENT"
        value = "production"
      }

      env {
        name  = "VAULT_BUCKET"
        value = google_storage_bucket.vault.name
      }

      env {
        name  = "ENABLE_DORA_AUDIT_LOG"
        value = var.enable_dora_audit_log ? "true" : "false"
      }

      # Secrets via Secret Manager
      env {
        name = "DATABASE_URL"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.db_url.secret_id
            version = "latest"
          }
        }
      }

      env {
        name = "REDIS_URL"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.redis_url.secret_id
            version = "latest"
          }
        }
      }

      ports {
        container_port = 8000
      }

      startup_probe {
        http_get {
          path = "/health"
          port = 8000
        }
        initial_delay_seconds = 10
        period_seconds        = 5
        timeout_seconds       = 3
        failure_threshold     = 12
      }

      liveness_probe {
        http_get {
          path = "/health"
          port = 8000
        }
        initial_delay_seconds = 30
        period_seconds        = 30
        timeout_seconds       = 10
        failure_threshold     = 3
      }
    }

    scaling {
      max_instance_count = var.service_max_instances
      min_instance_count = 1
    }

    timeout = "540s"

    vpc_access {
      connector = var.vpc_connector
      egress    = "ALL_TRAFFIC"
    }

    annotations = {
      "run.googleapis.com/cloudsql-instances" = google_sql_database_instance.cyrenza.connection_name
    }
  }

  traffic {
    type    = "TRAFFIC_TARGET_ALLOCATION_TYPE_LATEST"
    percent = 100
  }
}

# Public access for the regional endpoint (gated by Cloud Armor + auth)
resource "google_cloud_run_v2_service_iam_member" "public" {
  project  = google_cloud_run_v2_service.cyrenza.project
  location = google_cloud_run_v2_service.cyrenza.location
  name     = google_cloud_run_v2_service.cyrenza.name
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# ----------------------------------------------------------------------
# Cloud DNS (regional record)
# ----------------------------------------------------------------------

resource "google_dns_record_set" "regional" {
  managed_zone = var.dns_zone_name
  name         = "api-${var.region}.${var.domain}."
  type         = "A"
  ttl          = 60

  rrdatas = [google_cloud_run_v2_service.cyrenza.uri]
}

# ----------------------------------------------------------------------
# Cloud Armor security policy
# ----------------------------------------------------------------------

resource "google_compute_security_policy" "cyrenza" {
  count       = var.enable_cloud_armor ? 1 : 0
  name        = "cyrenza-${var.region_short}-armor"
  description = "Cloud Armor for Cyrenza ${var.region}"

  rule {
    action   = "allow"
    priority = 1000

    match {
      versioned_expr = "SRC_IPS_V1"
      config {
        src_ip_ranges = ["*"]
      }
    }
  }

  rule {
    action   = "deny(403)"
    priority = 100
    match {
      expr {
        expression = "evaluatePreconfiguredExpr('xss-stable')"
      }
    }
  }

  rule {
    action   = "deny(403)"
    priority = 200
    match {
      expr {
        expression = "evaluatePreconfiguredExpr('sqli-stable')"
      }
    }
  }

  rule {
    action   = "throttle"
    priority = 300

    match {
      versioned_expr = "SRC_IPS_V1"
      config {
        src_ip_ranges = ["*"]
      }
    }

    rate_limit_options {
      conform_action = "allow"
      exceed_action  = "deny(429)"

      rate_limit_threshold {
        count        = 100
        interval_sec = 60
      }
    }
  }

  rule {
    action   = "deny(403)"
    priority = 2147483647
    match {
      versioned_expr = "SRC_IPS_V1"
      config {
        src_ip_ranges = ["*"]
      }
    }
    description = "Default deny rule"
  }
}
