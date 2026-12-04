# Customer-data release authorization

Cyrenza production refuses to start unless the exact promoted commit carries a
current, independently reviewed evidence bundle. This is an authorization
gate; it does not manufacture compliance or operational proof.

## Required controls

- hosted Auth0 identity and MFA acceptance (`SEC-006-hosted-identity`);
- retained incident-response exercise evidence (`SEC-011-incident-exercise`);
- hosted least-privilege infrastructure acceptance
  (`SEC-013-hosted-infrastructure`);
- PostgreSQL, object-storage and vector restoration in the selected hosted
  environment (`SEC-017-*`);
- an independent production penetration test (`SEC-019-penetration-test`).

Each control record must be `accepted`, unexpired, independently reviewed and
linked to a file in the same evidence bundle whose SHA-256 digest matches the
manifest. The overall manifest is also independently prepared/reviewed,
unexpired, environment-bound and commit-bound. Missing, extra, expired,
self-reviewed, path-escaping or modified evidence refuses authorization.
The manifest must carry an Ed25519 signature from an operator-configured public
key. A key embedded in the manifest is never trusted. Removing a configured key
revokes its approvals at the next verification; no application signing secret
or repository-provided production key exists.

## Runtime configuration

The production release mounts the read-only evidence bundle and supplies:

```text
ENVIRONMENT=production
CUSTOMER_DATA_RELEASE_MANIFEST=/run/cyrenza/release-evidence/manifest.json
RELEASE_COMMIT_SHA=<exact promoted git SHA>
RELEASE_SIGNING_PUBLIC_KEYS_JSON={"approved-key-id":"base64-encoded-32-byte-Ed25519-public-key"}
```

Before deployment, run the same application-owned verifier:

```bash
python -m scripts.verify_customer_data_release \
  --manifest /run/cyrenza/release-evidence/manifest.json \
  --commit "$RELEASE_COMMIT_SHA" \
  --environment production
```

The application repeats this verification during startup. Staging can run
without the bundle only because it is not authorized to receive real customer
data. Renaming a customer environment to evade this gate violates the release
rule and is not a valid deployment configuration.

## Evidence bundle shape

```json
{
  "release_id": "release-YYYY-MM-DD.N",
  "commit_sha": "full-40-or-64-character-git-sha",
  "environment": "production",
  "prepared_by": "release-owner",
  "reviewed_by": "independent-security-owner",
  "expires_at": "YYYY-MM-DDTHH:MM:SSZ",
  "signature": {
    "algorithm": "Ed25519",
    "key_id": "approved-key-id",
    "value": "base64-signature"
  },
  "controls": [
    {
      "control_id": "SEC-017-postgresql-recovery",
      "status": "accepted",
      "owner": "exercise-owner",
      "reviewer": "independent-reviewer",
      "expires_at": "YYYY-MM-DDTHH:MM:SSZ",
      "evidence_path": "sec-017-postgresql-recovery.txt",
      "evidence_sha256": "64-lowercase-hex-characters"
    }
  ]
}
```

All seven required controls must be present exactly once. The repository does
not contain a pre-approved manifest because such a file would be false
assurance; the bundle must be created from the actual hosted exercises and
independent work.

Signing uses the UTF-8 bytes returned by
`cyrenza.security.release_signatures.release_signature_payload`: the fixed
`cyrenza-release-approval-v1` domain prefix followed by deterministic JSON of
every field except `signature` (sorted keys, compact separators, no NaN).
Signing happens in the operator's protected release process, not the running
application. The same verifier protects model-release manifests.

Current instruction: hosted acceptance targets the **US**, but deployment and
provisioning are **not authorized**. A cloud account/project, exact US region,
approved provider contracts and independent evidence remain required before a
real release can be considered. Local tests are not those approvals.
