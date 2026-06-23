# Cyrenza Wave 10B — Paris (eu-west-3) — primary EU region for FR + ES + IT + IE + EU bloc tenants
# Compliance reference: docs/compliance/fr_*/compliance_narrative.md

project_id    = "cyrenza-eu-prod"  # Single EU project (alternative: cyrenza-fr-prod)
region        = "europe-west9"     # Paris
region_short  = "euw9"
service_image = "gcr.io/cyrenza-eu-prod/cyrenza:LATEST_TAG"

# Service sizing (Phase 1 baseline)
service_max_instances = 10
service_concurrency   = 80
service_cpu           = "2"
service_memory        = "2Gi"

# Database (regional HA for production)
db_tier              = "db-n1-standard-1"
db_disk_size_gb      = 100
db_high_availability = true

# Redis
redis_tier           = "STANDARD_HA"
redis_memory_size_gb = 1

# Vault bucket
vault_bucket_class = "STANDARD"

# Region-routing
cyrenza_region_routing_mode = "enforce"

# DORA audit (mandatory for EU financial-services tenants from Jan 2025)
enable_dora_audit_log = true

# CORS
cors_allowed_origins = ["https://app.cyrenza.com", "https://app-eu.cyrenza.com"]

# DNS
domain        = "cyrenza.com"
dns_zone_name = "cyrenza-zone"

# Networking
vpc_connector      = "projects/cyrenza-eu-prod/locations/europe-west9/connectors/cyrenza-euw9"
enable_cloud_armor = true
