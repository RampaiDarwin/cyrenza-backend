# Cyrenza Wave 10B — Frankfurt (europe-west3) — primary DE region; BaFin-aligned
# Compliance reference: docs/compliance/de_*/compliance_narrative.md

project_id    = "cyrenza-eu-prod"
region        = "europe-west3"     # Frankfurt
region_short  = "euw3"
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
enable_dora_audit_log       = true   # DE financial-services tenants subject to DORA + BaFin Rundschreiben 11/2021

cors_allowed_origins = ["https://app.cyrenza.com", "https://app-eu.cyrenza.com"]
domain               = "cyrenza.com"
dns_zone_name        = "cyrenza-zone"

vpc_connector      = "projects/cyrenza-eu-prod/locations/europe-west3/connectors/cyrenza-euw3"
enable_cloud_armor = true
