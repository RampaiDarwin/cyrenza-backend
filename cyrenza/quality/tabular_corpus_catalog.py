"""Fail-closed catalog for CRE Tabular evaluation evidence.

The catalog inventories source material and controlled packages. It never
promotes a Tabular family; empirical promotion remains owned by
``tabular_readiness`` and durable execution receipts.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlparse

_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_PUBLIC_HOSTS = frozenset({"www.sec.gov", "sec.gov"})
_DOCUMENT_ROLES = frozenset({
    "base_lease",
    "lease_amendment",
    "rent_schedule",
    "rent_roll",
    "transaction_agreement",
})


@dataclass(frozen=True)
class TabularCorpusCatalogReport:
    family: str
    public_source_count: int
    controlled_package_count: int
    production_evidence_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "family": self.family,
            "public_source_count": self.public_source_count,
            "controlled_package_count": self.controlled_package_count,
            "production_evidence_count": self.production_evidence_count,
            "production_ready": False,
        }


def load_tabular_corpus_catalog(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    validate_tabular_corpus_catalog(payload, root=path.parent)
    return payload


def validate_tabular_corpus_catalog(
    payload: dict[str, Any], *, root: Path | None = None,
) -> TabularCorpusCatalogReport:
    if payload.get("schema_version") != "tabular-corpus-catalog-v1":
        raise ValueError("Unsupported Tabular corpus catalog schema")
    family = str(payload.get("family") or "").strip()
    if not family:
        raise ValueError("The Tabular corpus catalog requires a family")

    public_sources = list(payload.get("public_sources") or [])
    controlled = list(payload.get("controlled_packages") or [])
    production = list(payload.get("production_evidence") or [])
    if not public_sources:
        raise ValueError("The catalog must identify at least one authentic public source")

    identifiers: set[str] = set()
    source_identifiers: set[str] = set()
    for source in public_sources:
        identifier = _identifier(source, identifiers)
        source_identifiers.add(identifier)
        if source.get("access_basis") != "authoritative_public_record":
            raise ValueError("Public sources require an authoritative public-record basis")
        if source.get("counts_as_production_evidence") is not False:
            raise ValueError("A public source inventory cannot count as production evidence")
        if source.get("document_role") not in _DOCUMENT_ROLES:
            raise ValueError("Public source has an unsupported document role")
        if not str(source.get("publisher") or "").strip():
            raise ValueError("Public source requires its authoritative publisher")
        url = urlparse(str(source.get("url") or ""))
        if url.scheme != "https" or url.hostname not in _PUBLIC_HOSTS:
            raise ValueError("Initial public corpus sources must use an official SEC HTTPS URL")
        if not url.path.startswith("/Archives/edgar/data/"):
            raise ValueError("SEC corpus sources must resolve to an immutable filing document")
        filename = PurePosixPath(str(source.get("filename") or ""))
        if filename.name != str(source.get("filename") or "") or filename.name in {"", ".", ".."}:
            raise ValueError("Public source filename must be a safe basename")

    for package in controlled:
        _identifier(package, identifiers)
        if package.get("counts_as_production_evidence") is not False:
            raise ValueError("Controlled packages must never count as production evidence")
        references = list(package.get("public_source_ids") or [])
        if not references or any(reference not in source_identifiers for reference in references):
            raise ValueError("Controlled package references an unknown public source")
        constructed = list(package.get("constructed_inputs") or [])
        if not constructed:
            raise ValueError("Controlled package must declare every constructed input")
        for item in constructed:
            relative_path = _safe_relative_path(item.get("path"))
            digest = str(item.get("sha256") or "")
            if not _SHA256.fullmatch(digest):
                raise ValueError("Constructed inputs require immutable SHA-256 hashes")
            if root is not None:
                file_path = (root / relative_path).resolve()
                if not file_path.is_relative_to(root.resolve()) or not file_path.is_file():
                    raise ValueError("Constructed input is unavailable beneath the catalog root")
                if hashlib.sha256(file_path.read_bytes()).hexdigest() != digest:
                    raise ValueError("Constructed input bytes do not match the catalog hash")
        truth_path = _safe_relative_path(package.get("truth_path"))
        if root is not None and not (root / truth_path).is_file():
            raise ValueError("Controlled package truth is unavailable")

    for package in production:
        _identifier(package, identifiers)
        if package.get("held_out") is not True:
            raise ValueError("Production evidence must remain held out")
        if not str(package.get("permission_reference") or "").strip():
            raise ValueError("Production evidence requires a permission reference")
        hashes = list(package.get("source_sha256") or [])
        if not hashes or any(not _SHA256.fullmatch(str(item)) for item in hashes):
            raise ValueError("Production evidence requires immutable source hashes")
        adjudication = dict(package.get("adjudication") or {})
        if not all(str(adjudication.get(key) or "").strip() for key in ("reviewer_id", "adjudicated_at")):
            raise ValueError("Production evidence requires independent CRE adjudication")

    return TabularCorpusCatalogReport(
        family=family,
        public_source_count=len(public_sources),
        controlled_package_count=len(controlled),
        production_evidence_count=len(production),
    )


def build_public_source_lock(
    payload: dict[str, Any], *, content_by_source_id: dict[str, bytes],
) -> dict[str, Any]:
    """Create immutable receipts for downloaded public documents."""
    validate_tabular_corpus_catalog(payload)
    expected = {str(source["id"]): source for source in payload["public_sources"]}
    if set(content_by_source_id) != set(expected):
        raise ValueError("Public source bytes must cover the catalog exactly")
    sources = []
    for identifier, source in expected.items():
        content = content_by_source_id[identifier]
        if not content:
            raise ValueError("Public source download is empty")
        sources.append({
            "id": identifier,
            "url": source["url"],
            "filename": source["filename"],
            "sha256": hashlib.sha256(content).hexdigest(),
            "byte_count": len(content),
        })
    return {
        "schema_version": "tabular-public-source-lock-v1",
        "family": payload["family"],
        "sources": sorted(sources, key=lambda item: item["id"]),
        "counts_as_production_evidence": False,
    }


def _identifier(item: dict[str, Any], identifiers: set[str]) -> str:
    identifier = str(item.get("id") or "").strip()
    if not identifier or identifier in identifiers:
        raise ValueError("Corpus identifiers must be non-empty and unique")
    identifiers.add(identifier)
    return identifier


def _safe_relative_path(value: object) -> Path:
    raw = str(value or "")
    path = Path(raw)
    if not raw or path.is_absolute() or ".." in path.parts:
        raise ValueError("Corpus paths must remain relative to the catalog")
    return path


__all__ = [
    "TabularCorpusCatalogReport",
    "build_public_source_lock",
    "load_tabular_corpus_catalog",
    "validate_tabular_corpus_catalog",
]
