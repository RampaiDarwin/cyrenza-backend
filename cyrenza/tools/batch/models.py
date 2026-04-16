"""Data models for batch document processing."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class DocumentRole(str, Enum):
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


@dataclass
class DocumentResult:
    """Result of extracting data from a single document."""

    file_id: str
    filename: str
    category_id: str
    extracted_data: dict[str, Any] | None = None
    confidence: dict[str, float] = field(default_factory=dict)
    risk_assessment: dict[str, Any] | None = None
    completeness_score: float = 0.0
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
