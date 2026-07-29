# Vault Object Storage Decision

Status: selected for implementation; cloud controls not yet validated.

Cyrenza uses the S3 API as the Vault object-storage contract. Local and CI
validation runs against MinIO. Production deployment is intentionally out of
scope at this stage.

The quarantine and trusted stores must be separate buckets with separate IAM
permissions. The API upload identity may write quarantine objects but cannot
read or write trusted objects. The scanning/ingestion identity may read and
delete quarantine objects and write trusted objects. Runtime download access
is read-only and limited to trusted objects. Migration and platform identities
receive no object-data access.

Before any AWS environment is accepted, infrastructure validation must prove:

- bucket policies and IAM roles enforce those boundaries;
- SSE-KMS uses separately controlled keys and key policies;
- public access is blocked and TLS is required;
- versioning, retention, lifecycle and deletion policies match data policy;
- object access and KMS activity reach the security audit destination;
- presigned URLs remain short-lived and tenant-authorized;
- restore, quarantine recovery and failed-promotion procedures work;
- cross-account and cross-tenant access tests fail.

Passing the MinIO transaction test proves application behavior against the S3
API. It does not prove AWS IAM, KMS, CloudTrail, residency or operational
controls.
