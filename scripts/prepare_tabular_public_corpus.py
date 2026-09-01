"""Download authoritative public Tabular sources and create byte receipts."""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

import httpx

from cyrenza.quality.tabular_corpus_catalog import (
    build_public_source_lock,
    load_tabular_corpus_catalog,
)

DEFAULT_CATALOG = Path("docs/research/cre_tabular_corpus/catalog.json")
DEFAULT_DESTINATION = Path("data/tabular_corpus/public_sources")
DEFAULT_LOCK = Path("data/tabular_corpus/public_sources.lock.json")
DEFAULT_EXECUTION_MANIFEST = Path("data/tabular_corpus/controlled_nuance_willow_document_manifest.json")
DEFAULT_USER_AGENT = "Cyrenza Research Agent research@cyrenza.ai (https://cyrenza.ai/contact)"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    parser.add_argument("--destination", type=Path, default=DEFAULT_DESTINATION)
    parser.add_argument("--lock", type=Path, default=DEFAULT_LOCK)
    parser.add_argument("--execution-manifest", type=Path, default=DEFAULT_EXECUTION_MANIFEST)
    parser.add_argument(
        "--user-agent",
        default=os.getenv("CYRENZA_PUBLIC_CORPUS_USER_AGENT", DEFAULT_USER_AGENT),
    )
    args = parser.parse_args()

    catalog = load_tabular_corpus_catalog(args.catalog)
    args.destination.mkdir(parents=True, exist_ok=True)
    content_by_source_id: dict[str, bytes] = {}
    with httpx.Client(
        timeout=30,
        follow_redirects=False,
        headers={"User-Agent": args.user_agent, "Accept": "text/html,application/pdf"},
    ) as client:
        for index, source in enumerate(catalog["public_sources"]):
            if index:
                time.sleep(0.2)
            response = client.get(source["url"])
            response.raise_for_status()
            content = response.content
            if not content:
                raise RuntimeError(f"Empty source response: {source['id']}")
            target = args.destination / source["filename"]
            target.write_bytes(content)
            content_by_source_id[source["id"]] = content

    lock = build_public_source_lock(catalog, content_by_source_id=content_by_source_id)
    args.lock.parent.mkdir(parents=True, exist_ok=True)
    args.lock.write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    _write_controlled_execution_manifest(
        catalog=catalog,
        lock=lock,
        destination=args.destination.resolve(),
        catalog_root=args.catalog.resolve().parent,
        target=args.execution_manifest,
    )
    print(json.dumps(lock, indent=2, sort_keys=True))
    return 0


def _write_controlled_execution_manifest(
    *, catalog: dict, lock: dict, destination: Path, catalog_root: Path, target: Path,
) -> None:
    """Create a local source-bound manifest without changing evidence labels."""
    package = next(item for item in catalog["controlled_packages"] if item["id"] == "controlled-nuance-willow-2008")
    public_id = package["public_source_ids"][0]
    public_source = next(item for item in catalog["public_sources"] if item["id"] == public_id)
    public_receipt = next(item for item in lock["sources"] if item["id"] == public_id)
    rent_roll = package["constructed_inputs"][0]
    manifest = {
        "schema_version": "document-readiness-v1",
        "cases": [
            {
                "id": "public-nuance-willow-base-lease-2004",
                "deal_group": package["id"],
                "source_kind": "public_record",
                "source_document": {
                    "path": str(destination / public_source["filename"]),
                    "sha256": public_receipt["sha256"],
                },
                "document_kind": "lease",
                "deal_type": "acquisition",
                "asset_class": "office",
                "effective_date": "2004-06-11",
                "conditions": ["digital", "mixed_layout", "table_heavy", "large"],
                "expected": {"document_kind": "lease", "fields": []},
            },
            {
                "id": "controlled-nuance-willow-rent-roll-2008",
                "deal_group": package["id"],
                "source_kind": "controlled_mixed",
                "source_document": {
                    "path": str(catalog_root / rent_roll["path"]),
                    "sha256": rent_roll["sha256"],
                },
                "document_kind": "rent_roll",
                "deal_type": "acquisition",
                "asset_class": "office",
                "effective_date": "2008-09-30",
                "conditions": ["digital", "table_heavy", "conflicting"],
                "expected": {"document_kind": "rent_roll", "fields": []},
            },
        ],
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
