"""Document-origin labels, not publication policy or professional authority.

These persisted labels describe where evidence came from. They never grant
access, make a document firm-governed knowledge, rank generated work as more
truthful, or infer quality from the absence of user edits. Firm Intelligence
uses the canonical explicit-publication and Standard-governance services.
"""
from __future__ import annotations

from enum import StrEnum


class ProvenanceSource(StrEnum):
    CYRENZA_ARTIFACT = "cyrenza_artifact"
    USER_UPLOAD = "user_upload"
    CONNECTOR_SYNC = "connector_sync"


PROVENANCE_SOURCES: tuple[str, ...] = tuple(source.value for source in ProvenanceSource)


class FirmKnowledgeClass(StrEnum):
    FIRM_GENERATED = "firm_generated"
    FIRM_AUTHORED_LEGACY = "firm_authored_legacy"
    FIRM_RECEIVED = "firm_received"
    EXTERNAL_REFERENCE = "external_reference"
    UNCLASSIFIED = "unclassified"


FIRM_KNOWLEDGE_CLASSES: tuple[str, ...] = tuple(value.value for value in FirmKnowledgeClass)
