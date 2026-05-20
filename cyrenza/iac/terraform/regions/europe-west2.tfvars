# Cyrenza Wave 10B — London (europe-west2) — UK region; FCA-aligned
# Compliance reference: docs/compliance/uk_*/compliance_narrative.md

project_id    = "cyrenza-uk-prod"   # Separate UK project (post-Brexit data-residency consideration)
region        = "europe-west2"      # London
region_short  = "euw2"
service_image = "gcr.io/cyrenza-uk-prod/cyrenza:LATEST_TAG"

service_max_instances = 10
service_concurrency   = 80
service_cpu           = "2"
service_memory        = "2Gi"

db_tier              = "db-n1-standard-1"
db_disk_size_gb      = 100
db_high_availability = true

redis_tier           = "STANDARD_HA"
redis_memory_size_gb = 1

vault_bucket_class          = "STANDARD"
cyrenza_region_routing_mode = "enforce"
enable_dora_audit_log       = false  # UK is post-Brexit; DORA does NOT directly apply but FCA FG23/2 + post-Brexit equivalent enforcement applies

cors_allowed_origins = ["https://app.cyrenza.com", "https://app-uk.cyrenza.com"]
domain               = "cyrenza.com"
dns_zone_name        = "cyrenza-zone"

vpc_connector      = "projects/cyrenza-uk-prod/locations/europe-west2/connectors/cyrenza-euw2"
enable_cloud_armor = true
