# Cyrenza Wave 10B — Tokyo (asia-northeast1) — primary JP region; FSA-aligned
# Compliance reference: docs/compliance/jp_*/compliance_narrative.md

project_id    = "cyrenza-apac-prod"
region        = "asia-northeast1"  # Tokyo
region_short  = "asne1"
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
enable_dora_audit_log       = false  # JP financial-services tenants subject to JFSA Cabinet Office Ordinance (different framework from DORA)

cors_allowed_origins = ["https://app.cyrenza.com", "https://app-apac.cyrenza.com"]
domain               = "cyrenza.com"
dns_zone_name        = "cyrenza-zone"

vpc_connector      = "projects/cyrenza-apac-prod/locations/asia-northeast1/connectors/cyrenza-asne1"
enable_cloud_armor = true
