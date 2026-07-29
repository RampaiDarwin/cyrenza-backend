"""Migrate legacy shared Weaviate collections into native tenant collections."""

from __future__ import annotations

import argparse
import os
from collections import Counter, defaultdict
from typing import Any
from urllib.parse import urlparse

import weaviate

from cyrenza.rag.vector_store import (
    COLLECTION_NAME,
    LEGACY_COLLECTION_NAME,
    LEGACY_MEMORY_COLLECTION,
    MEMORY_COLLECTION,
    VectorStore,
)


def _vector(obj: Any, collection_name: str) -> list[float]:
    vector = obj.vector.get("default") if isinstance(obj.vector, dict) else obj.vector
    if not vector:
        raise RuntimeError(
            f"{collection_name} contains object {obj.uuid} without a vector"
        )
    return list(vector)


def _connect() -> Any:
    parsed = urlparse(
        os.getenv("CYRENZA_WEAVIATE_MIGRATION_URL", "http://localhost:8080")
    )
    api_key = os.getenv("CYRENZA_WEAVIATE_MIGRATION_API_KEY", "")
    auth = weaviate.auth.Auth.api_key(api_key) if api_key else None
    return weaviate.connect_to_local(
        host=parsed.hostname or "localhost",
        port=parsed.port or 8080,
        grpc_port=int(
            os.getenv("CYRENZA_WEAVIATE_MIGRATION_GRPC_PORT", "50051")
        ),
        auth_credentials=auth,
    )


def _read_legacy(client: Any, name: str) -> dict[str, list[Any]]:
    grouped: dict[str, list[Any]] = defaultdict(list)
    collection = client.collections.get(name)
    config = collection.config.get()
    if bool(config.multi_tenancy_config.enabled):
        raise RuntimeError(f"{name} is already multi-tenant")
    for obj in collection.iterator(include_vector=True):
        tenant_id = str((obj.properties or {}).get("tenant_id") or "").strip()
        if not tenant_id:
            raise RuntimeError(f"{name} contains object {obj.uuid} without tenant_id")
        grouped[tenant_id].append((obj, _vector(obj, name)))
    return dict(grouped)


def _read_native(
    client: Any,
    name: str,
    tenant_ids: set[str],
) -> dict[str, list[Any]]:
    collection = client.collections.get(name)
    config = collection.config.get()
    if not bool(config.multi_tenancy_config.enabled):
        raise RuntimeError(f"{name} does not enforce native multi-tenancy")

    actual_tenants = set(collection.tenants.get())
    if actual_tenants != tenant_ids:
        raise RuntimeError(
            f"{name} tenant mismatch: "
            f"expected={sorted(tenant_ids)} actual={sorted(actual_tenants)}"
        )

    grouped: dict[str, list[Any]] = {}
    for tenant_id in sorted(tenant_ids):
        grouped[tenant_id] = [
            (obj, _vector(obj, name))
            for obj in collection.with_tenant(tenant_id).iterator(
                include_vector=True
            )
        ]
    return grouped


def _payloads(grouped: dict[str, list[Any]]) -> dict[str, dict[str, tuple[Any, Any]]]:
    return {
        tenant_id: {
            str(obj.uuid): (dict(obj.properties or {}), vector)
            for obj, vector in objects
        }
        for tenant_id, objects in grouped.items()
    }


def _verify_pair(
    client: Any,
    *,
    source_name: str,
    target_name: str,
    source: dict[str, list[Any]],
) -> Counter[str]:
    target = _read_native(client, target_name, set(source))
    if _payloads(target) != _payloads(source):
        raise RuntimeError(
            f"{source_name} -> {target_name} object, property, or vector mismatch"
        )
    return Counter({tenant: len(rows) for tenant, rows in target.items()})


def _migrate_collection(
    client: Any,
    *,
    source_name: str,
    target_name: str,
    grouped: dict[str, list[Any]],
) -> Counter[str]:
    target = client.collections.get(target_name)
    expected: Counter[str] = Counter()
    for tenant_id, objects in grouped.items():
        target.tenants.create(tenant_id)
        tenant_collection = target.with_tenant(tenant_id)
        for obj, vector in objects:
            tenant_collection.data.insert(
                uuid=obj.uuid,
                properties=dict(obj.properties or {}),
                vector=vector,
            )
            expected[tenant_id] += 1

    actual = _verify_pair(
        client,
        source_name=source_name,
        target_name=target_name,
        source=grouped,
    )
    if actual != expected:
        raise RuntimeError(
            f"{source_name} -> {target_name} count mismatch: "
            f"expected={dict(expected)} actual={dict(actual)}"
        )
    return actual


def migrate(*, mode: str) -> dict[str, Counter[str]]:
    client = _connect()
    targets_created: list[str] = []
    try:
        for source in (LEGACY_COLLECTION_NAME, LEGACY_MEMORY_COLLECTION):
            if not client.collections.exists(source):
                raise RuntimeError(f"Legacy source collection {source} does not exist")
        documents = _read_legacy(client, LEGACY_COLLECTION_NAME)
        memories = _read_legacy(client, LEGACY_MEMORY_COLLECTION)
        source_summary = {
            LEGACY_COLLECTION_NAME: Counter(
                {tenant: len(rows) for tenant, rows in documents.items()}
            ),
            LEGACY_MEMORY_COLLECTION: Counter(
                {tenant: len(rows) for tenant, rows in memories.items()}
            ),
        }
        if mode == "dry-run":
            for target in (COLLECTION_NAME, MEMORY_COLLECTION):
                if client.collections.exists(target):
                    raise RuntimeError(
                        f"Target collection {target} already exists; use --verify"
                    )
            return source_summary
        if mode == "verify":
            for target in (COLLECTION_NAME, MEMORY_COLLECTION):
                if not client.collections.exists(target):
                    raise RuntimeError(f"Target collection {target} does not exist")
            return {
                COLLECTION_NAME: _verify_pair(
                    client,
                    source_name=LEGACY_COLLECTION_NAME,
                    target_name=COLLECTION_NAME,
                    source=documents,
                ),
                MEMORY_COLLECTION: _verify_pair(
                    client,
                    source_name=LEGACY_MEMORY_COLLECTION,
                    target_name=MEMORY_COLLECTION,
                    source=memories,
                ),
            }

        for target in (COLLECTION_NAME, MEMORY_COLLECTION):
            if client.collections.exists(target):
                raise RuntimeError(
                    f"Target collection {target} already exists; refusing to overwrite"
                )
        targets_created.extend((COLLECTION_NAME, MEMORY_COLLECTION))
        store = VectorStore()
        store._client = client
        store._ensure_collections()

        migrated = {
            COLLECTION_NAME: _migrate_collection(
                client,
                source_name=LEGACY_COLLECTION_NAME,
                target_name=COLLECTION_NAME,
                grouped=documents,
            ),
            MEMORY_COLLECTION: _migrate_collection(
                client,
                source_name=LEGACY_MEMORY_COLLECTION,
                target_name=MEMORY_COLLECTION,
                grouped=memories,
            ),
        }
        return migrated
    except Exception:
        for target in targets_created:
            if client.collections.exists(target):
                client.collections.delete(target)
        raise
    finally:
        client.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--apply",
        action="store_true",
        help="Create V2 collections and migrate after the default dry run.",
    )
    mode.add_argument(
        "--verify",
        action="store_true",
        help="Compare existing V2 collections with the legacy sources.",
    )
    args = parser.parse_args()
    selected_mode = "apply" if args.apply else "verify" if args.verify else "dry-run"
    result = migrate(mode=selected_mode)
    print("migrated" if selected_mode == "apply" else selected_mode)
    for collection, counts in result.items():
        print(collection, dict(counts), "total=", sum(counts.values()))


if __name__ == "__main__":
    main()
