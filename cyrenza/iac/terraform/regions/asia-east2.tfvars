# Cyrenza Wave 10B — Hong Kong (asia-east2) — HK region; SFC + HKMA-aligned
# Compliance reference: docs/compliance/hk_*/compliance_narrative.md

project_id    = "cyrenza-apac-prod"
region        = "asia-east2"       # Hong Kong
region_short  = "ase2"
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
enable_dora_audit_log       = false  # HK financial-services tenants subject to HKMA SPM SA-2 (different framework)

cors_allowed_origins = ["https://app.cyrenza.com", "https://app-apac.cyrenza.com"]
domain               = "cyrenza.com"
dns_zone_name        = "cyrenza-zone"

vpc_connector      = "projects/cyrenza-apac-prod/locations/asia-east2/connectors/cyrenza-ase2"
enable_cloud_armor = true
