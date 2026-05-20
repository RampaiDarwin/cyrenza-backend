# Cyrenza Wave 10B — Sydney (australia-southeast1) — primary AU region; ASIC + APRA-aligned
# Compliance reference: docs/compliance/au_*/compliance_narrative.md

project_id    = "cyrenza-apac-prod"
region        = "australia-southeast1"  # Sydney
region_short  = "ause1"
service_image = "gcr.io/cyrenza-apac-prod/cyrenza:LATEST_TAG"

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
enable_dora_audit_log       = false  # AU financial-services tenants subject to APRA CPS 230 (different framework from DORA; in force July 2025)

cors_allowed_origins = ["https://app.cyrenza.com", "https://app-apac.cyrenza.com"]
domain               = "cyrenza.com"
dns_zone_name        = "cyrenza-zone"

vpc_connector      = "projects/cyrenza-apac-prod/locations/australia-southeast1/connectors/cyrenza-ause1"
enable_cloud_armor = true
