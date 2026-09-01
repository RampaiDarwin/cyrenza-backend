from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from cyrenza.quality.tabular_corpus_catalog import (
    build_public_source_lock,
    load_tabular_corpus_catalog,
    validate_tabular_corpus_catalog,
)

CATALOG = Path("docs/research/cre_tabular_corpus/catalog.json")


def test_checked_in_tabular_corpus_catalog_preserves_evidence_levels() -> None:
    payload = load_tabular_corpus_catalog(CATALOG)
    report = validate_tabular_corpus_catalog(payload, root=CATALOG.parent)
    assert report.public_source_count == 10
    assert report.controlled_package_count == 1
    assert report.production_evidence_count == 0
    assert report.to_dict()["production_ready"] is False


def test_controlled_package_cannot_claim_production_evidence() -> None:
    payload = json.loads(CATALOG.read_text(encoding="utf-8"))
    payload["controlled_packages"][0]["counts_as_production_evidence"] = True
    with pytest.raises(ValueError, match="never count"):
        validate_tabular_corpus_catalog(payload)


def test_public_source_lock_requires_every_cataloged_source() -> None:
    payload = json.loads(CATALOG.read_text(encoding="utf-8"))
    with pytest.raises(ValueError, match="cover the catalog exactly"):
        build_public_source_lock(payload, content_by_source_id={})


def test_public_source_lock_hashes_exact_downloaded_bytes() -> None:
    payload = json.loads(CATALOG.read_text(encoding="utf-8"))
    payload["public_sources"] = payload["public_sources"][:1]
    content = b"authentic public filing bytes"
    source_id = payload["public_sources"][0]["id"]
    lock = build_public_source_lock(payload, content_by_source_id={source_id: content})
    assert lock["sources"][0]["sha256"] == hashlib.sha256(content).hexdigest()
    assert lock["counts_as_production_evidence"] is False
