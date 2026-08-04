"""Data models for batch document processing."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

# Fields the extractor produces as meta / wrappers rather than as primary
# data columns. Shared across synthesizer (XLSX) and cross_intel so
# spreadsheets and analytics agree on what counts as a real field.
EXTRACTED_META_FIELDS: frozenset[str] = frozenset({
    "confidence",
    "summary",
    "risk_flags",
    "risk_assessment",
    "analysis",
    "extracted_fields",
    # Tier A3 #13 — list of field names whose LLM-emitted raw value
    # failed schema coercion; kept as a sibling meta key so the XLSX
    # / stats layer doesn't treat it as a data column.
    "_coercion_failures",
})


class DocumentRole(StrEnum):
    """Role a document plays in a batch processing pipeline."""

    TARGET = "target"         # Documents to extract/analyze
    REFERENCE = "reference"   # Criteria/standards to screen against
    CONTEXT = "context"       # Background that changes interpretation
    LINKING = "linking"       # Amendments/addenda that modify other docs


@dataclass
class DocumentCategory:
    """A category of documents with its extraction schema."""

    category_id: str
    display_name: str
    description: str
    file_ids: list[str]
    extraction_schema: dict[str, str]  # field_name -> type (string, number, date, etc.)
    role: DocumentRole = DocumentRole.TARGET
    linked_to: list[str] = field(default_factory=list)  # file_ids this category modifies
    analysis_dimensions: list[str] = field(default_factory=list)


@dataclass
class ExtractionPlan:
    """Output of Phase 1: how to process the document batch."""

    categories: list[DocumentCategory]
    total_documents: int
    summary: str
    uncategorized_file_ids: list[str] = field(default_factory=list)
    # Tier A3 #12 — content-hash dedup groups.
    # ``{hash: [file_id_1, file_id_2, ...]}`` — groups of 2+ files
    # that share the same ``VaultFileRow.content_hash``. The extractor
    # runs one LLM call per group and copies the result to the other
    # members, saving 100×M→1×M tokens for M duplicate docs. Groups
    # of 1 are not included. Files without a content_hash (legacy or
    # dynamic) are absent from this map and get extracted normally.
    dedup_groups: dict[str, list[str]] = field(default_factory=dict)
    # Tier D1 #14 — prior-batch pattern snippets retrieved from
    # firm-knowledge RAG during planning. Injected into the extraction
    # prompt as "prior firm patterns" so the classifier can benefit
    # from what the tenant's past runs surfaced (e.g. "last 5 contracts
    # from this counterparty had a jurisdiction override clause").
    # Empty string when firm knowledge is disabled, retrieval failed,
    # or nothing relevant matched — the extractor falls through to
    # its normal prompt.
    prior_patterns: str = ""


@dataclass
class DocumentResult:
    """Result of extracting data from a single document."""

    file_id: str
    filename: str
    category_id: str
    extracted_data: dict[str, Any] | None = None
    confidence: dict[str, float] = field(default_factory=dict)
    risk_assessment: dict[str, Any] | None = None
    # None when the extraction schema was empty (free-form / not applicable);
    # distinguishes "no schema to score against" from "extracted zero fields".
    completeness_score: float | None = None
    # True when the raw document content exceeded the extractor's per-doc
    # char budget and was truncated before being sent to the LLM.
    content_truncated: bool = False
    error: str | None = None
    processing_time_ms: float = 0.0


@dataclass
class StatisticalSummary:
    """Statistical analysis across all extracted documents."""

    field_distributions: dict[str, dict[str, float]]  # field -> {min, max, mean, median}
    categorical_frequencies: dict[str, dict[str, int]]  # field -> {value: count}
    completeness_by_document: dict[str, float]  # file_id -> % fields populated
    consistency_flags: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ComparisonMatrix:
    """Structured comparison of documents across fields."""

    fields: list[str]
    documents: list[dict[str, str]]  # [{file_id, filename}]
    grid: list[list[Any]]  # documents x fields
    rankings: dict[str, list[str]] = field(default_factory=dict)  # field -> [file_ids sorted]


@dataclass
class CrossDocumentIntelligence:
    """Combined output of all 3 cross-document intelligence layers."""

    statistical: StatisticalSummary | None = None
    comparative: ComparisonMatrix | None = None
    insights: dict[str, list[str]] | None = None  # {patterns, anomalies, recommendations}
