# PostgreSQL recovery drill

**Control:** SEC-017 database recovery evidence
**Scope:** Cyrenza's PostgreSQL schema, RLS structure and retained relational data
**Not covered:** object storage, Weaviate, point-in-time recovery, regional failover,
approved RTO/RPO, or a selected hosted database provider

## Purpose

The drill proves that a custom-format Cyrenza PostgreSQL backup can be restored
into a clean database without losing application schema objects or retained
data. The verifier compares:

- tables, columns, defaults and nullability;
- constraints, indexes, functions and triggers;
- row-level-security enablement and policy identities;
- enum definitions;
- normalized data-only dumps, including sequence positions;
- the Alembic revision and every other retained relation represented in the
  dump.

PostgreSQL may reparse an equivalent check or policy expression into different
SQL text during restore. The verifier therefore compares semantic catalog
structure rather than treating raw schema formatting as authority. A restore
error, missing object, changed structural property or changed retained datum
fails the drill.

## Safety boundary

The command never modifies the source database. Its only destructive target
must:

1. be a PostgreSQL database on the same server as the source;
2. start with `cyrenza_restore_drill_`;
3. differ from the source and administrator databases; and
4. be repeated exactly through `--confirm`.

The restore database is dropped after verification unless the operator
explicitly passes `--retain-restore-database`. Passwords are supplied to the
PostgreSQL clients through their environment, not command arguments.

## Execute

First place the source into the provider-approved quiescent or snapshot state.
For the local/CI control:

```bash
export CYRENZA_DATABASE_ADMIN_URL='postgresql+asyncpg://admin@host:5432/postgres'
export CYRENZA_BACKUP_SOURCE_URL='postgresql+asyncpg://backup_reader@host:5432/cyrenza_source'

python -m scripts.postgres.verify_backup_restore \
  --restore-database cyrenza_restore_drill_YYYYMMDD \
  --confirm cyrenza_restore_drill_YYYYMMDD
```

The command prints `status=verified`, the source and restore database names,
archive size, semantic schema-object count, schema digest and data digest. Do
not record credentials in the evidence packet.

## Evidence to retain

- source snapshot or backup identifier;
- commit SHA and CI run identifier;
- PostgreSQL server and client versions;
- start/end timestamps;
- verifier output and digests;
- restore duration and archive size;
- operator and reviewer;
- any exception, failure and remediation.

CI runs the same path against PostgreSQL 15 on every change. Hosted-production
acceptance additionally requires the selected provider's encrypted backup,
PITR, access, regional recovery and deletion behavior to be exercised.

## Failure response

Do not promote the release when the drill fails. Preserve the backup and
failure output, isolate the restore database, identify whether the failure is
backup creation, restore execution, schema parity or data parity, and repeat
the complete drill after remediation. Never waive a mismatch because the
application appears to start.
