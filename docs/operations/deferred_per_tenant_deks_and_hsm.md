# HSM shipped (Plan-3 override Item C); per-tenant DEKs still deferred

**Status**: HSM-backed KEK (GCP Cloud KMS) SHIPPED; per-tenant DEK derivation remains deferred.
**Shipped via**: Plan-3 override
- [cyrenza/connectors/crypto_envelope.py](../../cyrenza/connectors/crypto_envelope.py) — polymorphic ``KEKEntry`` / ``wrap_dek_with`` / ``unwrap_dek_with``
- [cyrenza/connectors/crypto_envelope_kms.py](../../cyrenza/connectors/crypto_envelope_kms.py) — GCP Cloud KMS encrypt/decrypt
- [cyrenza/config.py](../../cyrenza/config.py) — ``connector_kek_kms_resource`` + ``connector_kek_kms_version`` settings
- [tests/test_crypto_envelope_kms.py](../../tests/test_crypto_envelope_kms.py) — 18 tests, mocked KMS client
- [docs/operations/connector_kek_rotation.md](connector_kek_rotation.md) — runbook section "Migrate to a GCP Cloud KMS-backed KEK"
- ``pyproject.toml`` — optional ``[kms]`` extra: ``pip install cyrenza[kms]``

**What this means**: the env-var-leak threat is closed. An attacker who reads ``/proc/.../environ`` from a sandbox escape, container image, or k8s secret over-exposure now finds only a KMS resource path — no key material. Every wrap/unwrap is a remote call to GCP KMS; latency adds 5-20ms per credential decrypt (negligible at our QPS); cost is ~$1/key/month + ~$0.03 per 10K calls.

**Local dev unaffected**: ``connector_kek_kms_resource`` defaults to empty → no KMS entry registered → behaviour byte-identical to the pre-Plan-3 single-Fernet path. Tests mock the KMS client.

This spec records the shipped state + the still-deferred per-tenant DEK work below.

---

## What we have today (post PR-F1 / PR-F2)

* **Versioned KEK registry** — 1 active KEK + N retired KEKs, all loaded from environment variables (`CONNECTOR_ENCRYPTION_KEY` for the active version + `CONNECTOR_ENCRYPTION_KEKS_EXTRA` for retired versions).
* **Per-row DEK** — every `connector_configs` row has its own data encryption key (random Fernet key), stored encrypted (wrapped) by the active KEK in the `dek_wrapped` column. The credential ciphertext (`credentials_encrypted`) is encrypted with the row's DEK.
* **Operator rotation** — admin endpoints at `/v1/admin/connectors/{kek-status, backfill-envelope, rotate-kek}` let an operator move every row from KEK version N to version N+1 without touching the credential ciphertext. The rotation is per-batch transactional + idempotent.
* **Read path** — `decrypt_credentials_envelope` resolves the wrapped DEK using whatever KEK version the row was wrapped under (looked up from the registry), unwraps the DEK, then decrypts the credentials. Legacy single-KEK rows (`key_version IS NULL`) fall through to the pre-PR-F1 decrypt path; the backfill admin endpoint converts them at operator pace.

This already covers the most common rotation use cases (annual policy, suspected leak of the active KEK).

---

## Threat model gap that remains

Three scenarios, only one of which is actually unmitigated:

### Scenario A — KEK env var leak (UNMITIGATED today)

An attacker who reads the active KEK from environment variables (process memory dump, container image leak, exposed `/proc/<pid>/environ` via a sandbox escape, accidental log of `os.environ`, kubernetes secret over-exposure) can decrypt **every tenant's** credentials by walking the `connector_configs` table — they have the KEK, the wrapped DEKs are in the DB, and the credential ciphertext is in the DB too.

**This is the one that matters most.**

### Scenario B — DB-only access (mitigated today)

An attacker with read access to PostgreSQL but no host access cannot decrypt anything: the KEK never lives in the DB. Wrapped DEKs are useless without the KEK to unwrap them.

### Scenario C — Single-tenant connector pivot (mitigated today)

An attacker who compromises a single tenant's OAuth flow (intercepts a token, hijacks a session) cannot read OTHER tenants' credentials by extension — DEKs are per-row, so cracking one tenant's credentials doesn't reveal another's. The DEKs themselves are random + cryptographically separate.

---

## Per-tenant DEK design (deferred)

**What it does**: derives a per-tenant master DEK from the KEK + tenant-specific salt via HKDF (RFC 5869). Per-row DEKs become per-tenant DEKs encrypted with the tenant master DEK — two-level wrapping.

**What it solves**: an attacker who gets the KEK still has to know each tenant's salt + the HKDF info encoding to decrypt that tenant's data. **It does NOT solve the env-var leak directly** — if the salts are in the DB and the KEK is in env, an attacker with both still wins. But it adds friction and lets us cleanly support per-tenant key revocation (revoking one tenant doesn't require rotating the global KEK).

**Migration shape**:
* New `tenant_kek_derivation` table: `tenant_id PK`, `salt BYTEA NOT NULL`, `info_string TEXT NOT NULL`, `created_at`.
* `connector_configs` keeps the same shape; the wrap/unwrap path inserts a derivation step.
* `crypto_envelope.py` gains `derive_tenant_master_dek(tenant_id, kek)` using `cryptography.hazmat.primitives.kdf.hkdf.HKDF`.
* Backfill: re-wrap every row's DEK from KEK-direct to tenant-master-derived. Reuses the existing rotation infrastructure.

**Cost**: ~1.5 weeks engineering + a backfill window proportional to row count (~minutes per 100K rows).

---

## HSM-backed KEK design (deferred — and the one that matters)

**What it does**: KEK material moves out of environment variables into a hardware security module (AWS KMS, GCP Cloud KMS, or HashiCorp Vault Transit). `crypto_envelope.py` `wrap_dek` / `unwrap_dek` calls the HSM API instead of doing local AES.

**What it solves**: **the env-var leak.** The KEK never exists in app memory in unwrapped form — every wrap/unwrap is a remote call to the HSM. An attacker reading `/proc/.../environ` gets nothing useful (the only env var is the HSM key alias, not the KEK itself).

**Migration shape**:
* `crypto_envelope.KEKRegistry` gains an `HSMBackedKEK` variant. The `Fernet`-style local KEK becomes one of two backends; the rest of the API is unchanged.
* Active-KEK identifier becomes a HSM key alias (e.g., `arn:aws:kms:us-east-1:123:key/abc-...` for AWS KMS, `projects/p/locations/global/keyRings/r/cryptoKeys/k` for GCP).
* IAM / KMS policy: only the production runtime service account can call `Encrypt`/`Decrypt` against the active KEK. Rotation = create a new KMS key + update the active alias; no app-side change needed if the alias points at the new key.
* Audit: every HSM call is logged by the cloud provider — gives a tamper-resistant decrypt audit trail (free with the integration).
* The legacy local-Fernet path stays for dev / CI environments that don't have HSM access.

**Cost**:
* ~1 week engineering for the AWS KMS or GCP Cloud KMS integration (well-trodden — `boto3` / `google-cloud-kms` SDKs are mature).
* ~$1/key/month + per-call charges (~$0.03 per 10K calls). At our QPS the per-call cost is negligible.
* ~5-20ms latency added per credential decrypt (one HSM round-trip). For OAuth-token decrypt on every connector sync, this is in the noise.

**Local dev**: the HSMBackedKEK variant is gated by env (`USE_HSM_KEK=true`); local dev keeps the file-based KEK so tests stay deterministic without cloud creds.

---

## Trigger conditions

Fire when **any** of the following becomes true:

### T1. Compliance certification with HSM control

A customer requires SOC 2 Type II / ISO 27001 / HIPAA / PCI-DSS with HSM-backed key management as a control. This is the most common real-world trigger — enterprise security questionnaires often mandate HSM-backed encryption-at-rest.

### T2. Threat-model change

A new attack vector emerges that elevates Scenario A from "theoretical defense-in-depth" to "active risk":
* Public CVE in our cloud provider's secret-management surface
* A breach (ours or a peer's) involving env-var exfiltration
* A regulatory shift (e.g., a state breach-notification law that treats env-stored keys as "unsecured")

### T3. Scale threshold

Total `connector_configs` row count exceeds **100K**. The breach impact at scale forces a stricter posture — the blast radius of a KEK leak grows linearly with credential count, and at 100K rows the operational cost of "rotate every key + notify every customer" is large enough that prevention is cheaper than the contingency.

---

## Scope when fired — HSM first, per-tenant DEK second

### Why this order

HSM solves the actual unmitigated threat (env-var leak). Per-tenant DEK is a defense-in-depth layer on top — useful, but doesn't fix the main attack on its own.

**Rule of thumb**: ship one round of HSM, measure the operational impact (latency, cost, IAM headaches), then decide whether per-tenant DEK is worth the additional complexity.

### Phase 1 — HSM integration

Steps:
1. Pick a provider (AWS KMS or GCP Cloud KMS, depending on the deployment). For GCP — the current Cyrenza deployment target is GCP Cloud Run, so Cloud KMS is the natural pick.
2. Stand up a key in dev project. Grant the service account `cloudkms.cryptoKeyEncrypterDecrypter`.
3. Add `HSMBackedKEK(key_alias)` to `crypto_envelope.KEKRegistry`. Implement `wrap_dek` / `unwrap_dek` as `kms_client.encrypt(name=alias, plaintext=dek)` / `decrypt(name=alias, ciphertext=wrapped)`. Reuse the existing `KEKRegistry` interface — callers don't change.
4. Add `USE_HSM_KEK: bool = False` to settings + `HSM_KEY_ALIAS: str = ""`. **Note**: this is a flag NOT a `bool = False` for prod default — it's the migration toggle. Enable per-environment:
   * Dev: keep file-based KEK (deterministic tests)
   * Staging: enable HSM-backed KEK + the prod alias from GCP
   * Production: enable HSM-backed KEK
   Document the per-environment defaults in `.env.example`.
5. Backfill: re-wrap every row's DEK using the HSM-backed KEK. Reuses `rotate_kek_version` from PR-F1 — same admin endpoint, just a new KEK version that happens to live in the HSM.
6. Once production rows are 100% on HSM-wrapped DEKs, retire the file-based KEK.

Tests:
* Unit tests for `HSMBackedKEK` using `moto` / GCP mock SDKs.
* Integration test in CI that exercises the HSM path against a Cloud KMS test key (gated by an env var so it doesn't run on PR builds).

### Phase 2 — Per-tenant DEK (only if Phase 1 measurement shows headroom)

Run for 4-8 weeks after Phase 1 ships. If there's appetite for the additional complexity (new table, derivation step in every wrap/unwrap, additional rotation surface), then ship Phase 2. Otherwise leave it deferred — the HSM integration alone has closed the meaningful threat.

---

## What this spec does NOT do

* **Does not pick a provider.** AWS KMS vs GCP Cloud KMS vs Vault Transit is an environment-driven decision, not a security one — they're equivalent for this use case.
* **Does not specify multi-region key replication.** That's a disaster-recovery decision, separate from the threat model addressed here.
* **Does not specify customer-managed keys (BYOK).** That's a separate enterprise feature; some customers want to hold their own KEK. If/when that becomes a deal trigger, it's an additive layer on top of the HSM design (the HSM API just dispatches to a customer-controlled KMS key alias).

---

## File locations to revisit when triggered

* [cyrenza/connectors/crypto_envelope.py](../../cyrenza/connectors/crypto_envelope.py) — `KEKRegistry`, `wrap_dek`, `unwrap_dek` — the integration point
* [cyrenza/routers/admin/connectors.py](../../cyrenza/routers/admin/connectors.py) — admin rotation endpoints (no shape change needed; HSM rotation reuses the existing API)
* [docs/operations/connector_kek_rotation.md](connector_kek_rotation.md) — operator runbook (will need an HSM-mode addendum)
* [cyrenza/config.py](../../cyrenza/config.py) — settings (will gain `USE_HSM_KEK` + `HSM_KEY_ALIAS`)

---

## Why we're not doing this now

The current threat model (closed via PR-F1's envelope encryption) covers the most common attack patterns. Scenario A (env-var leak) is real but not exploitable absent a co-occurring host compromise; the existing mitigations (least-privilege IAM, container-image scanning, structured-log redaction) make the precondition expensive.

Compliance triggers are absent today — no customer in the pipeline has demanded HSM. When that changes (T1), the work is well-scoped (~1 week) and additive on top of the existing `KEKRegistry` abstraction.

Premature HSM adoption would add latency + cost + operational surface without solving a present problem.
