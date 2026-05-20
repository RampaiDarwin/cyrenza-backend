# Cyrenza Wave 10B — Dublin (europe-west1) — primary IE region (DPC lead supervisor for many international AI providers)
# Compliance reference: docs/compliance/ie_*/compliance_narrative.md

project_id    = "cyrenza-eu-prod"
region        = "europe-west1"     # Dublin
region_short  = "euw1"
service_image = "gcr.io/cyrenza-eu-prod/cyrenza:LATEST_TAG"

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
enable_dora_audit_log       = true   # IE financial-services tenants subject to DORA + CBI Cross-Industry Outsourcing Guidance

cors_allowed_origins = ["https://app.cyrenza.com", "https://app-eu.cyrenza.com"]
domain               = "cyrenza.com"
dns_zone_name        = "cyrenza-zone"

vpc_connector      = "projects/cyrenza-eu-prod/locations/europe-west1/connectors/cyrenza-euw1"
enable_cloud_armor = true
