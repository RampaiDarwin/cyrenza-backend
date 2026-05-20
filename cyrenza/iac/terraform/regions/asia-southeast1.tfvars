# Cyrenza Wave 10B — Singapore (asia-southeast1) — primary APAC region; MAS-aligned
# Compliance reference: docs/compliance/sg_*/compliance_narrative.md

project_id    = "cyrenza-apac-prod"
region        = "asia-southeast1"  # Singapore
region_short  = "asse1"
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
enable_dora_audit_log       = false  # SG financial-services tenants subject to MAS Notice 658 (different framework from DORA)

cors_allowed_origins = ["https://app.cyrenza.com", "https://app-apac.cyrenza.com"]
domain               = "cyrenza.com"
dns_zone_name        = "cyrenza-zone"

vpc_connector      = "projects/cyrenza-apac-prod/locations/asia-southeast1/connectors/cyrenza-asse1"
enable_cloud_armor = true
